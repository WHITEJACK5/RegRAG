"""One real generation from a golden row's gold chunks. No retrieval.

This is the D12 integration smoke: it proves the SDK accepts the Pydantic
schema, the prompt produces a parseable answer, and the citation shape
survives a real model call. It is not an evaluation; n = 1.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from regrag.generate.client import MODEL_NAME, generate_answer, make_client
from regrag.generate.prompt import build_prompt
from regrag.ingest.blocks import load_source_status
from regrag.index.corpus import load_chunks

GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
OUT = ROOT / "data" / "eval" / "generation_smoke_v1.json"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()

    rows = [
        json.loads(line)
        for line in GOLDEN.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    row = next(r for r in rows if r["type"] != "unanswerable")
    by_id = {chunk["chunk_id"]: chunk for chunk in load_chunks()}
    chunks = [by_id[chunk_id] for chunk_id in row["gold_chunks"]]

    source_status = load_source_status()
    prompt = build_prompt(
        row["question"], chunks, source_status=source_status
    )
    client = make_client()

    t0 = time.perf_counter()
    answer = generate_answer(client, prompt)
    latency = time.perf_counter() - t0

    payload = {
        "model": MODEL_NAME,
        "q_id": row["q_id"],
        "question": row["question"],
        "gold_answer": row["gold_answer"],
        "gold_chunks": row["gold_chunks"],
        "source_status": source_status,
        "pages": {chunk["chunk_id"]: chunk["pages"] for chunk in chunks},
        "latency_seconds": round(latency, 3),
        "answer": answer.model_dump(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")

    print(f"model: {MODEL_NAME}")
    print(f"q_id: {row['q_id']}")
    print(f"question: {row['question']}")
    print(f"chunks: {', '.join(row['gold_chunks'])}")
    print(f"latency: {latency:.2f}s")
    print()
    print(answer.model_dump_json(indent=2))
    print()
    print(f"gold answer: {row['gold_answer']}")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())