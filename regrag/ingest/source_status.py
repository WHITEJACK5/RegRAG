"""Detect RBI's red "Withdrawn" stamp on a source PDF.

Three of the four corpus PDFs carry a red, oversized stamp laid diagonally
across every page. pdfplumber exposes the stamp as individual glyphs, so the
word is reconstructed from the red characters alone. The stamp is evidence:
it is recorded in MANIFEST.json and then removed from the evidence text.
"""
from __future__ import annotations

from pathlib import Path

STAMP_RGB = (1.0, 0.0, 0.0)
STAMP_MIN_SIZE = 20.0


def is_stamp_char(char: dict) -> bool:
    colour = char.get("non_stroking_color")
    if colour is None:
        return False
    try:
        rgb = tuple(round(float(v), 2) for v in colour)
    except (TypeError, ValueError):
        return False
    return rgb == STAMP_RGB and float(char.get("size") or 0) >= STAMP_MIN_SIZE


def detect_stamp(pdf_path: Path) -> dict:
    """Return page counts, the stamp word(s), and the PDF ModDate."""
    import pdfplumber

    pdf_path = Path(pdf_path)
    words: set[str] = set()
    stamped = 0
    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)
        for page in pdf.pages:
            chars = [c for c in page.chars if is_stamp_char(c)]
            if not chars:
                continue
            stamped += 1
            words.add("".join(c["text"] for c in chars).strip())
        mod_date = (pdf.metadata or {}).get("ModDate")
    if stamped == 0:
        status = "no_withdrawal_stamp"
    elif stamped == total and words == {"Withdrawn"}:
        status = "withdrawn"
    else:
        status = "partial_withdrawal_stamp"
    return {
        "status": status,
        "pages_total": total,
        "pages_stamped": stamped,
        "stamp_words": sorted(words),
        "pdf_mod_date": mod_date,
    }


def without_stamp(page):
    """Return the page with the red stamp glyphs removed.

    The stamp is evidence, not content: it is recorded in MANIFEST.json and
    must not appear in the text that gets chunked, embedded, or prompted.
    """
    return page.filter(
        lambda obj: not (obj.get("object_type") == "char" and is_stamp_char(obj))
    )