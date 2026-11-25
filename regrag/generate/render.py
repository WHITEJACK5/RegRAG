"""Render an Answer for humans without weakening the machine contract.

The JSON is the contract; this is presentation. Citation labels are stable
(`[doc_id p.N]`) so a reader can jump to the page, and the verbatim quote is
shown so the reader can judge the evidence. Refusals show why the corpus did
not support an answer.

Display-only whitespace normalisation is deliberate: a quote that spans lines
in the PDF is still the same quote, but a multi-line quote would break the
one-citation-per-line layout. The validator, not the renderer, decides whether
the quote is verbatim.
"""
from __future__ import annotations

from typing import Mapping

from regrag.generate.schema import Answer, Citation


def _one_line(text: str) -> str:
    return " ".join(text.split())


def citation_label(
    citation: Citation,
    source_status: Mapping[str, str] | None = None,
) -> str:
    page = "unpaginated" if citation.page == 0 else f"p.{citation.page}"
    label = f"[{citation.doc_id} {page}]"
    status = (source_status or {}).get(citation.doc_id)
    if status == "withdrawn":
        label += " (source withdrawn)"
    elif status == "partial_withdrawal_stamp":
        label += " (source partially withdrawn)"
    return label


def render_answer(
    answer: Answer,
    source_status: Mapping[str, str] | None = None,
) -> str:
    if answer.refuse:
        return f"Refused: {_one_line(answer.reason)}"
    lines: list[str] = []
    for index, claim in enumerate(answer.claims, start=1):
        lines.append(f"{index}. {_one_line(claim.text)}")
        for citation in claim.citations:
            lines.append(
                f'   - {citation_label(citation, source_status)} '
                f'"{_one_line(citation.quote)}"'
            )
    return "\n".join(lines)