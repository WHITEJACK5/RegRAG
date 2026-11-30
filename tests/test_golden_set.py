"""Golden-set contract tests: the exam file is guarded like the manifest.

A typo in a gold answer poisons every future evaluation silently - a wrong
gold_page makes honest citations look wrong, a mistyped type breaks scoring.
So the golden set gets the same treatment as the parser output: invariants,
enforced by code, independent of any console.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
MANIFEST = ROOT / "data" / "MANIFEST.json"

REQUIRED_KEYS = {"q_id", "type", "question", "gold_answer", "gold_doc",
                 "gold_page", "gold_section", "key_facts", "notes","gold_chunks"}
ALLOWED_TYPES = {"lookup", "multihop", "numeric", "unanswerable"}


def _rows():
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    return [json.loads(l) for l in lines if l.strip()]


def test_every_row_has_full_schema():
    for r in _rows():
        assert REQUIRED_KEYS <= set(r), f"{r.get('q_id')}: missing keys"


def test_q_ids_are_unique():
    ids = [r["q_id"] for r in _rows()]
    assert len(ids) == len(set(ids)), "duplicate q_id"


def test_types_are_from_allowed_set():
    bad = [r["q_id"] for r in _rows() if r["type"] not in ALLOWED_TYPES]
    assert not bad, f"bad type in {bad}"


def test_answerables_have_gold_answer_and_provenance():
    for r in _rows():
        if r["type"] == "unanswerable":
            continue
        assert r["gold_answer"], f"{r['q_id']}: missing gold_answer"
        assert r["gold_doc"] and r["gold_page"] is not None, \
            f"{r['q_id']}: missing gold_doc/gold_page"


def test_gold_doc_exists_in_corpus():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    doc_ids = {d["doc_id"] for d in manifest["docs"]} | {"synthetic_policy_v1"}
    bad = [r["q_id"] for r in _rows()
           if r["type"] != "unanswerable" and r["gold_doc"] not in doc_ids]
    assert not bad, f"gold_doc not in corpus: {bad}"


def test_unanswerables_refuse_cleanly():
    for r in _rows():
        if r["type"] == "unanswerable":
            assert r["gold_answer"] is None and r["gold_doc"] is None, \
                f"{r['q_id']}: unanswerable must have null gold"


def test_unanswerables_document_their_silence():
    for r in _rows():
        if r["type"] == "unanswerable":
            assert len(r.get("notes", "")) > 40, \
                f"{r['q_id']}: unanswerable must record WHY the corpus is silent"


def test_every_type_is_represented():
    types = {r["type"] for r in _rows()}
    assert types == ALLOWED_TYPES, f"missing types: {ALLOWED_TYPES - types}"


def test_gold_answers_are_not_placeholders():
    bad = [r["q_id"] for r in _rows()
           if r["type"] != "unanswerable"
           and (r["gold_answer"].strip() == r["question"].strip()
                or any(t in r["gold_answer"].upper() for t in ("TODO", "TBD", "FIXME")))]
    assert not bad, f"placeholder gold answer in {bad}"


def test_key_facts_shape():
    for r in _rows():
        if r["type"] == "unanswerable":
            assert r["key_facts"] == [], f"{r['q_id']}: unanswerable key_facts must be empty"
        else:
            assert 2 <= len(r["key_facts"]) <= 4, \
                f"{r['q_id']}: key_facts must be 2-4 short strings"



def _chunk_ids():
    ids = set()
    for f in sorted((ROOT / "data" / "chunks").glob("*_chunks.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                ids.add(json.loads(line)["chunk_id"])
    return ids


def test_answerables_have_gold_chunks():
    for r in _rows():
        if r["type"] == "unanswerable":
            continue
        gc = r.get("gold_chunks")
        assert isinstance(gc, list) and gc and all(isinstance(c, str) for c in gc), \
            f"{r['q_id']}: answerable needs non-empty gold_chunks"


def test_gold_chunks_exist_in_corpus():
    ids = _chunk_ids()
    bad = [(r["q_id"], c) for r in _rows() for c in r.get("gold_chunks", [])
           if c not in ids]
    assert not bad, f"gold_chunks referencing unknown chunks: {bad}"


def test_unanswerables_have_empty_gold_chunks():
    for r in _rows():
        if r["type"] == "unanswerable":
            assert r.get("gold_chunks") == [], \
                f"{r['q_id']}: unanswerable gold_chunks must be empty"


def _chunks():
    chunks = {}
    for f in sorted((ROOT / "data" / "chunks").glob("*_chunks.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                c = json.loads(line)
                chunks[c["chunk_id"]] = c
    return chunks


def _norm_section(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).strip()


def test_gold_page_is_covered_by_gold_chunks():
    chunks = _chunks()
    for r in _rows():
        if r["type"] == "unanswerable":
            continue
        pages = {p for cid in r["gold_chunks"] for p in chunks[cid]["pages"]}
        assert r["gold_page"] in pages, (
            f"{r['q_id']}: gold_page {r['gold_page']} not in {sorted(pages)}"
        )


def test_gold_section_matches_a_gold_chunk():
    chunks = _chunks()
    for r in _rows():
        if r["type"] == "unanswerable":
            continue
        gs = _norm_section(r["gold_section"])
        sections = [_norm_section(chunks[cid]["section"]) for cid in r["gold_chunks"]]
        assert any(gs in s or s in gs for s in sections), (
            f"{r['q_id']}: {r['gold_section']!r} does not match {sections}"
        )


def test_multihop_needs_two_chunks():
    bad = [r["q_id"] for r in _rows()
           if r["type"] == "multihop" and len(r["gold_chunks"]) < 2]
    assert not bad, f"multihop rows with fewer than two gold chunks: {bad}"


def test_composition_is_frozen():
    types = [r["type"] for r in _rows()]
    assert len(types) == 40
    assert types.count("lookup") == 14
    assert types.count("numeric") == 8
    assert types.count("multihop") == 10
    assert types.count("unanswerable") == 8