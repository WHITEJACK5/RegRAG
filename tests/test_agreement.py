"""Tests for claim-level agreement between hand labels and judge verdicts."""
from __future__ import annotations

import pytest

from regrag.eval.agreement import AgreementError, agreement_report


def make_rows(
    pairs: list[tuple[str, str]], per_answer: int = 2
) -> tuple[list[dict], list[dict]]:
    labels: list[dict] = []
    verdicts: dict[str, list[dict]] = {}
    for index, (human, judge) in enumerate(pairs):
        q_id = f"G{index // per_answer + 1:03d}"
        claim_index = index % per_answer
        labels.append(
            {"q_id": q_id, "claim_index": claim_index, "label": human}
        )
        verdicts.setdefault(q_id, []).append(
            {
                "claim_index": claim_index,
                "label": judge,
                "rationale": "test",
            }
        )
    judge_rows = [
        {"q_id": q_id, "model": "test-model", "verdicts": rows}
        for q_id, rows in verdicts.items()
    ]
    return labels, judge_rows


def known_pairs() -> list[tuple[str, str]]:
    return (
        [("supported", "supported")] * 20
        + [("supported", "unsupported")] * 5
        + [("unsupported", "supported")] * 10
        + [("unsupported", "unsupported")] * 15
    )


def test_perfect_agreement_is_one() -> None:
    labels, judge = make_rows(
        [
            ("supported", "supported"),
            ("supported", "supported"),
            ("partial", "partial"),
            ("partial", "partial"),
            ("unsupported", "unsupported"),
            ("unsupported", "unsupported"),
        ]
    )
    report = agreement_report(labels, judge)
    assert report.n_answers == 3
    assert report.n_claims == 6
    assert report.raw_agreement == 1.0
    assert report.kappa == 1.0
    assert report.matrix == ((2, 0, 0), (0, 2, 0), (0, 0, 2))


def test_known_kappa_matches_hand_calculation() -> None:
    labels, judge = make_rows(known_pairs())
    report = agreement_report(labels, judge)
    assert report.n_answers == 25
    assert report.n_claims == 50
    assert report.raw_agreement == pytest.approx(0.7)
    assert report.kappa == pytest.approx(0.4)


def test_matrix_rows_are_hand_labels_and_columns_are_judge() -> None:
    labels, judge = make_rows(
        [
            ("supported", "supported"),
            ("supported", "partial"),
            ("supported", "unsupported"),
            ("partial", "supported"),
            ("partial", "partial"),
            ("partial", "unsupported"),
            ("unsupported", "supported"),
            ("unsupported", "partial"),
            ("unsupported", "unsupported"),
        ],
        per_answer=3,
    )
    report = agreement_report(labels, judge)
    assert report.matrix == ((1, 1, 1), (1, 1, 1), (1, 1, 1))
    assert report.human_counts == (3, 3, 3)
    assert report.judge_counts == (3, 3, 3)
    assert report.raw_agreement == pytest.approx(1 / 3)


def test_marginals_follow_the_matrix() -> None:
    labels, judge = make_rows(
        [
            ("supported", "supported"),
            ("supported", "supported"),
            ("supported", "partial"),
            ("partial", "partial"),
            ("unsupported", "unsupported"),
        ]
    )
    report = agreement_report(labels, judge)
    assert report.human_counts == (3, 1, 1)
    assert report.judge_counts == (2, 2, 1)
    assert report.matrix == ((2, 1, 0), (0, 1, 0), (0, 0, 1))


def test_refusals_are_counted_but_carry_no_claims() -> None:
    labels, judge = make_rows(
        [("supported", "supported")] * 3
        + [("partial", "partial")] * 3
        + [("unsupported", "unsupported")] * 3,
        per_answer=1,
    )
    report = agreement_report(labels, judge, n_sample=10, n_refused=1)
    assert report.n_sample == 10
    assert report.n_refused == 1
    assert report.n_answers == 9
    assert report.n_claims == 9
    assert report.kappa == 1.0


def test_refusal_count_must_match_sample() -> None:
    labels, judge = make_rows(
        [("supported", "supported")] * 3, per_answer=1
    )
    with pytest.raises(AgreementError, match="labels cover 3"):
        agreement_report(labels, judge, n_sample=10, n_refused=1)


def test_missing_judged_answer_fails() -> None:
    labels, judge = make_rows([("supported", "supported")] * 4)
    with pytest.raises(AgreementError, match="unjudged: G002 claim 0"):
        agreement_report(labels, judge[:1])


def test_extra_judge_claim_fails() -> None:
    labels, judge = make_rows([("supported", "supported")] * 2)
    judge[0]["verdicts"].append(
        {"claim_index": 2, "label": "supported", "rationale": "test"}
    )
    with pytest.raises(
        AgreementError, match="not hand-labelled: G001 claim 2"
    ):
        agreement_report(labels, judge)


def test_duplicate_hand_label_fails() -> None:
    labels, judge = make_rows([("supported", "supported")] * 2)
    labels.append(dict(labels[0]))
    with pytest.raises(AgreementError, match="duplicate hand label"):
        agreement_report(labels, judge)


def test_duplicate_judge_verdict_fails() -> None:
    labels, judge = make_rows([("supported", "supported")] * 2)
    judge[0]["verdicts"].append(dict(judge[0]["verdicts"][0]))
    with pytest.raises(AgreementError, match="duplicate judge verdict"):
        agreement_report(labels, judge)


def test_invalid_hand_label_fails() -> None:
    labels, judge = make_rows([("supported", "supported")])
    labels[0]["label"] = "Support"
    with pytest.raises(AgreementError, match="invalid hand label"):
        agreement_report(labels, judge)


def test_single_label_everywhere_raises() -> None:
    labels, judge = make_rows([("supported", "supported")] * 4)
    with pytest.raises(AgreementError, match="kappa is undefined"):
        agreement_report(labels, judge)


def test_disagreement_can_be_negative() -> None:
    labels, judge = make_rows(
        [("supported", "unsupported"), ("unsupported", "supported")]
    )
    report = agreement_report(labels, judge)
    assert report.raw_agreement == 0.0
    assert report.kappa == pytest.approx(-1.0)


def test_empty_labels_raise() -> None:
    with pytest.raises(AgreementError, match="no hand-labelled claims"):
        agreement_report([], [])


def test_claim_index_must_be_an_integer() -> None:
    labels, judge = make_rows([("supported", "supported")])
    labels[0]["claim_index"] = "zero"
    with pytest.raises(AgreementError, match="non-integer claim_index"):
        agreement_report(labels, judge)


def test_report_dict_has_metrics_and_label_order() -> None:
    labels, judge = make_rows(known_pairs())
    payload = agreement_report(labels, judge).to_dict()
    assert payload["n_sample"] == 25
    assert payload["n_refused"] == 0
    assert payload["n_answers"] == 25
    assert payload["n_claims"] == 50
    assert payload["raw_agreement"] == pytest.approx(0.7)
    assert payload["kappa"] == pytest.approx(0.4)
    assert payload["labels"] == ["supported", "partial", "unsupported"]
    assert payload["matrix"] == [[20, 0, 5], [0, 0, 0], [10, 0, 15]]
    assert payload["human_counts"] == [25, 0, 25]
    assert payload["judge_counts"] == [30, 0, 20]