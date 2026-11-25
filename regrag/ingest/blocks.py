"""One block map for PDF and synthetic sources.

Page markers (D13) and the citation validator (D14) both need to answer
"what text is on page N of document D?". PDF blocks already live in
data/parsed/*_blocks.jsonl. The synthetic policy does not: it is regenerated
from markdown by the same function the chunker used, so its block ids remain
the ids stored in data/chunks/synthetic_policy_v1_chunks.jsonl.

Loading is cached because the map is read-only and every question would
otherwise re-read 400+ JSON lines.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from regrag.ingest.chunk import blocks_from_markdown

ROOT = Path(__file__).resolve().parents[2]
PARSED_DIR = ROOT / "data" / "parsed"
MANIFEST_PATH = ROOT / "data" / "MANIFEST.json"
SYNTHETIC_PATH = ROOT / "data" / "synthetic_policy_v1.md"
SYNTHETIC_DOC_ID = "synthetic_policy_v1"


def _read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@lru_cache(maxsize=1)
def load_blocks() -> dict[str, dict]:
    """block_id -> block for all five documents."""
    blocks: dict[str, dict] = {}
    for path in sorted(PARSED_DIR.glob("*_blocks.jsonl")):
        for block in _read_jsonl(path):
            if block["block_id"] in blocks:
                raise ValueError(f"duplicate block_id {block['block_id']!r}")
            blocks[block["block_id"]] = block
    for block in blocks_from_markdown(SYNTHETIC_PATH, SYNTHETIC_DOC_ID):
        if block["block_id"] in blocks:
            raise ValueError(f"duplicate block_id {block['block_id']!r}")
        blocks[block["block_id"]] = block
    return blocks
@lru_cache(maxsize=1)
def load_source_status() -> dict[str, str]:
    """doc_id -> source_status, plus the synthetic policy's own label."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    status = {doc["doc_id"]: doc["source_status"] for doc in manifest["docs"]}
    status[SYNTHETIC_DOC_ID] = "internal_synthetic"
    return status