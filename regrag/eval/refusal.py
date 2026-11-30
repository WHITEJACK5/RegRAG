"""Refusal-signal analysis: AUC, threshold cuts, and the Pareto frontier.

A cut is a threshold on a score where higher means more answerable: refuse
when score < tau. Every cut is described by (false_refusals, false_answers).
No cut is best without a preference, so the frontier keeps the cuts that no
other cut beats on both counts.

The 2026-11-30 decision used this frontier to reject a retrieval gate: the
only cut that caught five of six negatives with zero false refusals sat in a
0.0035 gap. The acceptance rule lives in docs/DECISIONS.md.
"""
from __future__ import annotations


def auc(scores: list[float], labels: list[bool]) -> float:
    """P(answerable score > unanswerable score); ties count half."""
    pos = [s for s, flag in zip(scores, labels) if flag]
    neg = [s for s, flag in zip(scores, labels) if not flag]
    if not pos or not neg:
        raise ValueError("auc needs both classes")
    wins = 0.0
    for high in pos:
        for low in neg:
            if high > low:
                wins += 1.0
            elif high == low:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def cuts(
    scores: list[float],
    labels: list[bool],
    qids: list[str],
) -> list[dict]:
    """Every midpoint between adjacent scores, with its error composition."""
    unique = sorted(set(scores))
    out = []
    for low, high in zip(unique, unique[1:]):
        tau = (low + high) / 2.0
        refused = [
            q for q, s, flag in zip(qids, scores, labels) if flag and s < tau
        ]
        answered = [
            q
            for q, s, flag in zip(qids, scores, labels)
            if not flag and s >= tau
        ]
        out.append(
            {
                "tau": round(tau, 6),
                "gap": round(high - low, 6),
                "false_refusals": len(refused),
                "false_answers": len(answered),
                "refused_ids": refused,
                "answered_ids": answered,
            }
        )
    return out


def frontier(points: list[dict]) -> list[dict]:
    """Cuts not dominated on both error counts; widest gap per pair."""
    widest: dict[tuple[int, int], dict] = {}
    for cut in points:
        key = (cut["false_answers"], cut["false_refusals"])
        if key not in widest or cut["gap"] > widest[key]["gap"]:
            widest[key] = cut
    kept = []
    for cut in widest.values():
        dominated = any(
            other["false_answers"] <= cut["false_answers"]
            and other["false_refusals"] <= cut["false_refusals"]
            and (
                other["false_answers"] < cut["false_answers"]
                or other["false_refusals"] < cut["false_refusals"]
            )
            for other in widest.values()
        )
        if not dominated:
            kept.append(cut)
    return sorted(
        kept,
        key=lambda c: (c["false_answers"], c["false_refusals"], -c["gap"]),
    )