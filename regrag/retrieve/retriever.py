"""Hybrid retrieval for one question: dense + BM25 -> RRF -> full chunks.

Why a class: loading BGE-M3 costs seconds and must happen once per process,
not once per question. The instance owns the encoder, FAISS index, row -> id
map, BM25 index, and chunk map; `search` is the only hot path.

Why full chunks come back: RRF ranks chunk ids, but the prompt and the future
validator need text, pages, section, and block ids. Looking them up once here
keeps every downstream stage on the same objects.

Why timings are returned: D18 needs honest p50/p95 from persisted traces, not
remembered numbers. `load_seconds` is separate from per-question latency.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import faiss
from sentence_transformers import SentenceTransformer

from regrag.index import dense
from regrag.index.corpus import load_chunks
from regrag.index.sparse import SparseIndex
from regrag.retrieve.hybrid import rrf_fuse

POOL = 30
TOP_N = 6


@dataclass(frozen=True)
class Retrieval:
    query: str
    chunks: list[dict]
    dense_hits: list[dict]
    bm25_hits: list[dict]
    fused: list[dict]
    timings: dict[str, float]


class HybridRetriever:
    """One process-wide owner of the dense and sparse retrieval state."""

    def __init__(
        self,
        *,
        model: SentenceTransformer,
        index: faiss.Index,
        ids: list[str],
        chunks: list[dict],
        pool: int = POOL,
        top_n: int = TOP_N,
    ) -> None:
        if top_n < 1:
            raise ValueError("top_n must be positive")
        if pool < top_n:
            raise ValueError("pool must be at least top_n")
        corpus_ids = [chunk["chunk_id"] for chunk in chunks]
        if list(ids) != corpus_ids:
            raise ValueError("dense ids do not match the chunk order")
        if index.ntotal != len(ids):
            raise ValueError(
                f"index has {index.ntotal} rows but {len(ids)} ids"
            )

        self.model = model
        self.index = index
        self.ids = list(ids)
        self.chunks = list(chunks)
        self.pool = pool
        self.top_n = top_n
        self.by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
        self.sparse = SparseIndex(chunks)
        self.load_seconds = 0.0

    @classmethod
    def load(
        cls,
        *,
        model: SentenceTransformer | None = None,
        pool: int = POOL,
        top_n: int = TOP_N,
    ) -> "HybridRetriever":
        """Load model, index, ids, chunks, and BM25; measure the whole load."""
        t0 = time.perf_counter()
        index, ids = dense.load_index()
        chunks = load_chunks()
        if model is None:
            model = SentenceTransformer(dense.MODEL_NAME)
        retriever = cls(
            model=model,
            index=index,
            ids=ids,
            chunks=chunks,
            pool=pool,
            top_n=top_n,
        )
        retriever.load_seconds = time.perf_counter() - t0
        return retriever

    def search(self, question: str, top_n: int | None = None) -> Retrieval:
        """Retrieve full chunks for one question, best-first."""
        query = question.strip()
        if not query:
            raise ValueError("question is empty")
        limit = self.top_n if top_n is None else top_n
        if limit < 1:
            raise ValueError("top_n must be positive")
        if limit > self.pool:
            raise ValueError("top_n must not exceed pool")

        t0 = time.perf_counter()
        dense_hits = dense.search(
            self.index, self.ids, self.model, query, k=self.pool
        )
        t1 = time.perf_counter()
        bm25_hits = self.sparse.search(query, k=self.pool)
        t2 = time.perf_counter()
        fused = rrf_fuse([dense_hits, bm25_hits], top_n=limit)
        t3 = time.perf_counter()

        try:
            chunks = [self.by_id[hit["chunk_id"]] for hit in fused]
        except KeyError as exc:
            raise ValueError(
                f"fused id missing from corpus: {exc.args[0]!r}"
            ) from None

        return Retrieval(
            query=query,
            chunks=chunks,
            dense_hits=dense_hits,
            bm25_hits=bm25_hits,
            fused=fused,
            timings={
                "dense_seconds": round(t1 - t0, 4),
                "bm25_seconds": round(t2 - t1, 4),
                "fusion_seconds": round(t3 - t2, 4),
                "retrieval_seconds": round(t3 - t0, 4),
            },
        )