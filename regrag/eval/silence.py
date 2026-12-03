"""Re-measure recorded silence searches against the current chunk set.

A golden note that says "paid-up capital: 0 hits" is evidence only while the
corpus it was measured on still exists. G037-G040 were measured at 236 chunks
and the corpus was rebuilt to 230, so the numbers in prose can age without
anyone noticing. This module turns each recorded term into a count that can be
recomputed, and the test recomputes it.
"""
from __future__ import annotations

import re
from typing import Mapping, Sequence


def count(
    chunks: Sequence[Mapping[str, object]], term: str
) -> tuple[int, list[str]]:
    """Chunks where term starts at a word boundary, plus up to three ids.

    Suffixes are allowed, so "recovery agent" counts "recovery agents" and
    "commission" counts "Commissioner". A substring search would also count
    "defined" for "fine"; a strict trailing boundary would miss the plurals
    the 20 Nov search counted. This rule reproduces every note count.
    """
    pattern = re.compile(r"\b" + re.escape(term), re.IGNORECASE)
    hits = 0
    examples: list[str] = []
    for chunk in chunks:
        if pattern.search(str(chunk.get("text", ""))):
            hits += 1
            if len(examples) < 3:
                examples.append(str(chunk.get("chunk_id", "")))
    return hits, examples


def audit(
    chunks: Sequence[Mapping[str, object]],
    queries: Mapping[str, Mapping[str, object]],
) -> dict[str, object]:
    """One entry per question, with every term re-counted."""
    questions = []
    for q_id, spec in queries.items():
        terms = []
        for term in spec["terms"]:
            hits, examples = count(chunks, str(term))
            terms.append(
                {"term": str(term), "hits": hits, "examples": examples}
            )
        questions.append(
            {"q_id": q_id, "kind": spec["kind"], "terms": terms}
        )
    return {
        "n_chunks": len(chunks),
        "search": "case-insensitive word-start match over chunk text",
        "questions": questions,
    }