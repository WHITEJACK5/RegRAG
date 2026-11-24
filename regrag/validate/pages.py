"""The parsed page index: what text is on page N of document D?

A citation commits to one page, but the excerpt the model saw may span two.
The validator therefore needs the page itself, not the chunk. This module
regroups the same source blocks the chunker used, by (doc_id, page), and joins
them in block order.

It deliberately does not rebuild pages from chunk text: 18 KYC chunks hold only
part of an oversized block, so a chunk-based page would either miss the
split-away text or duplicate the overlap.

Ordering: block ids end in `_b<number>`. The number is compared as an integer,
so `_b10` follows `_b9`; lexical order would put it first. Ids without the
suffix sort before numbered ones and then by full id, which is deterministic
if not meaningful.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping

_SUFFIX = re.compile(r"_b(\d+)$")


class PageIndexError(ValueError):
    """Raised when blocks cannot form an unambiguous page index."""


def _order(block_id: str) -> tuple[int, str]:
    match = _SUFFIX.search(block_id)
    if match is None:
        return (-1, block_id)
    return (int(match.group(1)), block_id)


def build_page_index(
    blocks: Iterable[Mapping[str, object]],
) -> dict[tuple[str, int], str]:
    """Group blocks by (doc_id, page) and join each page in block order."""
    grouped: dict[tuple[str, int], list[tuple[str, str]]] = {}
    seen: set[str] = set()

    for block in blocks:
        block_id = block.get("block_id")
        if not isinstance(block_id, str) or not block_id.strip():
            raise PageIndexError("block is missing a non-empty 'block_id'")
        if block_id in seen:
            raise PageIndexError(f"duplicate block_id {block_id!r}")
        seen.add(block_id)

        doc_id = block.get("doc_id")
        if not isinstance(doc_id, str) or not doc_id.strip():
            raise PageIndexError(
                f"block {block_id!r} is missing a non-empty 'doc_id'"
            )

        page = block.get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 0:
            raise PageIndexError(f"block {block_id!r} has an invalid page")

        text = block.get("text")
        if not isinstance(text, str) or not text.strip():
            raise PageIndexError(f"block {block_id!r} has empty text")

        grouped.setdefault((doc_id, page), []).append((block_id, text))

    index: dict[tuple[str, int], str] = {}
    for key in sorted(grouped):
        entries = sorted(grouped[key], key=lambda entry: _order(entry[0]))
        index[key] = "\n\n".join(text for _, text in entries)
    return index