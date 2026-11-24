"""D14 citation-validator contracts, including the real cross-page chunk."""
import json
from pathlib import Path

import pytest

from regrag.generate.schema import Answer, Citation, Claim
from regrag.ingest.blocks import load_blocks
from regrag.validate.pages import build_page_index
from regrag.validate.validator import normalise, validate_answer

ROOT = Path(__file__).resolve().parent.parent


def make_answer(claims):
    return Answer(
        claims=[
            Claim(
                text=text,
                citations=[
                    Citation(doc_id=doc_id, page=page, quote=quote)
                    for doc_id, page, quote in citations
                ],
            )
            for text, citations in claims
        ],
        refuse=False,
        reason="",
    )


def refusal():
    return Answer(
        claims=[],
        refuse=True,
        reason="The excerpts do not answer this.",
    )


def chunk(doc_id, pages, text, chunk_id="c0"):
    return {
        "chunk_id": chunk_id,
        "doc_id": doc_id,
        "pages": pages,
        "section": "1. Test",
        "is_table": False,
        "text": text,
    }


CHUNK = chunk("doc", [1], "Cooling-off lasts at least one day.")
PAGES = {("doc", 1): "Cooling-off lasts at least one day."}

TWO_PAGE_CHUNK = chunk(
    "doc",
    [1, 2],
    "First page sentence.\n\nSecond page sentence.",
)
TWO_PAGES = {
    ("doc", 1): "First page sentence.",
    ("doc", 2): "Second page sentence.",
}


def test_exact_quote_passes():
    report = validate_answer(
        make_answer(
            [
                (
                    "Cooling-off lasts one day.",
                    [("doc", 1, "at least one day")],
                )
            ]
        ),
        [CHUNK],
        PAGES,
    )
    assert report.ok
    assert report.checked == 1
    assert report.violations == ()


def test_refusal_has_nothing_to_check():
    report = validate_answer(refusal(), [CHUNK], PAGES)
    assert report.ok
    assert report.checked == 0


def test_normalise_collapses_whitespace_but_keeps_case():
    assert normalise("  A\n\tB  ") == "A B"


def test_whitespace_differences_are_ignored():
    messy = chunk("doc", [1], "Line one\n   continues\there.")
    pages = {("doc", 1): "Line one\ncontinues here."}
    report = validate_answer(
        make_answer([("x", [("doc", 1, "Line one continues here.")])]),
        [messy],
        pages,
    )
    assert report.ok


def test_case_change_is_rejected():
    report = validate_answer(
        make_answer([("x", [("doc", 1, "Line One continues here.")])]),
        [chunk("doc", [1], "Line one continues here.")],
        {("doc", 1): "Line one continues here."},
    )
    assert [v.code for v in report.violations] == ["quote_not_in_excerpt"]


def test_page_marker_in_quote_is_rejected():
    report = validate_answer(
        make_answer(
            [
                (
                    "x",
                    [("doc", 1, "[page 1] Cooling-off lasts at least one day.")],
                )
            ]
        ),
        [CHUNK],
        PAGES,
    )
    assert [v.code for v in report.violations] == ["page_marker_in_quote"]


def test_quote_on_the_wrong_page_is_rejected():
    wrong = validate_answer(
        make_answer([("x", [("doc", 1, "Second page sentence.")])]),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    assert [v.code for v in wrong.violations] == ["quote_not_on_page"]

    right = validate_answer(
        make_answer([("x", [("doc", 2, "Second page sentence.")])]),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    assert right.ok


def test_cross_page_quote_is_rejected_on_both_pages():
    quote = "First page sentence. Second page sentence."
    for page in (1, 2):
        report = validate_answer(
            make_answer([("x", [("doc", page, quote)])]),
            [TWO_PAGE_CHUNK],
            TWO_PAGES,
        )
        assert [v.code for v in report.violations] == ["quote_not_on_page"]


def test_page_not_supplied():
    report = validate_answer(
        make_answer([("x", [("doc", 9, "First page sentence.")])]),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    assert [v.code for v in report.violations] == ["page_not_supplied"]


def test_document_not_supplied():
    report = validate_answer(
        make_answer([("x", [("other", 1, "First page sentence.")])]),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    assert [v.code for v in report.violations] == ["document_not_supplied"]


def test_every_citation_is_checked_and_numbered():
    report = validate_answer(
        make_answer(
            [
                ("One.", [("doc", 1, "First page sentence.")]),
                (
                    "Two.",
                    [
                        ("doc", 9, "First page sentence."),
                        ("other", 1, "First page sentence."),
                    ],
                ),
            ]
        ),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    assert report.checked == 3
    assert [v.code for v in report.violations] == [
        "page_not_supplied",
        "document_not_supplied",
    ]
    assert (
        report.violations[0].claim_index,
        report.violations[0].citation_index,
    ) == (1, 0)
    assert report.violations[0].describe().startswith("claim 2, citation 1:")


def test_report_serialises_one_based_numbers():
    report = validate_answer(
        make_answer([("x", [("doc", 9, "First page sentence.")])]),
        [TWO_PAGE_CHUNK],
        TWO_PAGES,
    )
    payload = report.to_dict()
    assert payload["ok"] is False
    assert payload["checked"] == 1
    assert payload["violations"][0]["claim"] == 1
    assert payload["violations"][0]["citation"] == 1
    assert payload["violations"][0]["code"] == "page_not_supplied"


def load_chunk(doc_stem, chunk_id):
    path = ROOT / "data" / "chunks" / f"{doc_stem}_chunks.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["chunk_id"] == chunk_id:
            return row
    raise AssertionError(f"missing chunk {chunk_id}")


@pytest.fixture(scope="module")
def real_pages():
    return build_page_index(load_blocks().values())


@pytest.fixture(scope="module")
def c0007():
    return load_chunk("rbi_digital_lending_2025", "rbi_digital_lending_2025_c0007")


PAGE9_QUOTE = "shall always be made into the bank account of the borrower"
PAGE10_QUOTE = "v. In case of delinquent loans"


def test_real_page_9_quote_passes(c0007, real_pages):
    report = validate_answer(
        make_answer(
            [
                (
                    "x",
                    [
                        (
                            "rbi_digital_lending_2025",
                            9,
                            PAGE9_QUOTE,
                        )
                    ],
                )
            ]
        ),
        [c0007],
        real_pages,
    )
    assert report.ok


def test_real_page_10_quote_passes(c0007, real_pages):
    report = validate_answer(
        make_answer(
            [
                (
                    "x",
                    [
                        (
                            "rbi_digital_lending_2025",
                            10,
                            PAGE10_QUOTE,
                        )
                    ],
                )
            ]
        ),
        [c0007],
        real_pages,
    )
    assert report.ok


def test_real_page_10_quote_is_rejected_on_page_9(c0007, real_pages):
    report = validate_answer(
        make_answer(
            [
                (
                    "x",
                    [
                        (
                            "rbi_digital_lending_2025",
                            9,
                            PAGE10_QUOTE,
                        )
                    ],
                )
            ]
        ),
        [c0007],
        real_pages,
    )
    assert [v.code for v in report.violations] == ["quote_not_on_page"]


def test_real_page_9_quote_is_rejected_on_page_10(c0007, real_pages):
    report = validate_answer(
        make_answer(
            [
                (
                    "x",
                    [
                        (
                            "rbi_digital_lending_2025",
                            10,
                            PAGE9_QUOTE,
                        )
                    ],
                )
            ]
        ),
        [c0007],
        real_pages,
    )
    assert [v.code for v in report.violations] == ["quote_not_on_page"]


def test_synthetic_page_zero_passes(real_pages):
    c0004 = load_chunk("synthetic_policy_v1", "synthetic_policy_v1_c0004")
    quote = (
        "Disbursal and repayment flow directly between the borrower's bank "
        "account and the Company"
    )
    report = validate_answer(
        make_answer([("x", [("synthetic_policy_v1", 0, quote)])]),
        [c0004],
        real_pages,
    )
    assert report.ok


def test_non_answer_is_rejected():
    with pytest.raises(TypeError, match="Answer"):
        validate_answer({"claims": []}, [CHUNK], PAGES)


def test_chunk_without_pages_fails_loudly():
    with pytest.raises(ValueError, match="pages"):
        validate_answer(
            make_answer([("x", [("doc", 1, "text")])]),
            [{"chunk_id": "c", "doc_id": "doc", "pages": [], "text": "text"}],
            PAGES,
        )


def test_chunk_without_text_fails_loudly():
    with pytest.raises(ValueError, match="text"):
        validate_answer(
            make_answer([("x", [("doc", 1, "text")])]),
            [{"chunk_id": "c", "doc_id": "doc", "pages": [1], "text": "  "}],
            PAGES,
        )