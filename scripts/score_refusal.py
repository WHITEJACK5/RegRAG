"""Measure retrieval confidence on the audited unanswerable set (D16).

Reads the golden set and the expectation overlay, measures four candidate
signals for every question, and writes the AUC and Pareto frontier for each
to data/eval/refusal_v1.json.

G002 is measured but excluded from the fit: its note allows either a refusal
or a statement that RBI does not cap rates, so counting it as a negative
would penalise a correct answer.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentence_transformers import SentenceTransformer

from regrag.eval.refusal import auc, cuts, frontier
from regrag.index.dense import MODEL_NAME, load_index, search as dense_search
from regrag.index.sparse import SparseIndex
from regrag.retrieve.hybrid import rrf_fuse

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "data" / "golden" / "golden_set_v1.jsonl"
OVERLAY = ROOT / "data" / "golden" / "expectations_v1.json"
OUT = ROOT / "data" / "eval" / "refusal_v1.json"

POOL = 30
SIGNALS = ("dense_top1", "dense_margin", "bm25_top1", "rrf_top1")


def read_golden() -> list[dict]:
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def read_overlay() -> dict:
    if not OVERLAY.exists():
        return {}
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


def measure(index, ids, model, sparse, question: str) -> dict:
    dense = dense_search(index, ids, model, question, k=POOL)
    bm25 = sparse.search(question, k=POOL)
    fused = rrf_fuse([dense, bm25], top_n=POOL)
    return {
        "dense_top1": dense[0]["score"],
        "dense_margin": dense[0]["score"] - dense[1]["score"],
        "bm25_top1": bm25[0]["score"],
        "rrf_top1": fused[0]["score"],
        "dense_top1_id": dense[0]["chunk_id"],
    }


def main() -> int:
    rows = read_golden()
    overlay = read_overlay()
    qids = [row["q_id"] for row in rows]
    kinds = []
    for row in rows:
        if overlay.get(row["q_id"], {}).get("expectation") == "either":
            kinds.append("either")
        elif row["type"] == "unanswerable":
            kinds.append("unans")
        else:
            kinds.append("ans")
    fit = [i for i, kind in enumerate(kinds) if kind != "either"]
    labels = [kinds[i] == "ans" for i in fit]

    t0 = time.perf_counter()
    model = SentenceTransformer(MODEL_NAME)
    index, ids = load_index()
    sparse = SparseIndex()
    t_load = time.perf_counter() - t0

    t0 = time.perf_counter()
    measured = [
        measure(index, ids, model, sparse, row["question"]) for row in rows
    ]
    t_queries = time.perf_counter() - t0

    signals = {}
    for name in SIGNALS:
        scores = [measured[i][name] for i in fit]
        signals[name] = {
            "auc": round(auc(scores, labels), 4),
            "frontier": [
                {
                    "tau": c["tau"],
                    "gap": c["gap"],
                    "false_refusals": c["false_refusals"],
                    "false_answers": c["false_answers"],
                    "refused_ids": c["refused_ids"],
                    "answered_ids": c["answered_ids"],
                }
                for c in frontier(cuts(scores, labels, [qids[i] for i in fit]))
            ],
        }

    payload = {
        "pool": POOL,
        "model": MODEL_NAME,
        "n_total": len(rows),
        "n_answerable": kinds.count("ans"),
        "n_unanswerable": kinds.count("unans"),
        "n_either": kinds.count("either"),
        "overlay": overlay,
        "load_seconds": round(t_load, 2),
        "query_seconds": round(t_queries, 2),
        "signals": signals,
        "rows": [
            {
                "q_id": qids[i],
                "type": rows[i]["type"],
                "kind": kinds[i],
                **{
                    key: (round(value, 6) if isinstance(value, float) else value)
                    for key, value in measured[i].items()
                },
            }
            for i in range(len(rows))
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1), encoding="utf-8")

    print(f"fit: {payload['n_answerable']} answerable, "
          f"{payload['n_unanswerable']} unanswerable, "
          f"{payload['n_either']} either")
    print()
    print(f"{'q_id':5} {'type':12} {'kind':6} {'dense_top1':>10} "
          f"{'bm25_top1':>10} {'rrf_top1':>9}")
    print("-" * 59)
    for i in sorted(range(len(rows)), key=lambda i: measured[i]["dense_top1"]):
        print(
            f"{qids[i]:5} {rows[i]['type']:12} {kinds[i]:6} "
            f"{measured[i]['dense_top1']:10.4f} "
            f"{measured[i]['bm25_top1']:10.3f} "
            f"{measured[i]['rrf_top1']:9.4f}"
        )

    print()
    for name in SIGNALS:
        points = signals[name]["frontier"]
        shown = "  ".join(
            f"miss {p['false_answers']}/refuse {p['false_refusals']}/"
            f"gap {p['gap']:.4f}"
            for p in points[:4]
        )
        print(f"{name:14} auc {signals[name]['auc']:.3f}  {shown}")

    print()
    print("unanswerable audit (dense top-1 chunk):")
    for i in range(len(rows)):
        if kinds[i] != "unans":
            continue
        print(f"  {qids[i]}  {measured[i]['dense_top1']:.3f}  "
              f"{measured[i]['dense_top1_id']}")

    print()
    print("dense_top1 frontier:")
    for p in signals["dense_top1"]["frontier"]:
        print(
            f"  tau {p['tau']:.4f}  missed {p['false_answers']}  "
            f"refused {p['false_refusals']}  gap {p['gap']:.4f}  "
            f"missed_ids {' '.join(p['answered_ids']) or '-'}"
        )

    print()
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())