"""Redact identifier-shaped substrings from a user question.

The spec places PII redaction on the input path (question -> redaction ->
retrieval). It never runs on retrieved text: citations quote the corpus, and
rewriting a quote would make every citation fail validation.

Precision is the design constraint. A bare number in this corpus is usually a
regulatory threshold (a score of 700, an LTV of 75%, a cap of 40%), not an
identifier, so:
- Aadhaar needs 4-4-4 grouping;
- a card number must pass Luhn;
- an account number needs a label (A/C, account, acct);
- a phone number must be ten digits starting 6-9.

Tokens are stable and readable, so a reviewer can see what was removed
without recovering it. Redaction is idempotent: a token matches no pattern.
"""
from __future__ import annotations

import re

TOKENS = {
    "account": "<ACCOUNT>",
    "aadhaar": "<AADHAAR>",
    "card": "<CARD>",
    "email": "<EMAIL>",
    "ifsc": "<IFSC>",
    "pan": "<PAN>",
    "phone": "<PHONE>",
    "upi": "<UPI>",
}

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_AADHAAR = re.compile(
    r"(?<![\d-])(?<!\d[ -])\d{4}[ -]\d{4}[ -]\d{4}(?!\d)(?![ -]\d)"
)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_ACCOUNT = re.compile(
    r"(?i)\b(?:a/c|account(?:\s*(?:no\.?|number))?|acct)"
    r"\s*[:#-]?\s*(\d{9,18})\b"
)
_PHONE = re.compile(r"(?<!\d)(?:\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)")
_UPI = re.compile(r"\b[\w.-]{2,}@[A-Za-z][A-Za-z0-9.-]{1,}\b")


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _card(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    if 13 <= len(digits) <= 19 and _luhn(digits):
        return TOKENS["card"]
    return match.group(0)


def _account(match: re.Match[str]) -> str:
    return match.group(0).replace(match.group(1), TOKENS["account"], 1)


def redact(text: str) -> str:
    """Replace identifier-shaped substrings with stable tokens."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    result = _EMAIL.sub(TOKENS["email"], text)
    result = _IFSC.sub(TOKENS["ifsc"], result)
    result = _PAN.sub(TOKENS["pan"], result)
    result = _CARD.sub(_card, result)
    result = _AADHAAR.sub(TOKENS["aadhaar"], result)
    result = _ACCOUNT.sub(_account, result)
    result = _PHONE.sub(TOKENS["phone"], result)
    result = _UPI.sub(TOKENS["upi"], result)
    return result