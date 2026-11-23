"""Question -> hybrid retrieval -> prompt -> Gemini -> Answer, with a trace.

One function and explicit dependencies: no module-level client, no hidden
model load, no global corpus. Tests pass a fake retriever and fake client;
the live script passes the real ones.

The trace keeps retrieval, prompt, answer, usage, and per-stage timings
together so a caller can persist one honest record without reaching into SDK
response objects.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Mapping, Protocol

from regrag.generate.client import (
    MODEL_NAME,
    Generation,
    GenerativeClient,
    generate_answer_with_usage,
)
from regrag.generate.prompt import Prompt, build_prompt
from regrag.generate.render import render_answer
from regrag.generate.schema import Answer
from regrag.retrieve.retriever import Retrieval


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
    rendered: str
    model: str
    usage: dict[str, int]
    timings: dict[str, float]


def answer_question(
    question: str,
    *,
    retriever: Retriever,
    client: GenerativeClient,
    block_map: Mapping[str, Mapping[str, object]],
    model: str = MODEL_NAME,
    top_n: int = 6,
) -> RagResult:
    """Retrieve, prompt, generate, render; return the whole trace."""
    query = question.strip()
    if not query:
        raise ValueError("question is empty")

    t0 = time.perf_counter()
    retrieval = retriever.search(query, top_n=top_n)
    t1 = time.perf_counter()
    prompt = build_prompt(query, retrieval.chunks, block_map)
    t2 = time.perf_counter()
    generation: Generation = generate_answer_with_usage(
        client, prompt, model=model
    )
    t3 = time.perf_counter()
    rendered = render_answer(generation.answer)
    t4 = time.perf_counter()

    return RagResult(
        question=query,
        answer=generation.answer,
        retrieval=retrieval,
        prompt=prompt,
        rendered=rendered,
        model=model,
        usage=generation.usage,
        timings={
            "retrieval_seconds": round(t1 - t0, 4),
            "prompt_seconds": round(t2 - t1, 4),
            "generation_seconds": round(t3 - t2, 4),
            "render_seconds": round(t4 - t3, 4),
            "total_seconds": round(t4 - t0, 4),
        },
    )