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

from regrag.eval.metrics import canonical_model, summarize

BATCH = ROOT / "data" / "eval" / "batch_answers_v1.jsonl"
JUDGE = ROOT / "data" / "eval" / "judge_v2.jsonl"
INJECTION = ROOT / "data" / "eval" / "injection_v1.jsonl"
OVERLAY = ROOT / "data" / "golden" / "expectations_v1.json"
GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
SAMPLE = ROOT / "data" / "eval" / "label_sample_v1.json"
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
    parser.add_argument("--golden", type=Path, default=GOLDEN)
    parser.add_argument("--sample", type=Path, default=SAMPLE)
    parser.add_argument("--answers", type=int, default=40)
    parser.add_argument("--judged", type=int, default=20)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the committed metrics with a fresh build; write nothing",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    batch = read_jsonl(args.batch)
    judge = read_jsonl(args.judge)
    injection = read_jsonl(args.injection)
    if len(batch) != args.answers:
        raise SystemExit(
            f"refusing to build metrics: {len(batch)} answers, "
            f"expected exactly {args.answers}"
        )
    if len(judge) != args.judged:
        raise SystemExit(
            f"refusing to build metrics: {len(judge)} judged answers, "
            f"expected exactly {args.judged}"
        )

    golden_ids = {
        str(row.get("q_id") or "") for row in read_jsonl(args.golden)
    }
    batch_ids = {str(row.get("q_id") or "") for row in batch}
    if len(golden_ids) != args.answers or batch_ids != golden_ids:
        missing = sorted(golden_ids - batch_ids)
        extra = sorted(batch_ids - golden_ids)
        raise SystemExit(
            "refusing to build metrics: batch ids do not match the golden "
            f"set (missing {missing}, extra {extra})"
        )

    sample = json.loads(args.sample.read_text(encoding="utf-8"))
    sample_ids = {str(q_id) for q_id in sample.get("q_ids", [])}
    judge_ids = {str(row.get("q_id") or "") for row in judge}
    if len(sample_ids) != args.judged or judge_ids != sample_ids:
        missing = sorted(sample_ids - judge_ids)
        extra = sorted(judge_ids - sample_ids)
        raise SystemExit(
            "refusing to build metrics: judge ids do not match the label "
            f"sample (missing {missing}, extra {extra})"
        )

    overlay = json.loads(args.overlay.read_text(encoding="utf-8"))
    either = {
        str(q_id)
        for q_id, spec in overlay.items()
        if isinstance(spec, dict) and spec.get("expectation") == "either"
    }
    payload = summarize(batch, judge, injection, either=either)
    expected_claims = sample.get("claims")
    if (
        expected_claims is not None
        and payload["protocol"]["claims"] != expected_claims
    ):
        raise SystemExit(
            "refusing to build metrics: "
            f"{payload['protocol']['claims']} judged claims, "
            f"sample metadata says {expected_claims}"
        )
    payload["judge_models"] = sorted(
        {canonical_model(row.get("model")) or "?" for row in judge}
    )
    payload["answer_models"] = sorted(
        {canonical_model(row.get("model")) or "?" for row in batch}
    )

    rendered = json.dumps(payload, indent=1, ensure_ascii=False) + "\n"
    if args.check:
        if not args.out.exists():
            raise SystemExit(
                f"refusing to check metrics: {display(args.out)} is missing"
            )
        if args.out.read_text(encoding="utf-8") != rendered:
            raise SystemExit(
                "metrics drift: "
                f"{display(args.out)} does not match a fresh build"
            )
        print(f"metrics match artifacts: {display(args.out)}")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8")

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