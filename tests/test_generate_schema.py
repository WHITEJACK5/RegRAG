import json

import pytest
from pydantic import ValidationError

from regrag.generate.schema import Answer, SchemaError, api_schema, parse_answer

def payload() -> dict:
    return {
        "claims": [
            {
                "text": "Loans above Rs 50 crore need a project report.",
                "citations": [
                    {
                        "doc_id": "rbi_iracp_2025",
                        "page": 12,
                        "quote": "project report",
                    }
                ],
            }
        ],
        "refuse": False,
        "reason": "",
    }


def test_valid_answer_round_trips():
    answer = Answer.model_validate(payload())
    assert answer.claims[0].citations[0].page == 12
    assert Answer.model_validate(answer.model_dump()) == answer


def test_claim_without_citations_is_rejected():
    data = payload()
    data["claims"][0]["citations"] = []
    with pytest.raises(ValidationError, match="at least 1 item"):
        Answer.model_validate(data)


def test_blank_claim_text_is_rejected():
    data = payload()
    data["claims"][0]["text"] = "   "
    with pytest.raises(ValidationError, match="at least 1 character"):
        Answer.model_validate(data)


def test_negative_page_is_rejected():
    data = payload()
    data["claims"][0]["citations"][0]["page"] = -1
    with pytest.raises(ValidationError, match="greater than or equal to 0"):
        Answer.model_validate(data)


def test_unknown_field_is_rejected():
    data = payload()
    data["confidence"] = 0.9
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        Answer.model_validate(data)


def test_refusal_with_claims_is_rejected():
    data = payload()
    data["refuse"] = True
    data["reason"] = "The corpus does not cover this."
    with pytest.raises(ValidationError, match="refusal must not contain claims"):
        Answer.model_validate(data)


def test_refusal_without_reason_is_rejected():
    data = payload()
    data["claims"] = []
    data["refuse"] = True
    data["reason"] = "   "
    with pytest.raises(ValidationError, match="refusal must state a reason"):
        Answer.model_validate(data)


def test_non_refusal_without_claims_is_rejected():
    data = payload()
    data["claims"] = []
    with pytest.raises(ValidationError, match="non-refusal must contain at least one claim"):
        Answer.model_validate(data)


def test_parse_answer_accepts_valid_json():
    answer = parse_answer(json.dumps(payload()))
    assert answer.refuse is False
    assert len(answer.claims) == 1


def test_parse_answer_rejects_malformed_json():
    with pytest.raises(SchemaError, match="answer does not match the contract"):
        parse_answer("{not json")


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def test_api_schema_strips_additional_properties():
    schema = api_schema(Answer)
    assert all("additionalProperties" not in node for node in walk(schema))


def test_api_schema_preserves_required_fields():
    schema = api_schema(Answer)
    assert set(schema["required"]) == {"claims", "refuse", "reason"}