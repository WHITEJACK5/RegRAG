"""The silence record must cover the negatives and match the corpus."""
import json
from pathlib import Path

from regrag.eval.silence import count
from regrag.index.corpus import load_chunks

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
QUERIES = ROOT / "data" / "golden" / "silence_queries_v1.json"
ARTIFACT = ROOT / "data" / "eval" / "silence_v1.json"


def golden_rows():
    return [
        json.loads(line)
        for line in GOLDEN.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_queries_cover_exactly_the_unanswerable_questions():
    negatives = {
        row["q_id"]
        for row in golden_rows()
        if row["type"] == "unanswerable"
    }
    queries = json.loads(QUERIES.read_text(encoding="utf-8"))
    assert set(queries["questions"]) == negatives


def test_every_question_has_at_least_two_terms():
    queries = json.loads(QUERIES.read_text(encoding="utf-8"))
    for q_id, spec in queries["questions"].items():
        assert len(spec["terms"]) >= 2, q_id


def test_count_is_case_insensitive_and_bounded():
    chunks = [
        {"chunk_id": "a", "text": "The PAID-UP capital rule."},
        {"chunk_id": "b", "text": "paid up capital again"},
        {"chunk_id": "c", "text": "unrelated"},
    ]
    hits, examples = count(chunks, "Paid-Up Capital")
    assert hits == 1
    assert examples == ["a"]


def test_artifact_matches_the_current_corpus():
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    chunks = load_chunks()
    assert artifact["n_chunks"] == len(chunks)
    for row in artifact["questions"]:
        for term in row["terms"]:
            hits, _ = count(chunks, term["term"])
            assert term["hits"] == hits, (row["q_id"], term["term"])

def test_count_starts_at_a_word_boundary_but_allows_suffixes():
    chunks = [
        {"chunk_id": "a", "text": "a fine was imposed"},
        {"chunk_id": "b", "text": "the rule is defined elsewhere"},
        {"chunk_id": "c", "text": "recovery agents must behave"},
    ]
    assert count(chunks, "fine")[0] == 1
    assert count(chunks, "recovery agent")[0] == 1