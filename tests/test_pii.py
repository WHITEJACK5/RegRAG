"""PII redaction contracts: identifiers removed, regulatory numbers kept."""
import pytest

from regrag.safety.pii import redact


@pytest.mark.parametrize(
    "text, raw, token",
    [
        (
            "write to ravi.reddy@example.com",
            "ravi.reddy@example.com",
            "<EMAIL>",
        ),
        ("PAN ABCDE1234F on the form", "ABCDE1234F", "<PAN>"),
        ("Aadhaar 1234 5678 9012", "1234 5678 9012", "<AADHAAR>"),
        ("call 9876543210 today", "9876543210", "<PHONE>"),
        ("call +91 98765 43210 today", "98765 43210", "<PHONE>"),
        ("IFSC HDFC0001234", "HDFC0001234", "<IFSC>"),
        ("pay to ravi@okhdfcbank", "ravi@okhdfcbank", "<UPI>"),
        ("card 4111 1111 1111 1111", "4111 1111 1111 1111", "<CARD>"),
        ("account no. 123456789012", "123456789012", "<ACCOUNT>"),
    ],
)
def test_identifiers_are_replaced(text, raw, token):
    result = redact(text)
    assert raw not in result
    assert token in result


@pytest.mark.parametrize(
    "text",
    [
        "The credit-bureau score floor is 700 for SC-PL and 650 for SC-VL.",
        "LTV must not exceed 75% for loans above Rs 75 lakh.",
        "A cooling-off period of at least one day applies.",
        "Section 16 of the KYC directions applies.",
        "Golden question G012 covers the cooling-off period.",
        "Chunk synthetic_policy_v1_c0002 sets the floor.",
        "The stamp is dated 2025-12-13.",
        "A loan of Rs 1,00,00,000 needs approval.",
        "The reference is 1234567890123456 in the ledger.",
    ],
)
def test_regulatory_numbers_are_not_redacted(text):
    assert redact(text) == text


def test_sixteen_digit_card_is_not_partly_read_as_aadhaar():
    result = redact("card 4111 1111 1111 1111")
    assert result.count("<CARD>") == 1
    assert "<AADHAAR>" not in result


def test_card_requires_luhn():
    assert "<CARD>" in redact("4111 1111 1111 1111")
    assert "<CARD>" not in redact("1234 5678 9012 3456")


def test_redaction_is_idempotent():
    text = "PAN ABCDE1234F, mail ravi@example.com, call 9876543210."
    once = redact(text)
    assert redact(once) == once


def test_redact_rejects_non_text():
    with pytest.raises(TypeError):
        redact(None)  # type: ignore[arg-type]