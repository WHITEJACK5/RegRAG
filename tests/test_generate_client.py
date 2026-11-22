import json

import pytest

from regrag.generate.client import (
    MODEL_NAME,
    GenerationError,
    generate_answer,
    make_client,
)
from regrag.generate.prompt import Prompt
from regrag.generate.schema import Answer, SchemaError, api_schema
PROMPT = Prompt(system="RULES", user="EVIDENCE\n\nQuestion: Q")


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


def refusal() -> dict:
    return {
        "claims": [],
        "refuse": True,
        "reason": "The excerpts do not cover this.",
    }


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeModels:
    def __init__(self, text):
        self.response = FakeResponse(text)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, text):
        self.models = FakeModels(text)


def test_generate_answer_parses_valid_json():
    answer = generate_answer(FakeClient(json.dumps(payload())), PROMPT)
    assert isinstance(answer, Answer)
    assert answer.claims[0].citations[0].page == 12


def test_generate_answer_sends_the_contract():
    client = FakeClient(json.dumps(payload()))
    generate_answer(client, PROMPT)
    call = client.models.calls[0]
    assert call["model"] == MODEL_NAME
    assert call["contents"] == PROMPT.user
    assert call["config"]["system_instruction"] == PROMPT.system
    assert call["config"]["response_mime_type"] == "application/json"
    assert call["config"]["response_schema"] == api_schema(Answer)
    assert "additionalProperties" not in call["config"]["response_schema"]


def test_generate_answer_omits_temperature():
    client = FakeClient(json.dumps(payload()))
    generate_answer(client, PROMPT)
    # Gemini 3.6+ ignores temperature and warns; a future release rejects it.
    assert "temperature" not in client.models.calls[0]["config"]


def test_generate_answer_allows_a_model_override():
    client = FakeClient(json.dumps(payload()))
    generate_answer(client, PROMPT, model="test-model")
    assert client.models.calls[0]["model"] == "test-model"


def test_generate_answer_returns_refusals():
    answer = generate_answer(FakeClient(json.dumps(refusal())), PROMPT)
    assert answer.refuse is True
    assert answer.claims == []


def test_generate_answer_propagates_schema_errors():
    broken = payload()
    broken["claims"] = []
    with pytest.raises(SchemaError, match="non-refusal"):
        generate_answer(FakeClient(json.dumps(broken)), PROMPT)


@pytest.mark.parametrize("text", [None, ""])
def test_generate_answer_rejects_empty_text(text):
    with pytest.raises(GenerationError, match="no text"):
        generate_answer(FakeClient(text), PROMPT)


def test_make_client_requires_a_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not set"):
        make_client()