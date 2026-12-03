"""Write data/eval/silence_v1.json from the recorded silence terms."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrag.eval.silence import audit
from regrag.index.corpus import load_chunks

QUERIES = ROOT / "data" / "golden" / "silence_queries_v1.json"
OUT = ROOT / "data" / "eval" / "silence_v1.json"


def display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=QUERIES)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    queries = json.loads(args.queries.read_text(encoding="utf-8"))
    chunks = load_chunks()
    payload = audit(chunks, queries["questions"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(f"chunks: {payload['n_chunks']}")
    for row in payload["questions"]:
        counts = ", ".join(
            f"{term['term']}={term['hits']}" for term in row["terms"]
        )
        print(f"{row['q_id']} [{row['kind']}] {counts}")
    print(f"wrote {display(args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())