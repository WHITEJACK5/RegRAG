import json
from types import SimpleNamespace

import pytest
from pydantic import BaseModel
from regrag.generate.client import (
    MAX_OUTPUT_TOKENS,
    MODEL_NAME,
    GenerationError,
    generate_answer,
    generate_answer_with_usage,
    generate_structured_with_usage,
    make_client,
)
from regrag.generate.prompt import Prompt
from regrag.generate.schema import Answer, SchemaError, api_schema
PROMPT = Prompt(system="RULES", user="EVIDENCE\n\nQuestion: Q")
class Toy(BaseModel):
    n: int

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
    assert "tools" not in call["config"]
    assert call["config"]["response_mime_type"] == "application/json"
    assert call["config"]["response_schema"] == api_schema(Answer)
    assert "additionalProperties" not in call["config"]["response_schema"]


def test_generate_answer_omits_temperature():
    client = FakeClient(json.dumps(payload()))
    generate_answer(client, PROMPT)
    # Gemini 3.6+ ignores temperature and warns; a future release rejects it.
    assert "temperature" not in client.models.calls[0]["config"]


def test_generate_answer_caps_output_tokens():
    client = FakeClient(json.dumps(payload()))
    generate_answer(client, PROMPT)
    assert (
        client.models.calls[0]["config"]["max_output_tokens"]
        == MAX_OUTPUT_TOKENS
    )

    text_client = FakeClient(json.dumps(payload()))
    generate_answer_with_usage(text_client, PROMPT, transport="text")
    assert (
        text_client.models.calls[0]["config"]["max_output_tokens"]
        == MAX_OUTPUT_TOKENS
    )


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

def test_usage_variant_returns_the_answer_and_an_empty_usage_map():
    result = generate_answer_with_usage(FakeClient(json.dumps(payload())), PROMPT)
    assert isinstance(result.answer, Answer)
    assert result.usage == {}


def test_usage_metadata_is_extracted_from_the_response():
    metadata = SimpleNamespace(
        prompt_token_count=3252,
        candidates_token_count=97,
        thoughts_token_count=835,
        total_token_count=4184,
        cached_content_token_count=None,
    )
    result = generate_answer_with_usage(
        FakeClient(json.dumps(payload()), usage_metadata=metadata), PROMPT
    )
    assert result.usage == {
        "prompt_token_count": 3252,
        "candidates_token_count": 97,
        "thoughts_token_count": 835,
        "total_token_count": 4184,
    }


def test_usage_drops_non_integer_values():
    metadata = SimpleNamespace(
        prompt_token_count=None,
        candidates_token_count="30",
        total_token_count=150,
    )
    result = generate_answer_with_usage(
        FakeClient(json.dumps(payload()), usage_metadata=metadata), PROMPT
    )
    assert result.usage == {"total_token_count": 150}


def test_usage_is_captured_on_a_refusal():
    metadata = SimpleNamespace(
        prompt_token_count=10,
        candidates_token_count=5,
        total_token_count=15,
    )
    result = generate_answer_with_usage(
        FakeClient(json.dumps(refusal()), usage_metadata=metadata), PROMPT
    )
    assert result.answer.refuse is True
    assert result.usage["total_token_count"] == 15



def test_structured_call_parses_the_given_schema():
    result = generate_structured_with_usage(
        FakeClient('{"n": 3}'), PROMPT, Toy
    )
    assert result.value == Toy(n=3)
    assert result.usage == {}


def test_structured_call_sends_the_given_schema():
    client = FakeClient('{"n": 3}')
    generate_structured_with_usage(client, PROMPT, Toy, model="test-model")
    call = client.models.calls[0]
    assert call["model"] == "test-model"
    assert call["contents"] == PROMPT.user
    assert call["config"]["system_instruction"] == PROMPT.system
    assert call["config"]["response_schema"] == api_schema(Toy)
    assert "additionalProperties" not in call["config"]["response_schema"]


def test_structured_call_propagates_schema_errors():
    with pytest.raises(SchemaError, match="Toy"):
        generate_structured_with_usage(
            FakeClient('{"n": "three"}'), PROMPT, Toy
        )


@pytest.mark.parametrize("text", [None, ""])
def test_structured_call_rejects_empty_text(text):
    with pytest.raises(GenerationError, match="no text"):
        generate_structured_with_usage(FakeClient(text), PROMPT, Toy)


def test_structured_call_captures_usage():
    metadata = SimpleNamespace(prompt_token_count=40, total_token_count=55)
    result = generate_structured_with_usage(
        FakeClient('{"n": 3}', usage_metadata=metadata), PROMPT, Toy
    )
    assert result.usage == {
        "prompt_token_count": 40,
        "total_token_count": 55,
    }

def test_text_transport_sends_no_server_schema():
    client = FakeClient(json.dumps(payload()))
    generate_structured_with_usage(client, PROMPT, Answer, transport="text")
    config = client.models.calls[0]["config"]
    assert "response_schema" not in config
    assert "response_mime_type" not in config
    assert config["system_instruction"] == PROMPT.system


def test_text_transport_strips_a_json_fence():
    fenced = "```json\n" + json.dumps(payload()) + "\n```"
    result = generate_structured_with_usage(
        FakeClient(fenced), PROMPT, Answer, transport="text"
    )
    assert isinstance(result.value, Answer)


def test_unknown_transport_is_rejected():
    with pytest.raises(ValueError):
        generate_structured_with_usage(
            FakeClient(json.dumps(payload())),
            PROMPT,
            Answer,
            transport="xml",
        )