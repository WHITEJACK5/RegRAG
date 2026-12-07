
"""D19 answer-service contracts: cache, budget, breaker, timeout, payload."""
import logging
import time
from types import SimpleNamespace

import pytest

from regrag.generate.client import GenerationError
from regrag.generate.schema import Answer, Citation, Claim, SchemaError
from regrag.serve.limits import CircuitBreaker, DailyBudget, TtlCache
from regrag.serve.service import (
    DISCLAIMER,
    AnswerService,
    AnswerTimeout,
    BadModelOutput,
    BudgetExceeded,
    CircuitOpen,
    UpstreamUnavailable,
    cache_key,
    corpus_fingerprint,
)


def make_result(question="q", status="withdrawn"):
    answer = Answer(
        claims=[
            Claim(
                text="A claim.",
                citations=[
                    Citation(doc_id="doc", page=1, quote="quoted text")
                ],
            )
        ],
        refuse=False,
        reason="",
    )
    return SimpleNamespace(
        question=question,
        answer=answer,
        rendered='1. A claim.\n   - [doc p.1] "quoted text"',
        model="test-model",
        timings={"total_seconds": 0.1},
        attempts=1,
        repaired=False,
        fallback=False,
        source_status={"doc": status},
    )


def make_refusal_result(question="q"):
    result = make_result(question)
    result.answer = Answer(claims=[], refuse=True, reason="not covered")
    result.retrieval = SimpleNamespace(
        fused=[{"chunk_id": "c1", "score": 0.0328}],
        dense_hits=[
            {"chunk_id": "c1", "score": 0.61},
            {"chunk_id": "c2", "score": 0.60},
        ],
    )
    return result


class FakeAnswerer:
    def __init__(self, behavior=None):
        self.calls = []
        self.behavior = behavior or (
            lambda question, on_stage: make_result(question)
        )

    def __call__(self, question, on_stage=None):
        self.calls.append(question)
        return self.behavior(question, on_stage)


def make_service(answerer, **overrides):
    settings = {
        "model": "test-model",
        "fingerprint": "fp",
        "cache": TtlCache(
            max_entries=8, ttl_seconds=1000.0, clock=lambda: 0.0
        ),
        "breaker": CircuitBreaker(3, 60.0, clock=lambda: 0.0),
        "budget": DailyBudget(10),
        "timeout_seconds": 2.0,
    }
    settings.update(overrides)
    return AnswerService(answerer, **settings)


def test_ask_caches_the_redacted_question():
    answerer = FakeAnswerer()
    service = make_service(answerer)
    question = "My phone is 9876543210. What is the cooling-off period?"

    first = service.ask(question)
    second = service.ask(question)

    assert len(answerer.calls) == 1
    assert first.cached is False
    assert second.cached is True
    assert "<PHONE>" in first.question
    assert "9876543210" not in first.question


def test_refusals_are_logged_without_the_raw_question(caplog):
    caplog.set_level(logging.INFO, logger="regrag.service")
    answerer = FakeAnswerer(
        lambda question, on_stage: make_refusal_result(question)
    )
    service = make_service(answerer)
    question = "My phone is 9876543210. Does the policy cover this?"

    service.ask(question)
    service.ask(question)

    assert "refusal" in caplog.text
    assert "9876543210" not in caplog.text
    assert "top_rrf=0.0328" in caplog.text
    assert "dense_margin=0.01" in caplog.text
    assert "cached=True" in caplog.text


def test_cache_is_keyed_by_question_model_and_fingerprint():
    base = cache_key("q", fingerprint="f", model="m")
    assert base == cache_key("q", fingerprint="f", model="m")
    assert base != cache_key("q2", fingerprint="f", model="m")
    assert base != cache_key("q", fingerprint="f2", model="m")
    assert base != cache_key("q", fingerprint="f", model="m2")


def test_budget_is_consumed_before_the_model_call():
    answerer = FakeAnswerer()
    service = make_service(answerer, budget=DailyBudget(1))

    service.ask("first question")
    with pytest.raises(BudgetExceeded):
        service.ask("second question")

    assert len(answerer.calls) == 1


def test_provider_failures_open_the_breaker():
    now = [0.0]
    breaker = CircuitBreaker(2, 60.0, clock=lambda: now[0])
    answerer = FakeAnswerer(
        lambda question, on_stage: (_ for _ in ()).throw(
            GenerationError("no text")
        )
    )
    service = make_service(answerer, breaker=breaker)

    with pytest.raises(UpstreamUnavailable):
        service.ask("q1")
    with pytest.raises(UpstreamUnavailable):
        service.ask("q2")
    assert breaker.state == "open"

    with pytest.raises(CircuitOpen):
        service.ask("q3")
    assert len(answerer.calls) == 2

    now[0] = 60.0
    answerer.behavior = (
        lambda question, on_stage: make_result(question)
    )
    result = service.ask("q4")
    assert result.refused is False
    assert breaker.state == "closed"


def test_schema_error_is_a_bad_answer_not_an_outage():
    breaker = CircuitBreaker(1, 60.0, clock=lambda: 0.0)
    answerer = FakeAnswerer(
        lambda question, on_stage: (_ for _ in ()).throw(
            SchemaError("bad shape")
        )
    )
    service = make_service(answerer, breaker=breaker)

    with pytest.raises(BadModelOutput):
        service.ask("q1")
    with pytest.raises(BadModelOutput):
        service.ask("q2")
    assert breaker.state == "closed"


def test_a_slow_answer_is_stopped_at_the_deadline():
    def slow(question, on_stage):
        time.sleep(0.2)
        return make_result(question)

    service = make_service(FakeAnswerer(slow), timeout_seconds=0.05)
    with pytest.raises(AnswerTimeout):
        service.ask("q")


def test_stages_are_forwarded_to_the_caller():
    def staged(question, on_stage):
        for stage in (
            "retrieving",
            "generating",
            "validating",
            "rendering",
        ):
            on_stage(stage)
        return make_result(question)

    service = make_service(FakeAnswerer(staged))
    seen = []
    service.ask("q", seen.append)
    assert seen == [
        "retrieving",
        "generating",
        "validating",
        "rendering",
    ]


def test_payload_carries_disclaimer_and_source_status():
    service = make_service(FakeAnswerer())
    payload = service.ask("q").to_payload()

    assert payload["disclaimer"] == DISCLAIMER
    assert payload["citations"] == 1
    citation = payload["claims"][0]["citations"][0]
    assert citation["source_status"] == "withdrawn"
    assert citation["page"] == 1


def test_provider_error_does_not_cache_a_failure():
    attempts = {"n": 0}

    def flaky(question, on_stage):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise GenerationError("no text")
        return make_result(question)

    service = make_service(FakeAnswerer(flaky))
    with pytest.raises(UpstreamUnavailable):
        service.ask("q")
    result = service.ask("q")
    assert result.cached is False
    assert attempts["n"] == 2


def test_fingerprint_changes_when_a_corpus_input_changes(tmp_path):
    data = tmp_path / "data"
    (data / "chunks").mkdir(parents=True)
    (data / "index").mkdir()
    (data / "parsed").mkdir()
    manifest = data / "MANIFEST.json"
    manifest.write_text("{}", encoding="utf-8")
    (data / "synthetic_policy_v1.md").write_text(
        "policy", encoding="utf-8"
    )
    (data / "index" / "dense.faiss").write_bytes(b"index")
    (data / "chunks" / "a.jsonl").write_text("{}\n", encoding="utf-8")

    first = corpus_fingerprint(tmp_path)
    manifest.write_text('{"v": 2}', encoding="utf-8")
    second = corpus_fingerprint(tmp_path)

    assert first != second