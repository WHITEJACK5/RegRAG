"""Answer every golden question through the real pipeline, resumably.

The file is JSONL: one object per answered question, appended after the
pipeline returns. A provider error stops the run with completed rows intact;
rerunning skips q_ids already on disk. `--limit` bounds one invocation and
`--sleep` spaces calls out. `--answerable-only` skips the unanswerable set,
which D15 does not need. `--model` overrides the generation model; each row
records which model answered.

This is the D15 input (the first 20 answerable rows are the judge sample) and
the D18 raw material (usage, timings, attempts, validation, retrieval).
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

from regrag.generate.client import MODEL_NAME, make_client
from regrag.ingest.blocks import load_blocks, load_source_status
from regrag.pipeline import RagResult, answer_question
from regrag.retrieve.retriever import HybridRetriever

GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
OUT = ROOT / "data" / "eval" / "batch_answers_v1.jsonl"


def load_rows() -> list[dict]:
    rows = [
        json.loads(line)
        for line in GOLDEN.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [row["q_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("golden set has duplicate q_ids")
    return rows


def completed(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done: set[str] = set()
    for number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(
                f"{path.name} line {number} is not valid JSON: {exc}"
            ) from exc
        done.add(row["q_id"])
    return done


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="answer at most N new rows in this invocation",
    )
    parser.add_argument(
        "--answerable-only",
        action="store_true",
        help="skip rows whose type is unanswerable",
    )
    parser.add_argument(
        "--model",
        default=MODEL_NAME,
        help=f"generation model (default {MODEL_NAME})",
    )
    parser.add_argument(
        "--transport",
        choices=("schema", "text"),
        default="schema",
        help="provider path: schema-constrained or plain text (default schema)",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.0,
        help="seconds to sleep between rows (default 0)",
    )
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.sleep < 0:
        parser.error("--sleep must be non-negative")
    if not args.model.strip():
        parser.error("--model must not be empty")
    return args


def row_payload(
    row: dict, result: RagResult, transport: str = "schema"
) -> dict:
    gold_chunks = row.get("gold_chunks") or []
    return {
        "q_id": row["q_id"],
        "type": row["type"],
        "question": row["question"],
        "gold_chunks": gold_chunks,
        "gold_retrieved": (
            any(
                chunk["chunk_id"] in gold_chunks
                for chunk in result.retrieval.chunks
            )
            if gold_chunks
            else None
        ),
        "answer": result.answer.model_dump(),
        "rendered": result.rendered,
        "model": result.model,
        "transport": transport,
        "usage": result.usage,
        "timings": result.timings,
        "attempts": result.attempts,
        "repaired": result.repaired,
        "fallback": result.fallback,
        "validation": [report.to_dict() for report in result.validations],
        "retrieved": [
            {
                "chunk_id": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "pages": chunk["pages"],
                "section": chunk["section"],
            }
            for chunk in result.retrieval.chunks
        ],
        "source_status": result.source_status,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()

    rows = load_rows()
    done = completed(OUT)
    pending = [row for row in rows if row["q_id"] not in done]
    if args.answerable_only:
        pending = [
            row for row in pending if row["type"] != "unanswerable"
        ]
    if args.limit is not None:
        pending = pending[: args.limit]
    if not pending:
        print(f"nothing to do: {len(done)} of {len(rows)} rows answered")
        return 0

    client = make_client()
    retriever = HybridRetriever.load()
    blocks = load_blocks()
    source_status = load_source_status()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    total = len(pending)
    for position, row in enumerate(pending, start=1):
        print(
            f"[{position}/{total}] {row['q_id']} ({row['type']})",
            flush=True,
        )
        try:
            result = answer_question(
                row["question"],
                retriever=retriever,
                client=client,
                block_map=blocks,
                source_status=source_status,
                model=args.model,
                transport=args.transport,
            )
        except Exception as exc:
            print(
                f"stopped at {row['q_id']}: "
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
            raise
        payload = row_payload(row, result, args.transport)
        with OUT.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        claims = len(payload["answer"]["claims"])
        print(
            f"  {payload['attempts']} attempt(s), {claims} claim(s), "
            f"{payload['timings']['total_seconds']} s, "
            f"{payload['usage'].get('total_token_count', '?')} tokens",
            flush=True,
        )
        if args.sleep and position < total:
            time.sleep(args.sleep)

    print(
        f"wrote {total} row(s) to {OUT.relative_to(ROOT)}; "
        f"{len(done) + total} of {len(rows)} complete"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())