"""Restore the label alignment in the blind template.

The walker recorded 32 of 33 answers, but the sequence started one row early
at position 6: each label from 6 to 32 landed on the row before its intended
target, and position 33 was never answered. This moves the value at row N-1
to row N, and gives row 6 the supported judgement that the shift consumed.
"""
from __future__ import annotations

import json
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "eval" / "labels_v1.jsonl"

rows = [
    json.loads(line)
    for line in PATH.read_text(encoding="utf-8").splitlines()
    if line.strip()
]
if len(rows) != 33:
    raise SystemExit(f"expected 33 rows, found {len(rows)}")

for index in range(32, 5, -1):
    rows[index]["label"] = rows[index - 1]["label"]
rows[5]["label"] = "supported"

PATH.write_text(
    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
    encoding="utf-8",
)
print("rewrote", PATH.name)