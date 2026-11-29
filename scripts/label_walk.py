"""Walk the blind label template one claim at a time.

Reads data/eval/labels_v1.jsonl, skips rows that already carry a label, and
asks for supported / partial / unsupported on each remaining row. The file is
rewritten after every answer, so stopping midway loses nothing.

This script records a human judgement. It shows only the claim and its own
quotes, which is exactly the evidence the judge will see.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABELS = ROOT / "data" / "eval" / "labels_v1.jsonl"
CHOICES = {"s": "supported", "p": "partial", "u": "unsupported"}
PROMPT = "label [s]upported / [p]artial / [u]nsupported, q to stop: "


def load(path: Path) -> list[dict]:
    rows = []
    for number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path.name} line {number} is not JSON: {exc}")
    return rows


def save(path: Path, rows: list[dict]) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = load(LABELS)
    pending = [row for row in rows if not str(row.get("label", "")).strip()]
    if not pending:
        print(f"nothing to label: {len(rows)} of {len(rows)} complete")
        return 0
    print(f"{len(pending)} of {len(rows)} rows still blank\n")
    for position, row in enumerate(pending, start=1):
        print(f"--- {position}/{len(pending)} {row['q_id']} claim {row['claim_index']}")
        print(f"CLAIM: {row['claim']}")
        for quote in row["quotes"]:
            print(f"QUOTE {quote['doc_id']} p{quote['page']}: {quote['quote']}")
        while True:
            raw = input(PROMPT).strip().lower()
            if raw in {"q", "quit"}:
                save(LABELS, rows)
                print(f"saved; {len(pending) - position + 1} still blank")
                return 0
            if raw in CHOICES:
                row["label"] = CHOICES[raw]
                break
            print("  enter s, p, u, or q")
        note = input("note (optional, Enter to skip): ").strip()
        if note:
            row["note"] = note
        save(LABELS, rows)
        print()
    print(f"all {len(rows)} rows labelled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())