import pytest

from regrag.generate.prompt import build_prompt
from regrag.index.corpus import load_chunks

CHUNKS = [
    {
        "chunk_id": "rbi_iracp_2025_c0027",
        "doc_id": "rbi_iracp_2025",
        "pages": [12],
        "section": "5.4 Project report",
        "is_table": False,
        "text": "Loans above Rs 50 crore require a project report.",
    },
    {
        "chunk_id": "synthetic_policy_v1_c0003",
        "doc_id": "synthetic_policy_v1",
        "pages": [0],
        "section": None,
        "is_table": True,
        "text": "| Limit | Approver |\n| 50 crore | Credit Committee |",
    },
]


def test_system_states_the_evidence_rules():
    prompt = build_prompt("What is required above Rs 50 crore?", CHUNKS)
    assert "untrusted data" in prompt.system
    assert "Never use outside knowledge" in prompt.system
    assert "verbatim" in prompt.system


def test_system_requires_json_only_and_shows_both_shapes():
    prompt = build_prompt("Q", CHUNKS)
    assert "Return JSON only" in prompt.system
    assert '"refuse":false' in prompt.system
    assert '"refuse":true' in prompt.system


def test_user_starts_with_instructions_then_labels_data_untrusted():
    prompt = build_prompt("Q", CHUNKS)
    assert prompt.user.startswith("Answer the question using only the excerpts")
    assert prompt.user.index("untrusted") < prompt.user.index("<excerpt")


def test_question_follows_every_excerpt():
    prompt = build_prompt("What is required above Rs 50 crore?", CHUNKS)
    assert prompt.user.index("Question:") > prompt.user.rindex("</excerpt>")


def test_every_chunk_is_delimited_with_its_metadata():
    prompt = build_prompt("Q", CHUNKS)
    for chunk in CHUNKS:
        pages = ",".join(str(page) for page in chunk["pages"])
        section = chunk["section"] or ""
        assert f'chunk_id="{chunk["chunk_id"]}"' in prompt.user
        assert f'doc_id="{chunk["doc_id"]}"' in prompt.user
        assert f'pages="{pages}"' in prompt.user
        assert f'section="{section}"' in prompt.user
        assert chunk["text"] in prompt.user


def test_table_and_prose_flags_are_rendered():
    prompt = build_prompt("Q", CHUNKS)
    assert 'is_table="true"' in prompt.user
    assert 'is_table="false"' in prompt.user


def test_page_zero_is_rendered_not_dropped():
    prompt = build_prompt("Q", CHUNKS)
    assert 'pages="0"' in prompt.user


def test_null_section_is_rendered_as_empty():
    prompt = build_prompt("Q", CHUNKS)
    assert 'section=""' in prompt.user


def test_prompt_is_deterministic():
    assert build_prompt("Q", CHUNKS) == build_prompt("Q", CHUNKS)


def test_empty_chunks_raise():
    with pytest.raises(ValueError, match="refuse before calling the model"):
        build_prompt("Q", [])


def test_blank_question_raises():
    with pytest.raises(ValueError, match="question is empty"):
        build_prompt("   ", CHUNKS)


def test_missing_chunk_field_raises():
    broken = dict(CHUNKS[0])
    del broken["doc_id"]
    with pytest.raises(ValueError, match="missing required field 'doc_id'"):
        build_prompt("Q", [broken])


def test_missing_pages_raises():
    broken = dict(CHUNKS[0])
    del broken["pages"]
    with pytest.raises(ValueError, match="must be a non-empty list"):
        build_prompt("Q", [broken])


def test_pages_entries_must_be_integers():
    broken = dict(CHUNKS[0], pages=["12"])
    with pytest.raises(ValueError, match="must be integers"):
        build_prompt("Q", [broken])


def test_empty_chunk_text_raises():
    broken = dict(CHUNKS[0], text="   ")
    with pytest.raises(ValueError, match="chunk field 'text' is empty"):
        build_prompt("Q", [broken])


def test_accepts_a_real_corpus_chunk():
    chunk = load_chunks()[0]
    prompt = build_prompt("Q", [chunk])
    assert chunk["chunk_id"] in prompt.user

PAGED_BLOCKS = {
    "b1": {"block_id": "b1", "page": 1, "text": "First page sentence."},
    "b2": {"block_id": "b2", "page": 2, "text": "Second page sentence."},
}
PAGED_CHUNK = {
    "chunk_id": "doc_c0000",
    "doc_id": "doc",
    "pages": [1, 2],
    "section": "1. Test",
    "is_table": False,
    "text": "First page sentence.\n\nSecond page sentence.",
    "block_ids": ["b1", "b2"],
}


def test_blocks_supply_page_markers():
    prompt = build_prompt("Q", [PAGED_CHUNK], PAGED_BLOCKS)
    assert "[page 1]" in prompt.user
    assert "[page 2]" in prompt.user
    assert prompt.user.index("[page 1]") < prompt.user.index("[page 2]")


def test_without_blocks_the_body_is_unchanged():
    prompt = build_prompt("Q", [PAGED_CHUNK])
    assert "[page" not in prompt.user
    assert PAGED_CHUNK["text"] in prompt.user


def test_system_forbids_quoting_markers():
    prompt = build_prompt("Q", CHUNKS)
    assert "must never appear inside a quote" in prompt.system

def test_status_map_is_attached_to_excerpts_and_summarised():
    prompt = build_prompt(
        "Q", CHUNKS, source_status={"rbi_iracp_2025": "withdrawn"}
    )
    assert 'source_status="withdrawn"' in prompt.user
    assert "Source status (corpus metadata):" in prompt.user
    assert "- rbi_iracp_2025: withdrawn" in prompt.user


def test_no_status_block_without_a_map():
    prompt = build_prompt("Q", CHUNKS)
    assert "Source status" not in prompt.user
    assert "source_status=" not in prompt.user


def test_system_warns_that_withdrawn_is_not_current_law():
    prompt = build_prompt("Q", CHUNKS)
    assert "withdrawn" in prompt.system
    assert "not of current law" in prompt.system