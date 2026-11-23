"""D13 pipeline contracts, run with a fake retriever and fake client."""
import json
from types import SimpleNamespace

import pytest

from regrag.pipeline import answer_question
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
        "page": 1,
        "text": "Cooling-off lasts at least one day.",
    }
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
    def __init__(self, text, usage_metadata=None):
        self.response = FakeResponse(text, usage_metadata)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


class FakeClient:
    def __init__(self, text, usage_metadata=None):
        self.models = FakeModels(text, usage_metadata)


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


def test_pipeline_returns_evidence_prompt_and_render():
    result, _ = run()
    assert result.question == "What is the cooling-off period?"
    assert result.prompt.user.index("[page 1]") < result.prompt.user.index(
        "Cooling-off lasts"
    )
    assert result.rendered.startswith("1. Cooling-off lasts at least one day.")
    assert "[doc p.1]" in result.rendered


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