"""Check that every citation points at supplied evidence and at its page.

Two independent checks per citation, both after whitespace normalisation and
both case-sensitive:

1. The quote appears in a supplied chunk for the cited document whose `pages`
   contains the cited page. This bounds the answer to evidence the model was
   actually shown.
2. The quote appears in the parsed text of that page. This catches a quote
   that really is in a two-page excerpt but sits on the other side of the
   page break.

Normalisation collapses runs of whitespace only. Case and punctuation stay
exact: a "verbatim quote" that changed its words or its capitalisation is not
verbatim.

The validator checks attribution, not entailment. A quote can be genuine and
still fail to support its claim; D15's judge measures that separate question.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence

from regrag.generate.schema import Answer, Citation

PAGE_MARKER = re.compile(r"\[\s*page\s+\d+\s*\]", re.IGNORECASE)


def normalise(text: str) -> str:
    """Collapse whitespace runs to one space; change nothing else."""
    return " ".join(text.split())


@dataclass(frozen=True)
class Violation:
    code: str
    claim_index: int  # 0-based internally; 1-based in describe() and to_dict()
    citation_index: int
    doc_id: str
    page: int
    quote: str
    message: str

    def describe(self) -> str:
        return (
            f"claim {self.claim_index + 1}, citation "
            f"{self.citation_index + 1}: {self.message} "
            f"(doc_id={self.doc_id!r}, page={self.page})"
        )

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "claim": self.claim_index + 1,
            "citation": self.citation_index + 1,
            "doc_id": self.doc_id,
            "page": self.page,
            "quote": self.quote,
            "message": self.message,
        }


@dataclass(frozen=True)
class ValidationReport:
    checked: int
    violations: tuple[Violation, ...]

    @property
    def ok(self) -> bool:
        return not self.violations

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "checked": self.checked,
            "violations": [violation.to_dict() for violation in self.violations],
        }


def _collect(
    chunks: Sequence[Mapping[str, object]],
) -> dict[str, list[Mapping[str, object]]]:
    """Group supplied chunks by doc_id, validating the fields we will read."""
    supplied: dict[str, list[Mapping[str, object]]] = {}
    for chunk in chunks:
        chunk_id = chunk.get("chunk_id", "<chunk>")
        doc_id = chunk.get("doc_id")
        if not isinstance(doc_id, str) or not doc_id.strip():
            raise ValueError(f"chunk {chunk_id!r} has no doc_id")

        pages = chunk.get("pages")
        if not isinstance(pages, (list, tuple)) or not pages:
            raise ValueError(f"chunk {chunk_id!r} has no pages")
        for page in pages:
            if isinstance(page, bool) or not isinstance(page, int) or page < 0:
                raise ValueError(f"chunk {chunk_id!r} has an invalid page")

        text = chunk.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"chunk {chunk_id!r} has empty text")

        supplied.setdefault(doc_id, []).append(chunk)
    return supplied


def _check(
    citation: Citation,
    claim_index: int,
    citation_index: int,
    supplied: Mapping[str, list[Mapping[str, object]]],
    page_index: Mapping[tuple[str, int], str],
) -> Violation | None:
    def fail(code: str, message: str) -> Violation:
        return Violation(
            code=code,
            claim_index=claim_index,
            citation_index=citation_index,
            doc_id=citation.doc_id,
            page=citation.page,
            quote=citation.quote,
            message=message,
        )

    if PAGE_MARKER.search(citation.quote):
        return fail(
            "page_marker_in_quote",
            "the quote contains a page marker; markers are prompt furniture, "
            "not page text",
        )

    doc_chunks = supplied.get(citation.doc_id)
    if not doc_chunks:
        return fail(
            "document_not_supplied",
            "the document was not among the supplied excerpts",
        )

    pages = sorted({page for chunk in doc_chunks for page in chunk["pages"]})
    if citation.page not in pages:
        return fail(
            "page_not_supplied",
            f"the page was not supplied for this document (supplied: {pages})",
        )

    quote = normalise(citation.quote)
    if not quote:
        return fail(
            "quote_not_in_excerpt",
            "the quote is empty after whitespace normalisation",
        )

    in_excerpt = any(
        citation.page in chunk["pages"]
        and quote in normalise(chunk["text"])
        for chunk in doc_chunks
    )
    if not in_excerpt:
        return fail(
            "quote_not_in_excerpt",
            "the quote does not appear in a supplied excerpt carrying that page",
        )

    page_text = page_index.get((citation.doc_id, citation.page))
    if page_text is None:
        return fail(
            "page_text_missing",
            "no parsed page text exists for this document and page",
        )
    if quote not in normalise(page_text):
        return fail(
            "quote_not_on_page",
            "the quote appears in the excerpt but not in the parsed text of "
            "the cited page",
        )
    return None


def validate_answer(
    answer: Answer,
    chunks: Sequence[Mapping[str, object]],
    page_index: Mapping[tuple[str, int], str],
) -> ValidationReport:
    """Check every citation; a refusal has no citations and passes vacuously."""
    if not isinstance(answer, Answer):
        raise TypeError("answer must be an Answer")

    supplied = _collect(chunks)
    checked = 0
    violations: list[Violation] = []

    for claim_index, claim in enumerate(answer.claims):
        for citation_index, citation in enumerate(claim.citations):
            checked += 1
            violation = _check(
                citation,
                claim_index,
                citation_index,
                supplied,
                page_index,
            )
            if violation is not None:
                violations.append(violation)

    return ValidationReport(checked=checked, violations=tuple(violations))