"""The fixed D15 sample and the blind hand-label template.

The sample is the first 20 answerable rows in golden order. It is fixed by
the golden file, not by which answers look interesting. The template carries
exactly what the judge sees: the question, the claim, and that claim's cited
quotes. It never carries the rendered answer, gold facts, source status, or
judge output.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

SAMPLE_SIZE = 20
LABELS = ("supported", "partial", "unsupported")


@dataclass(frozen=True)
class Sample:
    answers: tuple[dict, ...]
    refused: tuple[str, ...]


def select_sample(
    golden_rows: Sequence[dict],
    batch_rows: Sequence[dict],
    size: int = SAMPLE_SIZE,
) -> Sample:
    if size < 1:
        raise ValueError("sample size must be at least 1")
    by_qid = {str(row["q_id"]): row for row in batch_rows}
    answers: list[dict] = []
    refused: list[str] = []
    for golden_row in golden_rows:
        if golden_row.get("type") == "unanswerable":
            continue
        q_id = str(golden_row["q_id"])
        if q_id not in by_qid:
            raise ValueError(
                f"batch incomplete: {q_id} has no answer; "
                f"{len(answers)} of {size} answerable rows present"
            )
        row = by_qid[q_id]
        answers.append(row)
        answer = row.get("answer") or {}
        if answer.get("refuse"):
            refused.append(q_id)
        if len(answers) == size:
            break
    if len(answers) < size:
        raise ValueError(
            f"golden set has only {len(answers)} answerable rows; "
            f"sample size is {size}"
        )
    return Sample(answers=tuple(answers), refused=tuple(refused))


def label_rows(sample: Sample) -> list[dict]:
    rows: list[dict] = []
    for answer_row in sample.answers:
        q_id = str(answer_row["q_id"])
        answer = answer_row.get("answer") or {}
        if answer.get("refuse"):
            continue
        claims = answer.get("claims") or []
        if not claims:
            raise ValueError(f"{q_id} is not a refusal but has no claims")
        for index, claim in enumerate(claims):
            rows.append(
                {
                    "q_id": q_id,
                    "question": answer_row["question"],
                    "claim_index": index,
                    "claim": claim["text"],
                    "quotes": [
                        {
                            "doc_id": citation["doc_id"],
                            "page": citation["page"],
                            "quote": citation["quote"],
                        }
                        for citation in claim.get("citations") or []
                    ],
                    "label": "",
                    "note": "",
                }
            )
    return rows

def check_labels(sample: Sample, label_rows: Sequence[dict]) -> None:
    labels: dict[tuple[str, int], dict] = {}
    for row in label_rows:
        key = (str(row["q_id"]), int(row["claim_index"]))
        if key in labels:
            raise ValueError(
                f"duplicate label for {key[0]} claim {key[1]}"
            )
        labels[key] = row
    expected = 0
    for answer_row in sample.answers:
        q_id = str(answer_row["q_id"])
        if q_id in sample.refused:
            continue
        claims = (answer_row.get("answer") or {}).get("claims") or []
        for index in range(len(claims)):
            expected += 1
            key = (q_id, index)
            if key not in labels:
                raise ValueError(
                    f"labels incomplete: {q_id} claim {index} has no label; "
                    f"label the sample before judging"
                )
            label = labels[key].get("label")
            if label not in LABELS:
                raise ValueError(
                    f"invalid label at {q_id} claim {index}: {label!r} "
                    f"(allowed: {', '.join(LABELS)})"
                )
    if len(labels) != expected:
        raise ValueError(
            f"labels file has {len(labels)} rows; the sample has "
            f"{expected} claims"
        )