"""Write the blind hand-label template for the D15 sample.

Reads the golden set and the batch answers, takes the first 20 answerable
rows in golden order, and writes one line per claim with an empty label.
It never reads judge output. Existing labels are not overwritten unless
--force is passed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrag.eval.labels import SAMPLE_SIZE, label_rows, select_sample

GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
BATCH = ROOT / "data" / "eval" / "batch_answers_v1.jsonl"
OUT = ROOT / "data" / "eval" / "labels_v1.jsonl"
SAMPLE = ROOT / "data" / "eval" / "label_sample_v1.json"


def display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"{display(path)} does not exist")
    rows: list[dict] = []
    for number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(
                f"{display(path)} line {number} is not valid JSON: {exc}"
            ) from exc
    return rows


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", type=Path, default=GOLDEN)
    parser.add_argument("--batch", type=Path, default=BATCH)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--sample", type=Path, default=SAMPLE)
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if args.sample_size < 1:
        parser.error("--sample-size must be at least 1")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for path in (args.out, args.sample):
        if path.exists() and not args.force:
            raise SystemExit(
                f"{display(path)} exists; refusing to overwrite hand labels "
                f"(use --force to replace)"
            )

    golden_rows = read_jsonl(args.golden)
    batch_rows = read_jsonl(args.batch)
    try:
        sample = select_sample(golden_rows, batch_rows, args.sample_size)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    rows = label_rows(sample)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.sample.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    meta = {
        "size": len(sample.answers),
        "q_ids": [row["q_id"] for row in sample.answers],
        "refused": list(sample.refused),
        "claims": len(rows),
    }
    args.sample.write_text(
        json.dumps(meta, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(
        f"sample: {len(sample.answers)} answers, {len(rows)} claims, "
        f"{len(sample.refused)} refusal(s)"
    )
    if sample.refused:
        print("refused (excluded): " + ", ".join(sample.refused))
    print(f"wrote {display(args.out)}")
    print(f"wrote {display(args.sample)}")
    print()
    print("fill label for every row: supported | partial | unsupported")
    print("supported   = every material element is entailed")
    print("partial     = core entailed, but a condition, scope, or number is missing or overstated")
    print("unsupported = quotes do not entail, contradict, or the claim adds a fact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
