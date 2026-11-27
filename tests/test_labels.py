import pytest

from regrag.eval.labels import label_rows, select_sample
from regrag.eval.labels import check_labels, label_rows, select_sample


def golden(q_id, row_type="lookup"):
    return {"q_id": q_id, "type": row_type, "question": f"Question {q_id}"}


def answered(q_id, *claims, refuse=False):
    return {
        "q_id": q_id,
        "type": "lookup",
        "question": f"Question {q_id}",
        "answer": {
            "claims": [
                {
                    "text": text,
                    "citations": [
                        {
                            "doc_id": "doc",
                            "page": 1,
                            "quote": f"quote for {text}",
                        }
                    ],
                }
                for text in claims
            ],
            "refuse": refuse,
            "reason": "no evidence" if refuse else "",
        },
    }


def test_sample_takes_answerable_rows_in_golden_order():
    sample = select_sample(
        [golden("G1"), golden("G2", "unanswerable"), golden("G3")],
        [answered("G3", "third"), answered("G1", "first")],
        size=2,
    )
    assert [row["q_id"] for row in sample.answers] == ["G1", "G3"]
    assert sample.refused == ()


def test_sample_fails_on_a_missing_answer():
    with pytest.raises(ValueError, match="G2"):
        select_sample(
            [golden("G1"), golden("G2")],
            [answered("G1", "first")],
            size=2,
        )


def test_sample_stops_at_the_requested_size():
    sample = select_sample(
        [golden("G1"), golden("G2"), golden("G3")],
        [answered("G1", "a"), answered("G2", "b"), answered("G3", "c")],
        size=2,
    )
    assert [row["q_id"] for row in sample.answers] == ["G1", "G2"]


def test_sample_records_refusals_without_dropping_them():
    sample = select_sample(
        [golden("G1"), golden("G2")],
        [answered("G1", refuse=True), answered("G2", "second")],
        size=2,
    )
    assert [row["q_id"] for row in sample.answers] == ["G1", "G2"]
    assert sample.refused == ("G1",)


def test_label_rows_skip_refusals():
    sample = select_sample(
        [golden("G1"), golden("G2")],
        [answered("G1", refuse=True), answered("G2", "second")],
        size=2,
    )
    rows = label_rows(sample)
    assert [row["q_id"] for row in rows] == ["G2"]


def test_label_rows_carry_only_question_claim_and_quotes():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    row = label_rows(sample)[0]
    assert set(row) == {
        "q_id",
        "question",
        "claim_index",
        "claim",
        "quotes",
        "label",
        "note",
    }
    assert row["question"] == "Question G1"
    assert row["claim"] == "first"
    assert row["quotes"] == [
        {"doc_id": "doc", "page": 1, "quote": "quote for first"}
    ]
    assert row["label"] == ""


def test_label_rows_number_claims_in_order():
    sample = select_sample(
        [golden("G1")], [answered("G1", "first", "second")], size=1
    )
    rows = label_rows(sample)
    assert [row["claim_index"] for row in rows] == [0, 1]
    assert [row["claim"] for row in rows] == ["first", "second"]


def test_label_rows_reject_a_non_refusal_without_claims():
    sample = select_sample([golden("G1")], [answered("G1")], size=1)
    with pytest.raises(ValueError, match="no claims"):
        label_rows(sample)


def test_check_labels_accepts_a_complete_sample():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    check_labels(
        sample,
        [{"q_id": "G1", "claim_index": 0, "label": "supported"}],
    )


def test_check_labels_rejects_a_missing_label():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    with pytest.raises(ValueError, match="G1 claim 0"):
        check_labels(sample, [])


def test_check_labels_rejects_an_invalid_label():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    with pytest.raises(ValueError, match="invalid label"):
        check_labels(
            sample,
            [{"q_id": "G1", "claim_index": 0, "label": "maybe"}],
        )


def test_check_labels_rejects_a_duplicate():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    with pytest.raises(ValueError, match="duplicate label"):
        check_labels(
            sample,
            [
                {"q_id": "G1", "claim_index": 0, "label": "supported"},
                {"q_id": "G1", "claim_index": 0, "label": "partial"},
            ],
        )


def test_check_labels_rejects_an_extra_row():
    sample = select_sample([golden("G1")], [answered("G1", "first")], size=1)
    with pytest.raises(ValueError, match="2 rows"):
        check_labels(
            sample,
            [
                {"q_id": "G1", "claim_index": 0, "label": "supported"},
                {"q_id": "G2", "claim_index": 0, "label": "supported"},
            ],
        )