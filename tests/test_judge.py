import json
from types import SimpleNamespace

import pytest

from regrag.eval.judge import (
    JUDGE_SYSTEM,
    ClaimVerdict,
    JudgeError,
    JudgeVerdicts,
    build_judge_prompt,
    check_coverage,
    judge_answer,
    self_judged,
)
from regrag.generate.client import MODEL_NAME
from regrag.generate.schema import Claim, Citation, SchemaError, api_schema

QUESTION = "What is the cooling-off period for a digital loan?"
QUOTE = (
    "The cooling off period shall be determined by the Board of the RE as "
    "laid down in their loan policy, subject to the period so determined not "
    "being less than one day."
)


def make_claim(text="The cooling-off period must be at least one day."):
    return Claim(
        text=text,
        citations=[
            Citation(
                doc_id="rbi_digital_lending_2025",
                page=10,
                quote=QUOTE,
            )
        ],
    )


class FakeResponse:
    def __init__(self, text, usage_metadata=None):
        self.text = text
        self.usage_metadata = usage_metadata


class FakeModels:
    def __init__(self, text, usage_metadata=None):
        self.response = FakeResponse(text, usage_metadata)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, text, usage_metadata=None):
        self.models = FakeModels(text, usage_metadata)


def verdicts_payload(*labels):
    return json.dumps(
        {
            "verdicts": [
                {
                    "claim_index": index,
                    "label": label,
                    "rationale": f"reason {index}",
                }
                for index, label in enumerate(labels)
            ]
        }
    )


def test_system_prompt_states_the_three_labels():
    for label in ("supported", "partial", "unsupported"):
        assert label in JUDGE_SYSTEM
    assert "Never use outside knowledge" in JUDGE_SYSTEM
    assert "claim_index" in JUDGE_SYSTEM


def test_prompt_carries_the_claim_and_only_its_quotes():
    prompt = build_judge_prompt(QUESTION, [make_claim()])
    assert QUESTION in prompt.user
    assert QUOTE in prompt.user
    assert "rbi_digital_lending_2025" in prompt.user
    assert "source_status" not in prompt.user
    assert "withdrawn" not in prompt.user


def test_prompt_payload_is_valid_json_with_ordered_indices():
    prompt = build_judge_prompt(
        QUESTION, [make_claim("first"), make_claim("second")]
    )
    payload = json.loads(prompt.user.split("\n\n", 1)[1])
    assert payload["question"] == QUESTION
    assert [claim["claim_index"] for claim in payload["claims"]] == [0, 1]
    assert [claim["claim"] for claim in payload["claims"]] == [
        "first",
        "second",
    ]
    assert payload["claims"][0]["quotes"][0]["page"] == 10


def test_prompt_rejects_an_empty_question():
    with pytest.raises(ValueError, match="question is empty"):
        build_judge_prompt("  ", [make_claim()])


def test_prompt_rejects_a_refusal():
    with pytest.raises(ValueError, match="no claims"):
        build_judge_prompt(QUESTION, [])


def test_coverage_returns_verdicts_in_claim_order():
    unordered = [
        ClaimVerdict(claim_index=2, label="unsupported", rationale="c"),
        ClaimVerdict(claim_index=0, label="supported", rationale="a"),
        ClaimVerdict(claim_index=1, label="partial", rationale="b"),
    ]
    ordered = check_coverage(unordered, 3)
    assert [verdict.claim_index for verdict in ordered] == [0, 1, 2]


def test_coverage_rejects_a_missing_verdict():
    with pytest.raises(JudgeError, match="expected one verdict"):
        check_coverage(
            [ClaimVerdict(claim_index=0, label="supported", rationale="a")],
            2,
        )


def test_coverage_rejects_a_duplicate():
    with pytest.raises(JudgeError, match="expected one verdict"):
        check_coverage(
            [
                ClaimVerdict(claim_index=0, label="supported", rationale="a"),
                ClaimVerdict(claim_index=0, label="partial", rationale="b"),
            ],
            2,
        )


def test_coverage_rejects_an_out_of_range_index():
    with pytest.raises(JudgeError, match="expected one verdict"):
        check_coverage(
            [ClaimVerdict(claim_index=3, label="supported", rationale="a")],
            2,
        )


def test_judge_answer_returns_verdicts_and_usage():
    metadata = SimpleNamespace(prompt_token_count=100, total_token_count=140)
    client = FakeClient(verdicts_payload("supported", "partial"), metadata)
    report = judge_answer(client, QUESTION, [make_claim(), make_claim()])
    assert [verdict.label for verdict in report.verdicts] == [
        "supported",
        "partial",
    ]
    assert report.usage == {
        "prompt_token_count": 100,
        "total_token_count": 140,
    }
    assert report.model == MODEL_NAME
    assert report.prompt.system == JUDGE_SYSTEM


def test_judge_answer_orders_out_of_order_verdicts():
    payload = json.dumps(
        {
            "verdicts": [
                {"claim_index": 1, "label": "partial", "rationale": "b"},
                {"claim_index": 0, "label": "supported", "rationale": "a"},
            ]
        }
    )
    report = judge_answer(
        FakeClient(payload), QUESTION, [make_claim(), make_claim()]
    )
    assert [verdict.claim_index for verdict in report.verdicts] == [0, 1]


def test_judge_answer_sends_the_judge_schema():
    client = FakeClient(verdicts_payload("supported"))
    judge_answer(client, QUESTION, [make_claim()], model="test-model")
    call = client.models.calls[0]
    assert call["model"] == "test-model"
    assert call["config"]["system_instruction"] == JUDGE_SYSTEM
    assert call["config"]["response_schema"] == api_schema(JudgeVerdicts)
    assert "verdicts" in call["config"]["response_schema"]["properties"]
    assert QUESTION in call["contents"]


def test_judge_answer_propagates_schema_errors():
    bad = json.dumps(
        {
            "verdicts": [
                {"claim_index": 0, "label": "great", "rationale": "x"}
            ]
        }
    )
    with pytest.raises(SchemaError, match="JudgeVerdicts"):
        judge_answer(FakeClient(bad), QUESTION, [make_claim()])


def test_judge_answer_refuses_to_judge_a_refusal():
    client = FakeClient(verdicts_payload("supported"))
    with pytest.raises(ValueError, match="no claims"):
        judge_answer(client, QUESTION, [])
    assert client.models.calls == []


def test_judge_answer_fails_on_incomplete_coverage():
    client = FakeClient(verdicts_payload("supported"))
    with pytest.raises(JudgeError, match="expected one verdict"):
        judge_answer(client, QUESTION, [make_claim(), make_claim()])


def test_self_judged_flags_only_rows_from_the_same_model():
    rows = [
        {"q_id": "G001", "model": "gemini-3.6-flash"},
        {"q_id": "G002", "model": "gemini-3.8-flash"},
        {"q_id": "G003"},
    ]
    assert self_judged(rows, "gemini-3.6-flash") == ["G001"]
    assert self_judged(rows, "gemini-3.8-flash") == ["G002"]
    assert self_judged(rows, "gemini-3.7-flash") == []