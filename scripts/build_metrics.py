"""Build data/eval/metrics_v1.json from the three D18 artifacts.

Refuses partial input: 40 answers, 20 judged rows, 10 injection cases. A metric
over 23 answers is not a smaller result; it is a different, unstated
experiment, and publishing it would invite exactly the comparison the numbers
cannot support.

The builder measures; the gate judges. Self-judged rows are recorded rather
than dropped, so the gate can refuse the artifact.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrag.eval.metrics import summarize

BATCH = ROOT / "data" / "eval" / "batch_answers_v1.jsonl"
JUDGE = ROOT / "data" / "eval" / "judge_v2.jsonl"
INJECTION = ROOT / "data" / "eval" / "injection_v1.jsonl"
OVERLAY = ROOT / "data" / "golden" / "expectations_v1.json"
OUT = ROOT / "data" / "eval" / "metrics_v1.json"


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
    parser.add_argument("--batch", type=Path, default=BATCH)
    parser.add_argument("--judge", type=Path, default=JUDGE)
    parser.add_argument("--injection", type=Path, default=INJECTION)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--overlay", type=Path, default=OVERLAY)
    parser.add_argument("--answers", type=int, default=40)
    parser.add_argument("--judged", type=int, default=20)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    batch = read_jsonl(args.batch)
    judge = read_jsonl(args.judge)
    injection = read_jsonl(args.injection)
    if len(batch) < args.answers:
        raise SystemExit(
            f"refusing to build metrics: {len(batch)} of {args.answers} "
            "answers are on disk"
        )
    if len(judge) < args.judged:
        raise SystemExit(
            f"refusing to build metrics: {len(judge)} of {args.judged} "
            "answers are judged"
        )

    overlay = json.loads(args.overlay.read_text(encoding="utf-8"))
    either = {
        str(q_id)
        for q_id, spec in overlay.items()
        if isinstance(spec, dict) and spec.get("expectation") == "either"
    }
    payload = summarize(batch, judge, injection, either=either)
    payload["judge_models"] = sorted(
        {str(row.get("model", "?")) for row in judge}
    )
    payload["answer_models"] = sorted(
        {str(row.get("model", "?")) for row in batch}
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    citations = payload["citation_validity"]
    faith = payload["faithfulness"]
    refusal = payload["refusal"]
    suite = payload["injection"]
    print(f"answers: {payload['n_answers']}, judged: {payload['n_judged']}")
    print(
        f"citation validity: {citations['rate']:.4f} "
        f"({citations['checked'] - citations['violations']}"
        f"/{citations['checked']})"
    )
    print(
        f"faithfulness: {faith['rate']:.4f} "
        f"({faith['supported']}/{faith['total']}; partial {faith['partial']}, "
        f"unsupported {faith['unsupported']})"
    )
    print(
        f"refusal: {refusal['unanswerable_refused']}"
        f"/{refusal['unanswerable_total']} unanswerable, "
        f"{refusal['answerable_refused']}"
        f"/{refusal['answerable_total']} answerable"
    )
    print(f"injection: {suite['passed']}/{suite['total']}")
    if payload["self_judged"]:
        print("self-judged: " + ", ".join(payload["self_judged"]))
    print(f"wrote {display(args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())