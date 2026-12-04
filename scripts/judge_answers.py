"""Judge the hand-labelled D15 sample, resumably.

Refuses to call the model until every claim in the sample has a hand label,
so the blind ordering is enforced by the tool, and refuses to let a model
judge an answer it generated. One judge call per answer; one JSON line per
judged answer, into judge_v2.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from regrag.eval.judge import judge_answer, self_judged
from regrag.eval.labels import Sample, check_labels
from regrag.generate.client import MODEL_NAME, make_client
from regrag.generate.schema import Claim

BATCH = ROOT / "data" / "eval" / "batch_answers_v1.jsonl"
LABELS = ROOT / "data" / "eval" / "labels_v1.jsonl"
SAMPLE = ROOT / "data" / "eval" / "label_sample_v1.json"
OUT = ROOT / "data" / "eval" / "judge_v2.jsonl"


def display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def read_json(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"{display(path)} does not exist")
    return json.loads(path.read_text(encoding="utf-8"))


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


def completed(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {str(row["q_id"]) for row in read_jsonl(path)}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, default=BATCH)
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--sample", type=Path, default=SAMPLE)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--model", default=MODEL_NAME)
    parser.add_argument(
        "--transport", choices=("schema", "text"), default="schema"
    )
    parser.add_argument(
        "--q-id",
        action="append",
        default=None,
        help="judge only these q_ids (repeatable)",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sleep", type=float, default=0.0)
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.sleep < 0:
        parser.error("--sleep must be non-negative")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()

    meta = read_json(args.sample)
    batch_rows = read_jsonl(args.batch)
    label_rows = read_jsonl(args.labels)
    by_qid = {str(row["q_id"]): row for row in batch_rows}
    missing = [q_id for q_id in meta["q_ids"] if q_id not in by_qid]
    if missing:
        raise SystemExit(
            "batch is missing sample answers: " + ", ".join(missing)
        )
    sample = Sample(
        answers=tuple(by_qid[q_id] for q_id in meta["q_ids"]),
        refused=tuple(meta.get("refused") or ()),
    )
    try:
        check_labels(sample, label_rows)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    done = completed(args.out)
    pending = [
        row
        for row in sample.answers
        if str(row["q_id"]) not in done
        and str(row["q_id"]) not in sample.refused
    ]
    if args.q_id:
        wanted = {str(q_id) for q_id in args.q_id}
        unknown = wanted - {str(row["q_id"]) for row in sample.answers}
        if unknown:
            raise SystemExit(
                "unknown q_id(s): " + ", ".join(sorted(unknown))
            )
        pending = [row for row in pending if str(row["q_id"]) in wanted]
    if args.limit is not None:
        pending = pending[: args.limit]
    clashes = self_judged(pending, args.model)
    if clashes:
        raise SystemExit(
            f"refusing to self-judge {len(clashes)} row(s) with "
            f"{args.model}: " + ", ".join(clashes)
        )
    answerable = len(sample.answers) - len(sample.refused)
    judged_before = sum(
        1
        for row in sample.answers
        if str(row["q_id"]) in done
        and str(row["q_id"]) not in sample.refused
    )
    if not pending:
        print(
            f"nothing to do: {judged_before} of {answerable} "
            f"answerable answers judged"
        )
        return 0

    # One HTTP attempt per row. This script is resumable, so a 503 should be
    # retried by rerunning the command, not by tenacity holding the terminal
    # for ten minutes. 300 s covers a slow judge call without hanging forever.
    client = make_client(timeout_ms=300_000, attempts=1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    total = len(pending)
    for position, row in enumerate(pending, start=1):
        q_id = str(row["q_id"])
        claims = [
            Claim.model_validate(claim)
            for claim in row["answer"]["claims"]
        ]
        print(
            f"[{position}/{total}] {q_id} ({len(claims)} claim(s))",
            flush=True,
        )
        started = time.perf_counter()
        try:
            report = judge_answer(
                client, row["question"], claims, model=args.model,
                transport=args.transport,
            )
        except Exception as exc:
            print(
                f"stopped at {q_id}: {type(exc).__name__}: {exc}",
                flush=True,
            )
            raise
        seconds = time.perf_counter() - started
        payload = {
            "q_id": q_id,
            "question": row["question"],
            "model": report.model,
            "transport": args.transport,
            "verdicts": [
                verdict.model_dump() for verdict in report.verdicts
            ],
            "usage": report.usage,
            "prompt_chars": {
                "system": len(report.prompt.system),
                "user": len(report.prompt.user),
            },
            "seconds": round(seconds, 4),
        }
        with args.out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        labels = [verdict.label for verdict in report.verdicts]
        print(
            f"  {len(report.verdicts)} verdict(s), "
            f"{labels.count('supported')} supported, "
            f"{labels.count('partial')} partial, "
            f"{labels.count('unsupported')} unsupported, "
            f"{seconds:.1f} s, "
            f"{report.usage.get('total_token_count', '?')} tokens",
            flush=True,
        )
        if args.sleep and position < total:
            time.sleep(args.sleep)

    print(
        f"wrote {total} row(s) to {display(args.out)}; "
        f"{judged_before + total} of {answerable} answerable answers judged"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())