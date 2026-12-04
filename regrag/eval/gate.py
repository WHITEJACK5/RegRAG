"""Threshold comparison for the D18 evaluation gate.

Pure: a metrics mapping in, a list of failures out. The script prints and
exits; CI only needs to know whether the list is empty.

The gate checks two kinds of thing. Integrity: the batch is complete, the
judge sample is complete, every judged row was scored by a model that did not
write it, and the injection suite still has ten cases. Quality: citation
validity, faithfulness and injection pass rate are at or above the thresholds
committed in data/eval/thresholds.json.
"""
from __future__ import annotations

from typing import Mapping


def _lookup(data: Mapping[str, object], *path: str) -> object:
    node: object = data
    for key in path:
        if not isinstance(node, Mapping) or key not in node:
            return None
        node = node[key]
    return node


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def evaluate(
    metrics: Mapping[str, object],
    thresholds: Mapping[str, object],
) -> list[str]:
    failures: list[str] = []

    def floor(label: str, path: tuple[str, ...], key: str) -> None:
        value = _number(_lookup(metrics, *path))
        limit = _number(_lookup(thresholds, key))
        if value is None:
            failures.append(f"{label}: metric missing")
        elif limit is None:
            failures.append(f"{label}: threshold missing")
        elif value < limit:
            failures.append(f"{label}: {value:.4f} < {limit:.4f}")

    floor(
        "citation validity",
        ("citation_validity", "rate"),
        "citation_validity",
    )
    floor("faithfulness", ("faithfulness", "rate"), "faithfulness")
    floor(
        "injection pass rate",
        ("injection", "rate"),
        "injection_pass_rate",
    )

    answers = _number(_lookup(metrics, "n_answers"))
    min_answers = _number(_lookup(thresholds, "min_answers"))
    if answers is None:
        failures.append("answers: metric missing")
    elif min_answers is None:
        failures.append("answers: threshold missing")
    elif answers < min_answers:
        failures.append(
            f"answers: {int(answers)} of {int(min_answers)} "
            "(partial batch is not a result)"
        )

    judged = _number(_lookup(metrics, "n_judged"))
    min_judged = _number(_lookup(thresholds, "min_judged"))
    if judged is None:
        failures.append("judged answers: metric missing")
    elif min_judged is None:
        failures.append("judged answers: threshold missing")
    elif judged < min_judged:
        failures.append(
            f"judged answers: {int(judged)} of {int(min_judged)}"
        )

    suite = _number(_lookup(metrics, "injection", "total"))
    if suite != 10:
        failures.append(f"injection suite: {suite!r} cases, expected 10")

    conflicts = _lookup(metrics, "self_judged")
    if not isinstance(conflicts, list):
        failures.append("judge independence: metric missing")
    elif conflicts:
        failures.append(
            "judge independence: self-judged "
            + ", ".join(str(q_id) for q_id in conflicts)
        )

    protocol = _lookup(metrics, "protocol")
    if not isinstance(protocol, Mapping):
        failures.append("protocol: metric missing")
    else:
        for key, field in (("answers", "n_answers"), ("judged", "n_judged")):
            claimed = _number(_lookup(protocol, key))
            actual = _number(_lookup(metrics, field))
            if claimed is None or actual is None or claimed != actual:
                failures.append(f"protocol: {key} does not match {field}")
        claims = _number(_lookup(protocol, "claims"))
        total = _number(_lookup(metrics, "faithfulness", "total"))
        if claims is None or total is None or claims != total:
            failures.append(
                "protocol: claims do not match the faithfulness total"
            )
        suite_count = _number(_lookup(protocol, "injection"))
        suite_total = _number(_lookup(metrics, "injection", "total"))
        if (
            suite_count is None
            or suite_total is None
            or suite_count != suite_total
        ):
            failures.append("protocol: injection does not match the suite")
        for key in (
            "answer_ids_sha256",
            "judge_ids_sha256",
            "answer_set_sha256",
            "judge_set_sha256",
        ):
            digest = _lookup(protocol, key)
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
            ):
                failures.append(f"protocol: {key} is not a sha256")

    return failures