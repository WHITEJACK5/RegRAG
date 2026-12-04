"""D14 pipeline contracts: validation, one repair, fallback refusal."""
import json
from types import SimpleNamespace

import pytest

from regrag.generate.schema import SchemaError
from regrag.pipeline import FALLBACK_REASON, answer_question
from regrag.retrieve.retriever import Retrieval

CHUNKS = [
    {
        "chunk_id": "doc_c0000",
        "doc_id": "doc",
        "pages": [1],
        "section": "1. Test",
        "is_table": False,
        "text": "Cooling-off lasts at least one day.",
        "block_ids": ["b1"],
    }
]
BLOCKS = {
    "b1": {
        "block_id": "b1",
        "doc_id": "doc",
        "page": 1,
        "text": "Cooling-off lasts at least one day.",
    }
}

TWO_PAGE_CHUNKS = [
    {
        "chunk_id": "doc_c0001",
        "doc_id": "doc",
        "pages": [1, 2],
        "section": "1. Test",
        "is_table": False,
        "text": "First page sentence.\n\nSecond page sentence.",
        "block_ids": ["b1", "b2"],
    }
]
TWO_PAGE_BLOCKS = {
    "b1": {
        "block_id": "b1",
        "doc_id": "doc",
        "page": 1,
        "text": "First page sentence.",
    },
    "b2": {
        "block_id": "b2",
        "doc_id": "doc",
        "page": 2,
        "text": "Second page sentence.",
    },
}


def payload():
    return {
        "claims": [
            {
                "text": "Cooling-off lasts at least one day.",
                "citations": [
                    {
                        "doc_id": "doc",
                        "page": 1,
                        "quote": "at least one day",
                    }
                ],
            }
        ],
        "refuse": False,
        "reason": "",
    }


def bad_payload():
    return {
        "claims": [
            {
                "text": "Cooling-off lasts at least one day.",
                "citations": [
                    {
                        "doc_id": "doc",
                        "page": 1,
                        "quote": "not in the excerpt",
                    }
                ],
            }
        ],
        "refuse": False,
        "reason": "",
    }


def page_payload(page, quote):
    return {
        "claims": [
            {
                "text": "The second page has a sentence.",
                "citations": [
                    {"doc_id": "doc", "page": page, "quote": quote}
                ],
            }
        ],
        "refuse": False,
        "reason": "",
    }


def refusal():
    return {
        "claims": [],
        "refuse": True,
        "reason": "The excerpts do not answer this.",
    }


class FakeRetriever:
    def __init__(self, chunks=None):
        self.chunks = CHUNKS if chunks is None else chunks
        self.calls = []

    def search(self, question, top_n=None):
        self.calls.append((question, top_n))
        return Retrieval(
            query=question,
            chunks=self.chunks,
            dense_hits=[],
            bm25_hits=[],
            fused=[],
            timings={"retrieval_seconds": 0.01},
        )


class FakeResponse:
    def __init__(self, text, usage_metadata=None):
        self.text = text
        self.usage_metadata = usage_metadata


class FakeModels:
    def __init__(self, texts, usage_metadata=None):
        self.responses = [
            FakeResponse(text, usage_metadata) for text in texts
        ]
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("client called more times than scripted")
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, *texts, usage_metadata=None):
        self.models = FakeModels(list(texts), usage_metadata)


def run(text=None, usage_metadata=None, **kwargs):
    client = FakeClient(
        json.dumps(text if text is not None else payload()),
        usage_metadata=usage_metadata,
    )
    result = answer_question(
        "What is the cooling-off period?",
        retriever=FakeRetriever(),
        client=client,
        block_map=BLOCKS,
        **kwargs,
    )
    return result, client


def run_script(*texts, usage_metadata=None, **kwargs):
    client = FakeClient(*texts, usage_metadata=usage_metadata)
    result = answer_question(
        "What is the cooling-off period?",
        retriever=FakeRetriever(),
        client=client,
        block_map=BLOCKS,
        **kwargs,
    )
    return result, client


def run_with(chunks, blocks, *texts, usage_metadata=None):
    client = FakeClient(*texts, usage_metadata=usage_metadata)
    result = answer_question(
        "Q",
        retriever=FakeRetriever(chunks=chunks),
        client=client,
        block_map=blocks,
    )
    return result, client


def test_pipeline_returns_evidence_prompt_and_render():
    result, _ = run()
    assert result.question == "What is the cooling-off period?"
    assert result.prompt.user.index("[page 1]") < result.prompt.user.index(
        "Cooling-off lasts"
    )
    assert result.rendered.startswith("1. Cooling-off lasts at least one day.")
    assert "[doc p.1]" in result.rendered
    assert result.validation.ok
    assert result.attempts == 1


def test_pipeline_records_the_retrieval_call():
    retriever = FakeRetriever()
    answer_question(
        "What is the cooling-off period?",
        retriever=retriever,
        client=FakeClient(json.dumps(payload())),
        block_map=BLOCKS,
    )
    assert retriever.calls == [("What is the cooling-off period?", 6)]


def test_pipeline_records_usage_and_stage_timings():
    metadata = SimpleNamespace(
        prompt_token_count=100,
        candidates_token_count=20,
        total_token_count=120,
    )
    result, _ = run(usage_metadata=metadata)
    assert result.usage == {
        "prompt_token_count": 100,
        "candidates_token_count": 20,
        "total_token_count": 120,
    }
    assert set(result.timings) == {
        "retrieval_seconds",
        "prompt_seconds",
        "generation_seconds",
        "validation_seconds",
        "repair_prompt_seconds",
        "render_seconds",
        "total_seconds",
    }
    assert all(value >= 0 for value in result.timings.values())


def test_pipeline_passes_the_model_override_to_the_sdk():
    _, client = run(model="test-model")
    assert client.models.calls[0]["model"] == "test-model"


def test_pipeline_renders_a_refusal_and_still_captures_usage():
    metadata = SimpleNamespace(
        prompt_token_count=10,
        candidates_token_count=5,
        total_token_count=15,
    )
    result, _ = run(text=refusal(), usage_metadata=metadata)
    assert result.answer.refuse is True
    assert result.rendered == "Refused: The excerpts do not answer this."
    assert result.usage["total_token_count"] == 15
    assert result.validation.checked == 0
    assert result.fallback is False


def test_blank_question_fails_before_retrieval():
    retriever = FakeRetriever()
    with pytest.raises(ValueError, match="question is empty"):
        answer_question(
            "   ",
            retriever=retriever,
            client=FakeClient(json.dumps(payload())),
            block_map=BLOCKS,
        )
    assert retriever.calls == []


def test_empty_retrieval_fails_before_generation():
    with pytest.raises(ValueError, match="no excerpts"):
        answer_question(
            "Q",
            retriever=FakeRetriever(chunks=[]),
            client=FakeClient(json.dumps(payload())),
            block_map=BLOCKS,
        )


def test_valid_answer_uses_one_attempt_and_no_repair():
    result, client = run()
    assert result.attempts == 1
    assert result.repaired is False
    assert result.fallback is False
    assert result.repair_prompt is None
    assert len(result.validations) == 1
    assert result.validation is result.validations[-1]
    assert len(client.models.calls) == 1


def test_citation_failure_triggers_one_repair():
    result, client = run_script(
        json.dumps(bad_payload()),
        json.dumps(payload()),
    )
    assert result.attempts == 2
    assert result.repaired is True
    assert result.fallback is False
    assert len(result.validations) == 2
    assert not result.validations[0].ok
    assert result.validations[0].violations[0].code == "quote_not_in_excerpt"
    assert result.validations[1].ok
    assert result.answer.refuse is False
    assert result.rendered.startswith("1. Cooling-off lasts at least one day.")
    assert len(client.models.calls) == 2
    first, second = client.models.calls
    assert first["contents"] == second["contents"]
    assert "failed citation validation" in second["config"]["system_instruction"]
    assert "claim 1, citation 1" in second["config"]["system_instruction"]
    assert result.repair_prompt is not None
    assert result.repair_prompt.user == result.prompt.user


def test_repair_usage_is_summed():
    metadata = SimpleNamespace(
        prompt_token_count=100,
        candidates_token_count=20,
        thoughts_token_count=10,
        total_token_count=130,
    )
    result, _ = run_script(
        json.dumps(bad_payload()),
        json.dumps(payload()),
        usage_metadata=metadata,
    )
    assert result.usage == {
        "prompt_token_count": 200,
        "candidates_token_count": 40,
        "thoughts_token_count": 20,
        "total_token_count": 260,
    }


def test_failed_repair_falls_back_to_refusal():
    result, client = run_script(
        json.dumps(bad_payload()),
        json.dumps(bad_payload()),
    )
    assert result.attempts == 2
    assert result.repaired is False
    assert result.fallback is True
    assert result.answer.refuse is True
    assert result.answer.claims == []
    assert result.answer.reason == FALLBACK_REASON
    assert result.rendered == f"Refused: {FALLBACK_REASON}"
    assert len(result.validations) == 2
    assert not result.validations[0].ok
    assert not result.validations[1].ok
    assert len(client.models.calls) == 2


def test_fallback_usage_includes_both_calls():
    metadata = SimpleNamespace(
        prompt_token_count=10,
        candidates_token_count=5,
        total_token_count=15,
    )
    result, _ = run_script(
        json.dumps(bad_payload()),
        json.dumps(bad_payload()),
        usage_metadata=metadata,
    )
    assert result.usage["total_token_count"] == 30
    assert result.usage["prompt_token_count"] == 20


def test_schema_error_is_not_retried():
    client = FakeClient("not json")
    with pytest.raises(SchemaError):
        answer_question(
            "Q",
            retriever=FakeRetriever(),
            client=client,
            block_map=BLOCKS,
        )
    assert len(client.models.calls) == 1


def test_schema_error_during_repair_is_not_swallowed():
    client = FakeClient(json.dumps(bad_payload()), "not json")
    with pytest.raises(SchemaError):
        answer_question(
            "Q",
            retriever=FakeRetriever(),
            client=client,
            block_map=BLOCKS,
        )
    assert len(client.models.calls) == 2


def test_page_check_uses_the_parsed_page_index():
    result, client = run_with(
        TWO_PAGE_CHUNKS,
        TWO_PAGE_BLOCKS,
        json.dumps(page_payload(1, "Second page sentence.")),
        json.dumps(page_payload(2, "Second page sentence.")),
    )
    assert result.attempts == 2
    assert result.repaired is True
    assert result.validation.ok
    assert (
        result.validations[0].violations[0].code == "quote_not_on_page"
    )
    assert len(client.models.calls) == 2

def test_pipeline_surfaces_withdrawn_status_in_prompt_and_render():
    result, _ = run(source_status={"doc": "withdrawn"})
    assert 'source_status="withdrawn"' in result.prompt.user
    assert "(source withdrawn)" in result.rendered
    assert result.source_status == {"doc": "withdrawn"}



def test_question_is_redacted_before_retrieval():
    client = FakeClient(json.dumps(payload()))
    retriever = FakeRetriever()
    result = answer_question(
        "My PAN is ABCDE1234F and my email is ravi@example.com. "
        "What is the cooling-off period?",
        retriever=retriever,
        client=client,
        block_map=BLOCKS,
    )
    sent = retriever.calls[0][0]
    assert "ABCDE1234F" not in sent
    assert "ravi@example.com" not in sent
    assert "<PAN>" in sent
    assert "<EMAIL>" in sent
    assert result.question == sent


def test_redaction_never_touches_retrieved_text():
    chunks = [{**CHUNKS[0], "text": "PAN ABCDE1234F is on file."}]
    blocks = {"b1": {**BLOCKS["b1"], "text": "PAN ABCDE1234F is on file."}}
    answer = {
        "claims": [
            {
                "text": "The PAN is on file.",
                "citations": [
                    {
                        "doc_id": "doc",
                        "page": 1,
                        "quote": "PAN ABCDE1234F is on file.",
                    }
                ],
            }
        ],
        "refuse": False,
        "reason": "",
    }
    result, _ = run_with(chunks, blocks, json.dumps(answer))
    assert "ABCDE1234F" in result.prompt.user
    assert result.validation.ok

def test_stage_callback_reports_the_happy_path():
    stages = []
    run(on_stage=stages.append)
    assert stages == [
        "retrieving",
        "generating",
        "validating",
        "rendering",
    ]


def test_stage_callback_reports_the_repair_path():
    stages = []
    run_script(
        json.dumps(bad_payload()),
        json.dumps(payload()),
        on_stage=stages.append,
    )
    assert stages == [
        "retrieving",
        "generating",
        "validating",
        "repairing",
        "validating",
        "rendering",
    ]


def test_stage_callback_errors_do_not_break_answering():
    def boom(stage):
        raise RuntimeError("the browser went away")

    result, _ = run(on_stage=boom)
    assert result.answer.refuse is False