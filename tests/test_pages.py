"""D13 page-marker contracts.

A marker is only useful if it is at the right offset, absent when no block map
is supplied, and never invented when the derivation disagrees with metadata.
"""
import pytest

from regrag.generate.pages import page_marked_text, page_segments
from regrag.index.corpus import load_chunks
from regrag.ingest.blocks import load_blocks

BLOCKS = {
    "b1": {"block_id": "b1", "page": 1, "text": "First page sentence."},
    "b2": {"block_id": "b2", "page": 2, "text": "Second page sentence."},
}
CHUNK = {
    "chunk_id": "doc_c0000",
    "text": "First page sentence.\n\nSecond page sentence.",
    "pages": [1, 2],
    "block_ids": ["b1", "b2"],
}


def test_segments_follow_page_order():
    segments = page_segments(CHUNK, BLOCKS)
    assert [page for page, _ in segments] == [1, 2]
    assert CHUNK["text"][segments[0][1]:].startswith("First")
    assert CHUNK["text"][segments[1][1]:].startswith("Second")


def test_markers_are_inserted_without_changing_words():
    marked = page_marked_text(CHUNK, BLOCKS)
    assert marked == (
        "[page 1]\nFirst page sentence.\n\n"
        "[page 2]\nSecond page sentence."
    )


def test_a_split_block_holds_its_page_until_the_next_anchor():
    # The chunker split block "a"; only its tail is in this chunk. Block "b"
    # is whole and anchors page 2, so the text before it belongs to page 1.
    blocks = {
        "a": {"block_id": "a", "page": 1, "text": "alpha beta gamma delta"},
        "b": {"block_id": "b", "page": 2, "text": "Second page sentence."},
    }
    chunk = {
        "chunk_id": "doc_c0001",
        "text": "gamma delta\n\nSecond page sentence.",
        "pages": [1, 2],
        "block_ids": ["a", "b"],
    }
    assert page_marked_text(chunk, blocks) == (
        "[page 1]\ngamma delta\n\n"
        "[page 2]\nSecond page sentence."
    )


def test_derived_pages_must_match_metadata():
    chunk = dict(CHUNK, text="First page sentence.")
    with pytest.raises(ValueError, match="do not match chunk pages"):
        page_segments(chunk, BLOCKS)


def test_unknown_block_id_raises():
    chunk = dict(CHUNK, block_ids=["b1", "missing"])
    with pytest.raises(ValueError, match="unknown block_id"):
        page_segments(chunk, BLOCKS)


def test_synthetic_page_zero_is_marked():
    chunk = {
        "chunk_id": "synthetic_policy_v1_c0000",
        "text": "Policy text.",
        "pages": [0],
        "block_ids": ["s0"],
    }
    blocks = {"s0": {"block_id": "s0", "page": 0, "text": "Policy text."}}
    assert page_marked_text(chunk, blocks) == "[page 0]\nPolicy text."


def test_real_cross_page_chunk_marks_both_pages():
    chunks = {chunk["chunk_id"]: chunk for chunk in load_chunks()}
    marked = page_marked_text(
        chunks["rbi_digital_lending_2025_c0007"], load_blocks()
    )
    assert marked.startswith("[page 9]\n")
    assert "[page 10]" in marked
    assert marked.index("[page 9]") < marked.index("[page 10]")