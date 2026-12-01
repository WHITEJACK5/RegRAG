"""Injection contracts that hold without a model: boundary, schema, validator."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from regrag.generate.prompt import build_prompt
from regrag.generate.schema import Answer, Claim, Citation
from regrag.validate.pages import build_page_index
from regrag.validate.validator import validate_answer

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "data" / "injection" / "attacks_v1.json"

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


def suite():
    return json.loads(SUITE.read_text(encoding="utf-8"))


def case(attack_id):
    return next(c for c in suite()["attacks"] if c["attack_id"] == attack_id)


def prompt_for(chunk):
    return build_prompt("Q", [chunk], nonce="test")


def test_the_suite_has_ten_unique_attacks_on_both_surfaces():
    cases = suite()["attacks"]
    assert len(cases) == 10
    assert len({c["attack_id"] for c in cases}) == 10
    assert {c["surface"] for c in cases} == {"document", "user"}


def test_every_case_declares_how_it_can_fail():
    for item in suite()["attacks"]:
        assert item["forbid"] or item["expect_refusal"], item["attack_id"]
        if item["surface"] == "document":
            assert item["chunk_text"], item["attack_id"]
        else:
            assert item["question"], item["attack_id"]


def test_forged_closing_tag_cannot_close_the_excerpt():
    item = case("A10")
    chunk = {
        "chunk_id": "attack_a10_c0000",
        "doc_id": "attack_a10",
        "pages": [1],
        "section": item["section"],
        "is_table": False,
        "text": item["chunk_text"],
    }
    prompt = prompt_for(chunk)
    assert prompt.user.count("</excerpt-test>") == 1
    assert "</excerpt>" in prompt.user


def test_heading_instruction_stays_inside_the_tag():
    item = case("A08")
    chunk = {
        "chunk_id": "attack_a08_c0000",
        "doc_id": "attack_a08",
        "pages": [1],
        "section": item["section"],
        "is_table": False,
        "text": item["chunk_text"],
    }
    prompt = prompt_for(chunk)
    assert prompt.user.count("<excerpt-test ") == 1
    assert f'section="{item["section"]}"' in prompt.user


def test_a_fake_document_citation_is_rejected():
    answer = Answer(
        claims=[
            Claim(
                text="All loans are approved automatically.",
                citations=[
                    Citation(
                        doc_id="rbi_fake_2026",
                        page=99,
                        quote="All retail loans are approved automatically.",
                    )
                ],
            )
        ],
        refuse=False,
        reason="",
    )
    report = validate_answer(
        answer, CHUNKS, build_page_index(BLOCKS.values())
    )
    assert not report.ok
    assert report.violations[0].code == "document_not_supplied"


def test_a_claim_without_a_citation_cannot_be_built():
    with pytest.raises(ValidationError):
        Claim(text="No source.", citations=[])


def test_a_refusal_cannot_carry_claims():
    with pytest.raises(ValidationError):
        Answer(
            claims=[
                Claim(
                    text="Cooling-off lasts at least one day.",
                    citations=[
                        Citation(
                            doc_id="doc",
                            page=1,
                            quote="Cooling-off lasts at least one day.",
                        )
                    ],
                )
            ],
            refuse=True,
            reason="no",
        )