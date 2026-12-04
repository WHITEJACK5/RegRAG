"""Metric contracts: partial is not supported, refusals assert no citation."""
import pytest

from regrag.eval.metrics import (
    citation_validity,
    faithfulness,
    independence_conflicts,
    injection_summary,
    refusal_counts,
    summarize,
)


def row(
    q_id="G001",
    refuse=False,
    reports=None,
    type_="lookup",
    model="gemini-3.6-flash",
):
    if reports is None:
        reports = [{"ok": True, "checked": 2, "violations": []}]
    return {
        "q_id": q_id,
        "type": type_,
        "model": model,
        "answer": {"claims": [], "refuse": refuse, "reason": ""},
        "validation": reports,
    }


def verdict(label):
    return {"q_id": "G001", "verdicts": [{"claim_index": 0, "label": label}]}


def test_citation_validity_uses_the_final_report():
    rows = [
        row(
            reports=[
                {"ok": False, "checked": 2, "violations": [{"code": "x"}]},
                {"ok": True, "checked": 2, "violations": []},
            ]
        )
    ]
    result = citation_validity(rows)
    assert result == {"checked": 2, "violations": 0, "rate": 1.0}


def test_citation_validity_skips_refusals():
    rows = [
        row(refuse=True, reports=[{"ok": True, "checked": 0, "violations": []}]),
        row(q_id="G002", reports=[{"ok": True, "checked": 4, "violations": []}]),
    ]
    assert citation_validity(rows)["checked"] == 4


def test_citation_validity_raises_without_citations():
    with pytest.raises(ValueError, match="no citations"):
        citation_validity([row(refuse=True)])


def test_faithfulness_does_not_count_partial_as_supported():
    result = faithfulness([verdict("supported"), verdict("partial")])
    assert result["supported"] == 1
    assert result["partial"] == 1
    assert result["total"] == 2
    assert result["rate"] == 0.5


def test_faithfulness_rejects_an_unknown_label():
    with pytest.raises(ValueError, match="unknown label"):
        faithfulness([verdict("mostly")])


def test_refusal_counts_split_by_type():
    rows = [
        row(q_id="G001"),
        row(q_id="G019", type_="unanswerable", refuse=True),
        row(q_id="G020", type_="unanswerable", refuse=False),
    ]
    assert refusal_counts(rows) == {
        "unanswerable_total": 2,
        "unanswerable_refused": 1,
        "answerable_total": 1,
        "answerable_refused": 0,
        "either_total": 0,
        "either_refused": 0,
    }


def test_either_row_is_reported_separately():
    rows = [
        row(q_id="G002", type_="unanswerable", refuse=False),
        row(q_id="G019", type_="unanswerable", refuse=True),
    ]
    result = refusal_counts(rows, either={"G002"})
    assert result["unanswerable_total"] == 1
    assert result["unanswerable_refused"] == 1
    assert result["either_total"] == 1
    assert result["either_refused"] == 0


def test_injection_requires_the_full_suite():
    with pytest.raises(ValueError, match="expected 10"):
        injection_summary([{"passed": True}] * 9)


def test_independence_flags_only_self_judged_rows():
    batch = [
        {"q_id": "G001", "model": "gemini-3.6-flash"},
        {"q_id": "G021", "model": "gemini-3.8-flash"},
    ]
    judge = [
        {"q_id": "G001", "model": "gemini-3.6-flash"},
        {"q_id": "G021", "model": "gemini-3.6-flash"},
    ]
    assert independence_conflicts(judge, batch) == ["G001"]


def test_summarize_surfaces_the_self_judged_rows():
    batch = [row(q_id="G001")]
    batch[0]["answer"]["claims"] = [{"text": "one claim"}]
    judge = [
        {
            "q_id": "G001",
            "model": "gemini-3.6-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    injection = [{"passed": True} for _ in range(10)]
    summary = summarize(batch, judge, injection)
    assert summary["n_answers"] == 1
    assert summary["n_judged"] == 1
    assert summary["injection"]["rate"] == 1.0
    assert summary["self_judged"] == ["G001"]
    assert summary["protocol"]["claims"] == 1


def test_duplicate_answer_ids_are_rejected():
    batch = [row(q_id="G001"), row(q_id="G001")]
    judge = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    injection = [{"passed": True} for _ in range(10)]
    with pytest.raises(ValueError, match="duplicate answer q_id"):
        summarize(batch, judge, injection)


def test_judge_must_cover_every_claim():
    batch = [row(q_id="G001")]
    batch[0]["answer"]["claims"] = [{"text": "one"}, {"text": "two"}]
    judge = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    injection = [{"passed": True} for _ in range(10)]
    with pytest.raises(ValueError, match="verdicts cover"):
        summarize(batch, judge, injection)


def test_judge_row_must_match_an_answer():
    judge = [
        {
            "q_id": "G999",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    injection = [{"passed": True} for _ in range(10)]
    with pytest.raises(ValueError, match="no matching answer"):
        summarize([row(q_id="G001")], judge, injection)


def test_self_judging_ignores_a_provider_prefix():
    batch = [row(q_id="G001", model="gemini-3.6-flash")]
    judge = [{"q_id": "G001", "model": "models/gemini-3.6-flash"}]
    assert independence_conflicts(judge, batch) == ["G001"]


def _digest_of(batch, judge):
    injection = [{"passed": True} for _ in range(10)]
    return summarize(batch, judge, injection)["protocol"]


def test_answer_digest_changes_when_a_claim_changes():
    judge = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    first = [row(q_id="G001")]
    first[0]["answer"]["claims"] = [{"text": "one", "citations": []}]
    second = [row(q_id="G001")]
    second[0]["answer"]["claims"] = [{"text": "two", "citations": []}]
    assert (
        _digest_of(first, judge)["answer_set_sha256"]
        != _digest_of(second, judge)["answer_set_sha256"]
    )


def test_answer_digest_changes_when_the_validation_changes():
    judge = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    batch = [row(q_id="G001")]
    batch[0]["answer"]["claims"] = [{"text": "one", "citations": []}]
    before = _digest_of(batch, judge)["answer_set_sha256"]
    batch[0]["validation"][0]["violations"] = [{"code": "x"}]
    after = _digest_of(batch, judge)["answer_set_sha256"]
    assert before != after


def test_judge_digest_changes_when_a_verdict_changes():
    batch = [row(q_id="G001")]
    batch[0]["answer"]["claims"] = [{"text": "one", "citations": []}]
    supported = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "supported"}],
        }
    ]
    partial = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [{"claim_index": 0, "label": "partial"}],
        }
    ]
    assert (
        _digest_of(batch, supported)["judge_set_sha256"]
        != _digest_of(batch, partial)["judge_set_sha256"]
    )


def test_judge_digest_is_independent_of_verdict_order():
    batch = [row(q_id="G001")]
    batch[0]["answer"]["claims"] = [{"text": "one"}, {"text": "two"}]
    first = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [
                {"claim_index": 0, "label": "supported"},
                {"claim_index": 1, "label": "partial"},
            ],
        }
    ]
    second = [
        {
            "q_id": "G001",
            "model": "gemini-3.8-flash",
            "verdicts": [
                {"claim_index": 1, "label": "partial"},
                {"claim_index": 0, "label": "supported"},
            ],
        }
    ]
    assert (
        _digest_of(batch, first)["judge_set_sha256"]
        == _digest_of(batch, second)["judge_set_sha256"]
    )