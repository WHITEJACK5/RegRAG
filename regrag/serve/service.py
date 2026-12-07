"""D19 answer service: cache -> breaker -> budget -> bounded pipeline call.

The pipeline is synchronous and can block for a whole generation. The service
runs it in a small thread pool so a web request can stop waiting at a deadline.
Python cannot kill a running thread; a timed-out call may keep running until
the SDK's own HTTP timeout fires. That is why app.py builds the client with a
120-second timeout and no SDK retries: the deadline is a real bound, not a
cosmetic one.

The cache key contains the redacted question, the model, and a fingerprint of
the corpus, parsed blocks, and dense index. A changed corpus or index cannot
serve a stale answer.
"""
from __future__ import annotations

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Mapping, Protocol

from google.genai.errors import APIError

from regrag.generate.client import GenerationError
from regrag.generate.schema import Answer, SchemaError
from regrag.safety.pii import redact
from regrag.serve.limits import CircuitBreaker, DailyBudget, TtlCache

try:
    from httpx2 import HTTPError as _TransportError
except ImportError:  # pragma: no cover - depends on the installed SDK
    try:
        from httpx import HTTPError as _TransportError
    except ImportError:
        _TransportError = OSError

_PROVIDER_ERRORS = (
    APIError,
    GenerationError,
    OSError,
    _TransportError,
)

DISCLAIMER = (
    "This is an AI-generated research aid, not legal or compliance advice. "
    "Every claim quotes the cited source; verify the quotation and the "
    "source's current status before relying on it."
)

log = logging.getLogger("regrag.service")


class RagLike(Protocol):
    question: str
    answer: Answer
    rendered: str
    model: str
    timings: Mapping[str, float]
    attempts: int
    repaired: bool
    fallback: bool
    source_status: Mapping[str, str]


class ServiceError(RuntimeError):
    status_code = 503
    code = "service_unavailable"
    default_message = "The answer service is temporarily unavailable."

    def __init__(
        self,
        message: str | None = None,
        *,
        retry_after: float = 0.0,
    ) -> None:
        self.public_message = message or self.default_message
        self.retry_after = max(0.0, retry_after)
        super().__init__(self.public_message)


class BudgetExceeded(ServiceError):
    code = "daily_budget_exhausted"
    default_message = (
        "The demo's daily answer budget is exhausted. Try again tomorrow."
    )


class CircuitOpen(ServiceError):
    code = "circuit_open"
    default_message = (
        "The model provider is failing repeatedly; the circuit breaker is "
        "open. Retry shortly."
    )


class UpstreamUnavailable(ServiceError):
    code = "provider_unavailable"
    default_message = (
        "The model provider is temporarily unavailable. Retry shortly."
    )


class AnswerTimeout(ServiceError):
    status_code = 504
    code = "timeout"
    default_message = (
        "The answer took too long and was stopped. Retry shortly."
    )


class BadModelOutput(ServiceError):
    status_code = 502
    code = "invalid_model_output"
    default_message = (
        "The model returned output that did not match the answer contract. "
        "No answer was served."
    )


class InternalError(ServiceError):
    status_code = 500
    code = "internal_error"
    default_message = "The service failed while building the answer."


def corpus_fingerprint(root: Path) -> str:
    """Hash every input that can change an answer, in a stable order."""
    digest = hashlib.sha256()
    paths = [
        root / "data" / "MANIFEST.json",
        root / "data" / "synthetic_policy_v1.md",
        root / "data" / "index" / "dense.faiss",
        *sorted((root / "data" / "chunks").glob("*.jsonl")),
        *sorted((root / "data" / "parsed").glob("*_blocks.jsonl")),
    ]
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def cache_key(question: str, *, fingerprint: str, model: str) -> str:
    body = "\0".join((model, fingerprint, question))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _retrieval_scores(result: RagLike) -> tuple[float | None, float | None]:
    """Top RRF score and dense margin, when the result carries retrieval.

    The refusal is model-side, so these scores do not trigger it. They are
    logged beside it so a refusal can be audited against the evidence that was
    actually retrieved, without persisting the question.
    """
    retrieval = getattr(result, "retrieval", None)
    if retrieval is None:
        return None, None
    fused = getattr(retrieval, "fused", ()) or ()
    dense_hits = getattr(retrieval, "dense_hits", ()) or ()

    top_rrf: float | None = None
    if fused:
        score = fused[0].get("score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            top_rrf = round(float(score), 6)

    dense_margin: float | None = None
    if len(dense_hits) >= 2:
        first = dense_hits[0].get("score")
        second = dense_hits[1].get("score")
        if (
            isinstance(first, (int, float))
            and not isinstance(first, bool)
            and isinstance(second, (int, float))
            and not isinstance(second, bool)
        ):
            dense_margin = round(float(first) - float(second), 6)
    return top_rrf, dense_margin


@dataclass(frozen=True)
class ServedAnswer:
    question: str
    rendered: str
    claims: tuple[dict[str, object], ...]
    refused: bool
    reason: str
    model: str
    attempts: int
    repaired: bool
    fallback: bool
    timings: dict[str, float]
    source_status: dict[str, str]
    cached: bool = False
    top_rrf: float | None = None
    dense_margin: float | None = None

    @property
    def citation_count(self) -> int:
        return sum(len(claim["citations"]) for claim in self.claims)

    def to_payload(self) -> dict[str, object]:
        return {
            "disclaimer": DISCLAIMER,
            "question": self.question,
            "rendered": self.rendered,
            "refused": self.refused,
            "reason": self.reason,
            "claims": [dict(claim) for claim in self.claims],
            "citations": self.citation_count,
            "model": self.model,
            "attempts": self.attempts,
            "repaired": self.repaired,
            "fallback": self.fallback,
            "timings": dict(self.timings),
            "cached": self.cached,
        }

    @classmethod
    def from_result(cls, result: RagLike) -> "ServedAnswer":
        status = dict(result.source_status)
        top_rrf, dense_margin = _retrieval_scores(result)
        claims = tuple(
            {
                "text": claim.text,
                "citations": [
                    {
                        "doc_id": citation.doc_id,
                        "page": citation.page,
                        "quote": citation.quote,
                        "source_status": status.get(citation.doc_id, ""),
                    }
                    for citation in claim.citations
                ],
            }
            for claim in result.answer.claims
        )
        return cls(
            question=result.question,
            rendered=result.rendered,
            claims=claims,
            refused=result.answer.refuse,
            reason=result.answer.reason,
            model=result.model,
            attempts=result.attempts,
            repaired=result.repaired,
            fallback=result.fallback,
            timings=dict(result.timings),
            source_status=status,
            top_rrf=top_rrf,
            dense_margin=dense_margin,
        )


def _emit(
    on_stage: Callable[[str], None] | None, stage: str
) -> None:
    if on_stage is None:
        return
    try:
        on_stage(stage)
    except Exception:
        pass


class AnswerService:
    """One service per process; one uvicorn worker owns it."""

    def __init__(
        self,
        answer_fn: Callable[..., RagLike],
        *,
        model: str,
        fingerprint: str,
        cache: TtlCache[ServedAnswer] | None = None,
        breaker: CircuitBreaker | None = None,
        budget: DailyBudget | None = None,
        timeout_seconds: float = 180.0,
        max_workers: int = 2,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_workers < 1:
            raise ValueError("max_workers must be at least 1")
        self._answer_fn = answer_fn
        self._model = model
        self._fingerprint = fingerprint
        self._cache = cache if cache is not None else TtlCache()
        self._breaker = breaker if breaker is not None else CircuitBreaker()
        self._budget = budget if budget is not None else DailyBudget(100)
        self._timeout_seconds = timeout_seconds
        self._pool = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="regrag-answer"
        )

    @property
    def breaker_state(self) -> str:
        return self._breaker.state

    @property
    def budget_remaining(self) -> int:
        return self._budget.remaining

    @property
    def cache_entries(self) -> int:
        return len(self._cache)

    def ask(
        self,
        question: str,
        on_stage: Callable[[str], None] | None = None,
    ) -> ServedAnswer:
        query = redact(question.strip())
        if not query:
            raise ValueError("question is empty")

        key = cache_key(
            query, fingerprint=self._fingerprint, model=self._model
        )
        cached = self._cache.get(key)
        if cached is not None:
            _emit(on_stage, "cache")
            served = replace(cached, cached=True)
            self._log_refusal(served)
            return served

        if self._breaker.state == "open":
            raise CircuitOpen(retry_after=self._breaker.retry_after())
        if not self._budget.consume():
            raise BudgetExceeded()
        if not self._breaker.allow():
            raise CircuitOpen(retry_after=self._breaker.retry_after())

        future = self._pool.submit(
            self._answer_fn, query, on_stage=on_stage
        )
        try:
            result = future.result(timeout=self._timeout_seconds)
        except TimeoutError as exc:
            self._breaker.record_failure()
            raise AnswerTimeout() from exc
        except SchemaError as exc:
            self._breaker.record_success()
            raise BadModelOutput() from exc
        except _PROVIDER_ERRORS as exc:
            self._breaker.record_failure()
            raise UpstreamUnavailable() from exc

        self._breaker.record_success()
        served = ServedAnswer.from_result(result)
        self._cache.set(key, served)
        self._log_refusal(served)
        return served

    def _log_refusal(self, served: ServedAnswer) -> None:
        """Log a refusal with audit scores, never the raw question.

        The question stored on ServedAnswer is already redacted. The hash is
        still used so two refusals can be correlated without writing the text
        to logs.
        """
        if not served.refused:
            return
        question_sha256 = hashlib.sha256(
            served.question.encode("utf-8")
        ).hexdigest()[:16]
        log.info(
            "refusal question_sha256=%s reason=%r top_rrf=%s "
            "dense_margin=%s cached=%s attempts=%s fallback=%s",
            question_sha256,
            served.reason,
            served.top_rrf,
            served.dense_margin,
            served.cached,
            served.attempts,
            served.fallback,
        )

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
