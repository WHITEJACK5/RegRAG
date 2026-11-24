"""D14 page-index contracts: hand-made blocks and the real corpus."""
import json
from pathlib import Path

import pytest

from regrag.ingest.blocks import load_blocks
from regrag.validate.pages import PageIndexError, build_page_index

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_DIR = ROOT / "data" / "chunks"


def block(block_id: str, page: int, text: str, doc_id: str = "doc") -> dict:
    return {
        "block_id": block_id,
        "doc_id": doc_id,
        "page": page,
        "text": text,
    }


def test_blocks_join_per_page_in_natural_id_order():
    index = build_page_index(
        [
            block("doc_b10", 1, "ten"),
            block("doc_b2", 1, "two"),
            block("doc_b9", 2, "nine"),
            block("doc_b1", 1, "one"),
        ]
    )
    assert index[("doc", 1)] == "one\n\ntwo\n\nten"
    assert index[("doc", 2)] == "nine"


def test_documents_and_pages_do_not_leak_into_each_other():
    index = build_page_index(
        [
            block("a_b0", 1, "alpha", doc_id="a"),
            block("b_b0", 1, "beta", doc_id="b"),
            block("a_b1", 2, "gamma", doc_id="a"),
        ]
    )
    assert index == {
        ("a", 1): "alpha",
        ("a", 2): "gamma",
        ("b", 1): "beta",
    }


@pytest.mark.parametrize(
    "candidate, message",
    [
        ({"block_id": "", "doc_id": "d", "page": 1, "text": "x"}, "block_id"),
        ({"block_id": "b", "doc_id": "", "page": 1, "text": "x"}, "doc_id"),
        ({"block_id": "b", "doc_id": "d", "page": -1, "text": "x"}, "page"),
        ({"block_id": "b", "doc_id": "d", "page": True, "text": "x"}, "page"),
        ({"block_id": "b", "doc_id": "d", "page": 1, "text": "   "}, "text"),
    ],
)
def test_invalid_blocks_fail_loudly(candidate, message):
    with pytest.raises(PageIndexError, match=message):
        build_page_index([candidate])


def test_duplicate_block_ids_are_rejected():
    with pytest.raises(PageIndexError, match="duplicate"):
        build_page_index([block("d_b0", 1, "a"), block("d_b0", 2, "b")])


@pytest.fixture(scope="module")
def page_index():
    return build_page_index(load_blocks().values())


def test_real_page_9_and_10_hold_their_own_sections(page_index):
    page9 = page_index[("rbi_digital_lending_2025", 9)]
    page10 = page_index[("rbi_digital_lending_2025", 10)]
    assert "9. Loan disbursal, servicing and repayment" in page9
    assert "10. Cooling-off period" in page10
    assert "10. Cooling-off period" not in page9
    assert "9. Loan disbursal, servicing and repayment" not in page10


def test_real_page_9_holds_the_disbursal_rule(page_index):
    page9 = " ".join(
        page_index[("rbi_digital_lending_2025", 9)].split()
    )
    assert (
        "Disbursement of loan by the RE shall always be made into the bank "
        "account of the borrower"
    ) in page9


def test_synthetic_page_zero_exists(page_index):
    page0 = " ".join(page_index[("synthetic_policy_v1", 0)].split())
    assert (
        "neither lending service partners nor recovery agents may hold "
        "borrower funds"
    ) in page0


def test_every_chunk_page_has_indexed_text(page_index):
    checked = 0
    for path in sorted(CHUNKS_DIR.glob("*_chunks.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            chunk = json.loads(line)
            for page in chunk["pages"]:
                assert (chunk["doc_id"], page) in page_index, (
                    f"{chunk['chunk_id']} cites unindexed page {page}"
                )
                checked += 1
    assert checked > 236