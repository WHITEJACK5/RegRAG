"""One end-to-end live answer using real hybrid retrieval.

This is the D14 integration smoke, not an evaluation: n = 1. The trace keeps
retrieved ids, page sets, every validation report, the attempt count, the
fallback flag, per-stage timings, and the SDK's token usage so D18 can compare
a real retrieval-and-generation sample against D12's gold-chunk smoke.

A passing validator means the quotes were attributed correctly. It does not
mean the quotes support the claims; that is D15's judge.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from regrag.generate.client import make_client
from regrag.ingest.blocks import load_blocks, load_source_status
from regrag.pipeline import answer_question
from regrag.retrieve.retriever import HybridRetriever

GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
OUT = ROOT / "data" / "eval" / "rag_smoke_v1.json"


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
    question = " ".join(sys.argv[1:]).strip() or row["question"]
    is_golden = question == row["question"]

    retriever = HybridRetriever.load()
    blocks = load_blocks()
    source_status = load_source_status()
    client = make_client()

    result = answer_question(
        question,
        retriever=retriever,
        client=client,
        block_map=blocks,
        source_status=source_status,
    )

    payload = {
        "model": result.model,
        "q_id": row["q_id"] if is_golden else None,
        "question": result.question,
        "load_seconds": round(retriever.load_seconds, 3),
        "gold_chunks": row["gold_chunks"] if is_golden else [],
        "source_status": source_status,
        "gold_retrieved": (
            any(
                chunk["chunk_id"] in row["gold_chunks"]
                for chunk in result.retrieval.chunks
            )
            if is_golden
            else None
        ),
        "retrieval": {
            "chunks": [
                {
                    "chunk_id": chunk["chunk_id"],
                    "doc_id": chunk["doc_id"],
                    "pages": chunk["pages"],
                    "section": chunk["section"],
                }
                for chunk in result.retrieval.chunks
            ],
            "fused": result.retrieval.fused,
            "dense_top": result.retrieval.dense_hits[:6],
            "bm25_top": result.retrieval.bm25_hits[:6],
            "timings": result.retrieval.timings,
        },
        "prompt_chars": {
            "system": len(result.prompt.system),
            "user": len(result.prompt.user),
        },
        "repair_prompt_chars": (
            {
                "system": len(result.repair_prompt.system),
                "user": len(result.repair_prompt.user),
            }
            if result.repair_prompt is not None
            else None
        ),
        "validation": [
            report.to_dict() for report in result.validations
        ],
        "attempts": result.attempts,
        "repaired": result.repaired,
        "fallback": result.fallback,
        "answer": result.answer.model_dump(),
        "rendered": result.rendered,
        "usage": result.usage,
        "timings": result.timings,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"question: {result.question}")
    print("retrieved:")
    for chunk in result.retrieval.chunks:
        print(f"  {chunk['chunk_id']}  pages={chunk['pages']}")
    print(f"timings: {result.timings}")
    print(f"usage: {result.usage}")
    print(
        f"attempts: {result.attempts}  repaired={result.repaired}  "
        f"fallback={result.fallback}"
    )
    for number, report in enumerate(result.validations, start=1):
        verdict = "pass" if report.ok else "FAIL"
        print(
            f"validation {number}: {verdict} "
            f"({report.checked} citation(s), "
            f"{len(report.violations)} violation(s))"
        )
        for violation in report.violations:
            print(f"  {violation.describe()}")
    print()
    print(result.rendered)
    print()
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())