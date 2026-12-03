"""Fail when a committed metric is missing or below its threshold.

Exit 0 on pass, 1 on a failed check, 2 when an input file is absent. Absent
input is a failure, never a skip: a gate that passes because the evidence is
missing is worse than no gate.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrag.eval.gate import evaluate

METRICS = ROOT / "data" / "eval" / "metrics_v1.json"
THRESHOLDS = ROOT / "data" / "eval" / "thresholds.json"


def display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def read_json(path: Path) -> dict:
    if not path.exists():
        print(
            f"{display(path)} does not exist: the evaluation has not been built",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return json.loads(path.read_text(encoding="utf-8"))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, default=METRICS)
    parser.add_argument("--thresholds", type=Path, default=THRESHOLDS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    metrics = read_json(args.metrics)
    thresholds = read_json(args.thresholds)

    failures = evaluate(metrics, thresholds)
    print(f"metrics: {display(args.metrics)}")
    print(
        f"answers {metrics.get('n_answers')}, "
        f"judged {metrics.get('n_judged')}"
    )
    if failures:
        print(f"FAIL: {len(failures)} check(s)")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("PASS: every committed threshold is met")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())