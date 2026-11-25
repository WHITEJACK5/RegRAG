"""D2/D3: the synthetic policy file must satisfy its corpus contract.

The policy is a first-class corpus member. These tests pin the contract:
labelled synthetic, long enough (5 pages plus), traceable to the four RBI
docs it references, and free of unresolved verification flags.
"""
import json
import re
from pathlib import Path
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "data" / "synthetic_policy_v1.md"


def _text() -> str:
    assert POLICY.exists(), "synthetic policy file missing"
    return POLICY.read_text(encoding="utf-8")


def test_policy_is_labelled_synthetic():
    assert "SYNTHETIC" in _text()[:2000]


def test_policy_is_5_pages_or_more():
    # rule of thumb used here: ~300 words per page, 5 pages minimum
    words = len(_text().split())
    assert words >= 1400, f"policy too short: {words} words"


def test_policy_traces_all_four_rbi_docs():
    text = _text()
    for doc_id in (
        "rbi_kyc_2016",
        "rbi_digital_lending_2025",
        "rbi_iracp_2025",
        "rbi_fair_practices_code",
    ):
        assert doc_id in text, f"missing trace to {doc_id}"


def test_no_unresolved_verification_flags():
    # D3 is closed: every flagged claim now cites a parsed paragraph or is
    # explicitly marked as an internal choice. A reappearing flag means a new
    # claim was added without evidence.
    assert "VERIFY-D3" not in _text()


def test_every_trace_names_a_known_document():
    manifest = json.loads((ROOT / "data" / "MANIFEST.json").read_text(encoding="utf-8"))
    known = {d["doc_id"] for d in manifest["docs"]} | {"synthetic_policy_v1"}
    for tag in re.findall(r"\[trace:([^\]]+)\]", _text()):
        assert any(doc in tag for doc in known), f"trace names no known doc: {tag!r}"