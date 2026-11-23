"""D13 hybrid-retriever contracts, run against a deterministic fake encoder."""
import faiss
import numpy as np
import pytest

from regrag.retrieve.retriever import HybridRetriever


class FakeEncoder:
    name_or_path = "fake-encoder"

    def encode(self, texts, **kwargs):
        vectors = []
        for text in texts:
            v = np.zeros(8, dtype="float32")
            for i, char in enumerate(text[:8].ljust(8)):
                v[i] = (ord(char) % 97) / 97.0
            norm = np.linalg.norm(v) or 1.0
            vectors.append(v / norm)
        return np.array(vectors, dtype="float32")


CHUNKS = [
    {
        "chunk_id": "a",
        "doc_id": "d",
        "text": "cooling off period digital loan",
        "pages": [1],
        "section": "1",
        "block_ids": ["a1"],
    },
    {
        "chunk_id": "b",
        "doc_id": "d",
        "text": "know your customer identity",
        "pages": [2],
        "section": "2",
        "block_ids": ["b1"],
    },
    {
        "chunk_id": "c",
        "doc_id": "d",
        "text": "provisioning doubtful assets",
        "pages": [3],
        "section": "3",
        "block_ids": ["c1"],
    },
    {
        "chunk_id": "d",
        "doc_id": "d",
        "text": "grievance redressal complaint",
        "pages": [4],
        "section": "4",
        "block_ids": ["d1"],
    },
]


def make_retriever(pool=4, top_n=2):
    model = FakeEncoder()
    vectors = model.encode([chunk["text"] for chunk in CHUNKS])
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(np.ascontiguousarray(vectors.astype("float32")))
    return HybridRetriever(
        model=model,
        index=index,
        ids=[chunk["chunk_id"] for chunk in CHUNKS],
        chunks=CHUNKS,
        pool=pool,
        top_n=top_n,
    )


def test_search_returns_full_chunks_in_fused_order():
    result = make_retriever().search("cooling off period")
    assert len(result.chunks) == 2
    assert [chunk["chunk_id"] for chunk in result.chunks] == [
        hit["chunk_id"] for hit in result.fused
    ]
    assert all("text" in chunk and "block_ids" in chunk for chunk in result.chunks)


def test_pool_is_deeper_than_the_returned_top_n():
    result = make_retriever(pool=4, top_n=2).search("cooling off period")
    assert len(result.dense_hits) == 4
    assert len(result.bm25_hits) == 4
    assert len(result.fused) == 2


def test_timings_have_the_expected_keys():
    result = make_retriever().search("cooling off period")
    assert set(result.timings) == {
        "dense_seconds",
        "bm25_seconds",
        "fusion_seconds",
        "retrieval_seconds",
    }
    assert all(value >= 0 for value in result.timings.values())


def test_search_strips_the_question():
    result = make_retriever().search("  cooling off period  ")
    assert result.query == "cooling off period"


def test_rejects_ids_that_do_not_match_the_chunk_order():
    model = FakeEncoder()
    vectors = model.encode([chunk["text"] for chunk in CHUNKS])
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(np.ascontiguousarray(vectors.astype("float32")))
    with pytest.raises(ValueError, match="dense ids do not match"):
        HybridRetriever(
            model=model,
            index=index,
            ids=["b", "a", "c", "d"],
            chunks=CHUNKS,
        )


def test_rejects_pool_smaller_than_top_n():
    with pytest.raises(ValueError, match="pool must be at least top_n"):
        make_retriever(pool=2, top_n=3)


def test_index_row_count_must_match_ids():
    with pytest.raises(ValueError, match="index has 0 rows"):
        HybridRetriever(
            model=FakeEncoder(),
            index=faiss.IndexFlatIP(8),
            ids=[chunk["chunk_id"] for chunk in CHUNKS],
            chunks=CHUNKS,
        )


def test_search_rejects_a_blank_question():
    with pytest.raises(ValueError, match="question is empty"):
        make_retriever().search("   ")


def test_search_can_override_top_n_but_not_exceed_the_pool():
    retriever = make_retriever(pool=4, top_n=2)
    result = retriever.search("cooling off period", top_n=1)
    assert len(result.chunks) == 1
    assert len(result.fused) == 1
    with pytest.raises(ValueError, match="must not exceed pool"):
        retriever.search("cooling off period", top_n=5)