"""Claim-level agreement between the hand labels and the judge.

Cohen's kappa over the three labels, raw agreement, and the 3x3 confusion
matrix with marginals. The module is pure: it reads no files and calls no
model; `scripts/score_agreement.py` supplies the rows and writes the JSON.

Every hand-labelled claim must have exactly one judge verdict and vice versa.
A missing or extra claim is an error, not a silently smaller sample: dropping
a disagreement would bias both raw agreement and kappa.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from regrag.eval.labels import LABELS

POSITION = {label: index for index, label in enumerate(LABELS)}
Matrix = tuple[tuple[int, ...], ...]


class AgreementError(ValueError):
    """Raised when labels and verdicts cannot be paired exactly."""


@dataclass(frozen=True)
class AgreementReport:
    n_sample: int
    n_refused: int
    n_answers: int
    n_claims: int
    raw_agreement: float
    kappa: float
    matrix: Matrix
    human_counts: tuple[int, ...]
    judge_counts: tuple[int, ...]

    def to_dict(self) -> dict:
        return {
            "n_sample": self.n_sample,
            "n_refused": self.n_refused,
            "n_answers": self.n_answers,
            "n_claims": self.n_claims,
            "raw_agreement": round(self.raw_agreement, 4),
            "kappa": round(self.kappa, 4),
            "labels": list(LABELS),
            "matrix": [list(row) for row in self.matrix],
            "human_counts": list(self.human_counts),
            "judge_counts": list(self.judge_counts),
        }


def _key(q_id: object, claim_index: object, where: str) -> tuple[str, int]:
    text = "" if q_id is None else str(q_id).strip()
    if not text:
        raise AgreementError(f"{where} has no q_id")
    if not isinstance(claim_index, int) or isinstance(claim_index, bool):
        raise AgreementError(
            f"{where} {text} has a non-integer claim_index: "
            f"{claim_index!r}"
        )
    if claim_index < 0:
        raise AgreementError(
            f"{where} {text} has a negative claim_index"
        )
    return text, claim_index


def _label_index(rows: Sequence[dict]) -> dict[tuple[str, int], str]:
    indexed: dict[tuple[str, int], str] = {}
    for row in rows:
        key = _key(row.get("q_id"), row.get("claim_index"), "hand label")
        label = row.get("label")
        if label not in LABELS:
            raise AgreementError(
                f"invalid hand label at {key[0]} claim {key[1]}: "
                f"{label!r} (allowed: {', '.join(LABELS)})"
            )
        if key in indexed:
            raise AgreementError(
                f"duplicate hand label at {key[0]} claim {key[1]}"
            )
        indexed[key] = label
    return indexed


def _judge_index(rows: Sequence[dict]) -> dict[tuple[str, int], str]:
    indexed: dict[tuple[str, int], str] = {}
    for row in rows:
        q_id = row.get("q_id")
        verdicts = row.get("verdicts")
        if not isinstance(verdicts, list) or not verdicts:
            raise AgreementError(f"judge row {q_id!r} has no verdicts")
        for verdict in verdicts:
            if not isinstance(verdict, dict):
                raise AgreementError(
                    f"judge row {q_id!r} has a non-object verdict"
                )
            key = _key(q_id, verdict.get("claim_index"), "judge verdict")
            label = verdict.get("label")
            if label not in LABELS:
                raise AgreementError(
                    f"invalid judge label at {key[0]} claim {key[1]}: "
                    f"{label!r} (allowed: {', '.join(LABELS)})"
                )
            if key in indexed:
                raise AgreementError(
                    f"duplicate judge verdict at {key[0]} claim {key[1]}"
                )
            indexed[key] = label
    return indexed


def agreement_report(
    label_rows: Sequence[dict],
    judge_rows: Sequence[dict],
    *,
    n_sample: int | None = None,
    n_refused: int = 0,
) -> AgreementReport:
    if n_refused < 0:
        raise AgreementError("n_refused must be non-negative")

    label_index = _label_index(label_rows)
    judge_index = _judge_index(judge_rows)
    if not label_index:
        raise AgreementError("no hand-labelled claims")

    missing = sorted(set(label_index) - set(judge_index))
    extra = sorted(set(judge_index) - set(label_index))
    if missing or extra:
        parts: list[str] = []
        if missing:
            parts.append(
                "unjudged: "
                + ", ".join(
                    f"{q_id} claim {index}" for q_id, index in missing
                )
            )
        if extra:
            parts.append(
                "not hand-labelled: "
                + ", ".join(
                    f"{q_id} claim {index}" for q_id, index in extra
                )
            )
        raise AgreementError("; ".join(parts))

    n_answers = len({q_id for q_id, _ in label_index})
    if n_sample is None:
        n_sample = n_answers + n_refused
    if n_sample < n_refused:
        raise AgreementError(
            f"n_sample ({n_sample}) is smaller than n_refused ({n_refused})"
        )
    if n_sample - n_refused != n_answers:
        raise AgreementError(
            f"sample has {n_sample} answers and {n_refused} refusal(s), "
            f"so {n_sample - n_refused} answer(s) carry claims, but the "
            f"labels cover {n_answers}"
        )

    matrix = [[0] * len(LABELS) for _ in LABELS]
    human_counts = [0] * len(LABELS)
    judge_counts = [0] * len(LABELS)
    matches = 0
    for key in sorted(label_index):
        human = label_index[key]
        judge = judge_index[key]
        h = POSITION[human]
        j = POSITION[judge]
        matrix[h][j] += 1
        human_counts[h] += 1
        judge_counts[j] += 1
        if human == judge:
            matches += 1

    total = len(label_index)
    observed = matches / total
    expected = sum(
        human * judge for human, judge in zip(human_counts, judge_counts)
    ) / (total * total)
    if abs(1.0 - expected) < 1e-12:
        raise AgreementError(
            "kappa is undefined: both labellers used a single label"
        )
    kappa = (observed - expected) / (1.0 - expected)

    return AgreementReport(
        n_sample=n_sample,
        n_refused=n_refused,
        n_answers=n_answers,
        n_claims=total,
        raw_agreement=observed,
        kappa=kappa,
        matrix=tuple(tuple(row) for row in matrix),
        human_counts=tuple(human_counts),
        judge_counts=tuple(judge_counts),
    )