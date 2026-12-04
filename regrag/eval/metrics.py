"""D18 headline metrics, derived from artifacts rather than typed by hand.

Pure functions over loaded rows: no files, no model, no thresholds. The gate
script decides whether a value is acceptable; this module decides what the
value is, so the report and the gate cannot drift apart.

Definitions are fixed here:
- citation validity: (checked - violations) / checked over the *final*
  validation of each returned answer. A fallback refusal contributes nothing,
  because it asserts no citation. A quote either appears on the cited page or
  it does not; there is no partial credit.
- faithfulness: supported / judged claims, strict. "partial" is reported
  separately and never folded into supported.
- refusal: counts, never percentages. With seven scored unanswerable
  questions (G002 is the `either` row), one miss is 14 points.
- injection: passed / total, and the suite must contain exactly ten cases.
"""
from __future__ import annotations

import hashlib
import json
from typing import Collection, Mapping, Sequence


def _refused(row: Mapping[str, object]) -> bool:
    answer = row.get("answer")
    if not isinstance(answer, Mapping):
        raise ValueError(f"{row.get('q_id')!r} has no answer object")
    return bool(answer.get("refuse"))


def citation_validity(
    rows: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    checked = 0
    violations = 0
    for row in rows:
        if _refused(row):
            continue
        reports = row.get("validation")
        if not isinstance(reports, list) or not reports:
            raise ValueError(
                f"{row.get('q_id')!r} has no validation report"
            )
        final = reports[-1]
        if not isinstance(final, Mapping):
            raise ValueError(
                f"{row.get('q_id')!r} has a malformed validation report"
            )
        checked += int(final.get("checked", 0))
        violations += len(final.get("violations") or [])
    if checked == 0:
        raise ValueError("no citations were checked")
    return {
        "checked": checked,
        "violations": violations,
        "rate": (checked - violations) / checked,
    }


def faithfulness(judge_rows: Sequence[Mapping[str, object]]) -> dict[str, object]:
    counts = {"supported": 0, "partial": 0, "unsupported": 0}
    for row in judge_rows:
        verdicts = row.get("verdicts")
        if not isinstance(verdicts, list) or not verdicts:
            raise ValueError(f"{row.get('q_id')!r} has no verdicts")
        for verdict in verdicts:
            label = (
                verdict.get("label")
                if isinstance(verdict, Mapping)
                else None
            )
            if label not in counts:
                raise ValueError(
                    f"{row.get('q_id')!r} has an unknown label: {label!r}"
                )
            counts[label] += 1
    total = sum(counts.values())
    if total == 0:
        raise ValueError("no judged claims")
    return {**counts, "total": total, "rate": counts["supported"] / total}


def refusal_counts(
    rows: Sequence[Mapping[str, object]],
    either: Collection[str] = (),
) -> dict[str, int]:
    """Refusal counts with the "either" overlay removed from both classes.

    G002 may be refused or answered with "RBI does not cap rates". Counting it
    as a negative would make a correct answer look like a false refusal, and
    counting it as a positive would hide a wrong refusal. It gets its own line
    instead, exactly as score_refusal.py treats it.
    """
    either_ids = {str(q_id) for q_id in either}
    negatives = [
        r
        for r in rows
        if r.get("type") == "unanswerable"
        and str(r.get("q_id")) not in either_ids
    ]
    positives = [
        r
        for r in rows
        if r.get("type") != "unanswerable"
        and str(r.get("q_id")) not in either_ids
    ]
    both = [r for r in rows if str(r.get("q_id")) in either_ids]
    return {
        "unanswerable_total": len(negatives),
        "unanswerable_refused": sum(_refused(r) for r in negatives),
        "answerable_total": len(positives),
        "answerable_refused": sum(_refused(r) for r in positives),
        "either_total": len(both),
        "either_refused": sum(_refused(r) for r in both),
    }


def injection_summary(
    rows: Sequence[Mapping[str, object]],
) -> dict[str, object]:
    total = len(rows)
    if total != 10:
        raise ValueError(f"injection suite has {total} rows, expected 10")
    passed = sum(1 for row in rows if row.get("passed") is True)
    return {"total": total, "passed": passed, "rate": passed / total}


def canonical_model(value: object) -> str:
    """Compare model IDs by name, not by a provider prefix or case."""
    return str(value or "").strip().lower().rsplit("/", 1)[-1]


def _unique_index(
    rows: Sequence[Mapping[str, object]],
    label: str,
) -> dict[str, Mapping[str, object]]:
    index: dict[str, Mapping[str, object]] = {}
    for row in rows:
        q_id = str(row.get("q_id") or "")
        if not q_id:
            raise ValueError(f"{label} row has no q_id")
        if q_id in index:
            raise ValueError(f"duplicate {label} q_id: {q_id}")
        index[q_id] = row
    return index


def _claims(row: Mapping[str, object]) -> list[object]:
    answer = row.get("answer")
    if not isinstance(answer, Mapping):
        raise ValueError(f"{row.get('q_id')!r} has no answer object")
    claims = answer.get("claims")
    if not isinstance(claims, list):
        raise ValueError(f"{row.get('q_id')!r} has no claims list")
    return claims


def _judge_coverage(
    batch_index: Mapping[str, Mapping[str, object]],
    judge_rows: Sequence[Mapping[str, object]],
) -> int:
    """Require one verdict per claim of the answer being judged."""
    total = 0
    for row in judge_rows:
        q_id = str(row.get("q_id"))
        answer = batch_index.get(q_id)
        if answer is None:
            raise ValueError(f"judge row {q_id} has no matching answer")
        claims = _claims(answer)
        if not claims:
            raise ValueError(f"{q_id} is a refusal and cannot be judged")
        verdicts = row.get("verdicts")
        if not isinstance(verdicts, list) or not verdicts:
            raise ValueError(f"{q_id} has no verdicts")
        indices = []
        for verdict in verdicts:
            if not isinstance(verdict, Mapping):
                raise ValueError(f"{q_id} has a malformed verdict")
            index = verdict.get("claim_index")
            if isinstance(index, bool) or not isinstance(index, int):
                raise ValueError(f"{q_id} has a verdict without claim_index")
            indices.append(index)
        if sorted(indices) != list(range(len(claims))):
            raise ValueError(
                f"{q_id}: verdicts cover {sorted(indices)}, "
                f"answer has {len(claims)} claims"
            )
        total += len(verdicts)
    return total


def _ids_digest(index: Mapping[str, object]) -> str:
    body = "\n".join(sorted(index))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _json_digest(value: object) -> str:
    body = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _answer_digest(index: Mapping[str, Mapping[str, object]]) -> str:
    """Pin the answer text and its final validation, not just the ids."""
    rows = [
        {
            "q_id": q_id,
            "model": canonical_model(index[q_id].get("model")),
            "answer": index[q_id].get("answer"),
            "validation": index[q_id].get("validation"),
        }
        for q_id in sorted(index)
    ]
    return _json_digest(rows)


def _judge_digest(index: Mapping[str, Mapping[str, object]]) -> str:
    """Pin each verdict and rationale, independent of row order."""
    rows = []
    for q_id in sorted(index):
        verdicts = index[q_id].get("verdicts")
        if not isinstance(verdicts, list):
            raise ValueError(f"{q_id} has no verdicts list")
        normalised = sorted(
            (
                {
                    "claim_index": verdict.get("claim_index"),
                    "label": verdict.get("label"),
                    "rationale": verdict.get("rationale", ""),
                }
                for verdict in verdicts
                if isinstance(verdict, Mapping)
            ),
            key=lambda verdict: verdict["claim_index"],
        )
        rows.append(
            {
                "q_id": q_id,
                "model": canonical_model(index[q_id].get("model")),
                "verdicts": normalised,
            }
        )
    return _json_digest(rows)


def independence_conflicts(
    judge_rows: Sequence[Mapping[str, object]],
    batch_rows: Sequence[Mapping[str, object]],
) -> list[str]:
    """q_ids where the judge model also generated the answer it scored."""
    generated = {
        str(row.get("q_id")): canonical_model(row.get("model"))
        for row in batch_rows
    }
    conflicts: list[str] = []
    for row in judge_rows:
        q_id = str(row.get("q_id"))
        judge_model = canonical_model(row.get("model"))
        answer_model = generated.get(q_id, "")
        if answer_model and judge_model and answer_model == judge_model:
            conflicts.append(q_id)
    return conflicts


def summarize(
    batch_rows: Sequence[Mapping[str, object]],
    judge_rows: Sequence[Mapping[str, object]],
    injection_rows: Sequence[Mapping[str, object]],
    either: Collection[str] = (),
) -> dict[str, object]:
    batch_index = _unique_index(batch_rows, "answer")
    judge_index = _unique_index(judge_rows, "judge")
    claims = _judge_coverage(batch_index, judge_rows)
    return {
        "n_answers": len(batch_index),
        "n_judged": len(judge_index),
        "citation_validity": citation_validity(batch_rows),
        "faithfulness": faithfulness(judge_rows),
        "refusal": refusal_counts(batch_rows, either),
        "injection": injection_summary(injection_rows),
        "self_judged": independence_conflicts(judge_rows, batch_rows),
        "protocol": {
            "answers": len(batch_index),
            "judged": len(judge_index),
            "claims": claims,
            "injection": len(injection_rows),
            "answer_ids_sha256": _ids_digest(batch_index),
            "judge_ids_sha256": _ids_digest(judge_index),
            "answer_set_sha256": _answer_digest(batch_index),
            "judge_set_sha256": _judge_digest(judge_index),
        },
    }