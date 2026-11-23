"""Locate page boundaries inside a chunk so the prompt can show them.

A chunk's `pages` attribute lists every page it touches, but the model must
choose ONE page for a quote. Without an in-text boundary the model has to
guess where page 9 ends and page 10 begins, and D14 would reject a correct
quote for citing the wrong side of an invisible line.

`data/chunks` stores block ids, not page offsets. Rebuilding offsets at prompt
time keeps the existing 236 embeddings valid: no chunk text changes, so no
re-embedding and no retrieval-score drift.

Two shapes occur in this corpus:
- most chunks are a plain join of whole blocks, so each block's text is found
  verbatim in chunk["text"];
- 18 KYC chunks contain a piece of an oversized block (the chunker split it
  with overlap), so that block's full text is NOT present. Those chunks are
  single-page except c0088, where a split block on page 85 is followed by a
  whole block on page 86. `page_segments` therefore assigns the text before
  the next locatable block to the pending page instead of guessing
  mid-sentence.

Both functions fail loudly if the derived page sequence disagrees with the
chunk metadata: a silent mismatch would put a marker on the wrong side of a
page break, which is exactly the error D14 exists to catch.
"""
from __future__ import annotations

from typing import Mapping


def _chunk_text(chunk: Mapping[str, object]) -> str:
    if "text" not in chunk:
        raise ValueError("chunk is missing required field 'text'")
    text = str(chunk["text"])
    if not text.strip():
        raise ValueError("chunk field 'text' is empty")
    return text


def _chunk_pages(chunk: Mapping[str, object]) -> list[int]:
    pages = chunk.get("pages")
    if not isinstance(pages, (list, tuple)) or not pages:
        raise ValueError("chunk field 'pages' must be a non-empty list")
    result: list[int] = []
    for page in pages:
        if isinstance(page, bool) or not isinstance(page, int):
            raise ValueError("chunk 'pages' entries must be integers")
        if page < 0:
            raise ValueError("chunk 'pages' entries must be non-negative")
        result.append(page)
    return result


def page_segments(
    chunk: Mapping[str, object],
    blocks: Mapping[str, Mapping[str, object]],
) -> list[tuple[int, int]]:
    """Return [(page, start_offset)] for each page transition in the chunk."""
    text = _chunk_text(chunk)
    expected = _chunk_pages(chunk)
    block_ids = chunk.get("block_ids")
    if not isinstance(block_ids, (list, tuple)) or not block_ids:
        raise ValueError("chunk field 'block_ids' must be a non-empty list")

    segments: list[tuple[int, int]] = []
    cursor = 0
    pending: int | None = None
    last_page: int | None = None

    for block_id in block_ids:
        if not isinstance(block_id, str) or not block_id:
            raise ValueError("chunk 'block_ids' entries must be non-empty strings")
        try:
            block = blocks[block_id]
        except KeyError:
            raise ValueError(f"unknown block_id {block_id!r}") from None
        page = block.get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 0:
            raise ValueError(f"block {block_id!r} has an invalid page")
        body = str(block.get("text", ""))
        if not body:
            raise ValueError(f"block {block_id!r} has empty text")

        start = text.find(body, cursor)
        if start == -1:
            # The chunker split this block with overlap, so its full text is
            # not in this chunk. Hold its page until the next block anchors.
            if pending is None:
                pending = page
            elif pending != page:
                raise ValueError(
                    f"{chunk.get('chunk_id', '<chunk>')}: consecutive split "
                    f"blocks disagree on page ({pending} vs {page})"
                )
            continue

        if pending is not None and start > cursor:
            segments.append((pending, cursor))
        segments.append((page, start))
        cursor = start + len(body)
        pending = None
        last_page = page

    if cursor < len(text):
        if pending is None and last_page is None:
            raise ValueError("chunk has no locatable block text")
        segments.append((pending if pending is not None else last_page, cursor))

    merged: list[tuple[int, int]] = []
    for page, start in segments:
        if merged and merged[-1][0] == page:
            continue
        merged.append((page, start))

    derived = [page for page, _ in merged]
    if derived != expected:
        raise ValueError(
            f"{chunk.get('chunk_id', '<chunk>')}: derived pages {derived} "
            f"do not match chunk pages {expected}"
        )
    return merged


def page_marked_text(
    chunk: Mapping[str, object],
    blocks: Mapping[str, Mapping[str, object]],
) -> str:
    """Insert a `[page N]` line before each page's text; never alter the text."""
    text = _chunk_text(chunk)
    segments = page_segments(chunk, blocks)
    parts: list[str] = []
    cursor = 0
    for page, start in segments:
        if start > cursor:
            parts.append(text[cursor:start])
        if parts and not parts[-1].endswith("\n"):
            parts.append("\n")
        parts.append(f"[page {page}]\n")
        cursor = start
    parts.append(text[cursor:])
    return "".join(parts)