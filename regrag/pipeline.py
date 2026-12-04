"""Question -> retrieval -> prompt -> Gemini -> validate -> repair -> Answer.

The D14 loop:
1. retrieve once, build one prompt, generate once;
2. validate every citation against the supplied chunks and the parsed page;
3. on failure, one repair attempt with the SAME user message and a stricter
   system instruction listing the violations;
4. if the repair also fails, return a code-built refusal. The fallback never
   carries a citation, so it cannot be unverified.

Error boundary: `SchemaError` is not retried. It happens before citations
exist, and `generate_answer_with_usage` cannot report usage for a response it
could not parse; retrying would spend tokens missing from the trace.
`APIError` and `GenerationError` propagate for the same reason: a provider
failure must be visible, not converted into a fake refusal.

`on_stage` is UI-only progress. It runs in the caller's thread, which is the
worker thread for the web service, so the callback must be thread-safe. An
exception in the callback is swallowed: progress can never change an answer.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Mapping, Protocol

from regrag.generate.client import (
    MODEL_NAME,
    Generation,
    GenerativeClient,
    generate_answer_with_usage,
)
from regrag.generate.prompt import Prompt, build_prompt
from regrag.generate.render import render_answer
from regrag.generate.repair import build_repair_prompt
from regrag.generate.schema import Answer
from regrag.retrieve.retriever import Retrieval
from regrag.safety.pii import redact
from regrag.validate.pages import build_page_index
from regrag.validate.validator import ValidationReport, validate_answer

FALLBACK_REASON = (
    "The generated answer could not be verified against the supplied "
    "excerpts, so it was withheld."
)

class Retriever(Protocol):
    def search(
        self, question: str, top_n: int | None = None
    ) -> Retrieval: ...


@dataclass(frozen=True)
class RagResult:
    question: str
    answer: Answer
    retrieval: Retrieval
    prompt: Prompt
    repair_prompt: Prompt | None
    rendered: str
    model: str
    usage: dict[str, int]
    timings: dict[str, float]
    validations: tuple[ValidationReport, ...]
    attempts: int
    repaired: bool
    fallback: bool
    source_status: Mapping[str, str] = field(default_factory=dict)

    @property
    def validation(self) -> ValidationReport:
        """The report for the last model answer.

        When `fallback` is true this is the failing report, not a report on
        the code-built refusal that was returned.
        """
        return self.validations[-1]


def _sum_usage(*usages: Mapping[str, int]) -> dict[str, int]:
    total: dict[str, int] = {}
    for usage in usages:
        for name, value in usage.items():
            total[name] = total.get(name, 0) + value
    return total


def _notify(
    on_stage: Callable[[str], None] | None, stage: str
) -> None:
    """Report progress without letting a UI callback break the pipeline."""
    if on_stage is None:
        return
    try:
        on_stage(stage)
    except Exception:
        pass


def answer_question(
    question: str,
    *,
    retriever: Retriever,
    client: GenerativeClient,
    block_map: Mapping[str, Mapping[str, object]],
    model: str = MODEL_NAME,
    transport: str = "schema",
    top_n: int = 6,
    source_status: Mapping[str, str] | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> RagResult:
    """Retrieve once, generate, validate, repair once, or refuse.

    The question is redacted before retrieval; the result carries only the
    redacted form, so no caller can log the original identifiers.
    """
    query = redact(question.strip())
    if not query:
        raise ValueError("question is empty")

    _notify(on_stage, "retrieving")
    t0 = time.perf_counter()
    retrieval = retriever.search(query, top_n=top_n)
    t1 = time.perf_counter()

    prompt = build_prompt(query, retrieval.chunks, block_map, source_status)
    page_index = build_page_index(block_map.values())
    t2 = time.perf_counter()

    _notify(on_stage, "generating")
    generation: Generation = generate_answer_with_usage(
        client, prompt, model=model, transport=transport
    )
    t3 = time.perf_counter()

    _notify(on_stage, "validating")
    validation = validate_answer(
        generation.answer, retrieval.chunks, page_index
    )
    t4 = time.perf_counter()

    answer = generation.answer
    usage = dict(generation.usage)
    validations = [validation]
    attempts = 1
    repaired = False
    fallback = False
    repair_prompt: Prompt | None = None
    generation_seconds = t3 - t2
    validation_seconds = t4 - t3
    repair_prompt_seconds = 0.0
    t_after_validation = t4

    if not validation.ok:
        _notify(on_stage, "repairing")
        t5 = time.perf_counter()
        repair_prompt = build_repair_prompt(prompt, validation)
        t6 = time.perf_counter()
        repair_prompt_seconds = t6 - t5

        second: Generation = generate_answer_with_usage(
            client, repair_prompt, model=model, transport=transport
        )
        t7 = time.perf_counter()
        generation_seconds += t7 - t6
        usage = _sum_usage(generation.usage, second.usage)

        _notify(on_stage, "validating")
        second_validation = validate_answer(
            second.answer, retrieval.chunks, page_index
        )
        t8 = time.perf_counter()
        validation_seconds += t8 - t7
        t_after_validation = t8

        validations.append(second_validation)
        attempts = 2
        if second_validation.ok:
            answer = second.answer
            repaired = True
        else:
            answer = Answer(
                claims=[], refuse=True, reason=FALLBACK_REASON
            )
            fallback = True

    _notify(on_stage, "rendering")
    rendered = render_answer(answer, source_status)
    t9 = time.perf_counter()

    return RagResult(
        question=query,
        answer=answer,
        retrieval=retrieval,
        prompt=prompt,
        repair_prompt=repair_prompt,
        rendered=rendered,
        model=model,
        usage=usage,
        timings={
            "retrieval_seconds": round(t1 - t0, 4),
            "prompt_seconds": round(t2 - t1, 4),
            "generation_seconds": round(generation_seconds, 4),
            "validation_seconds": round(validation_seconds, 4),
            "repair_prompt_seconds": round(repair_prompt_seconds, 4),
            "render_seconds": round(t9 - t_after_validation, 4),
            "total_seconds": round(t9 - t0, 4),
        },
        validations=tuple(validations),
        attempts=attempts,
        repaired=repaired,
        fallback=fallback,
        source_status=dict(source_status or {}),
    )