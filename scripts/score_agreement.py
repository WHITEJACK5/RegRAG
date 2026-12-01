"""Score the D15 sample: hand labels against judge verdicts.

Writes Cohen's kappa, raw agreement, the 3x3 confusion matrix, and the
marginals to data/eval/agreement_v2.json. The sample metadata is read so
refusals are reported, not silently dropped.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from regrag.eval.agreement import AgreementError, agreement_report
from regrag.eval.labels import LABELS

LABEL_ROWS = ROOT / "data" / "eval" / "labels_v1.jsonl"
JUDGE_ROWS = ROOT / "data" / "eval" / "judge_v2.jsonl"
SAMPLE = ROOT / "data" / "eval" / "label_sample_v1.json"
OUT = ROOT / "data" / "eval" / "agreement_v2.json"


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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=LABEL_ROWS)
    parser.add_argument("--judge", type=Path, default=JUDGE_ROWS)
    parser.add_argument("--sample", type=Path, default=SAMPLE)
    parser.add_argument("--out", type=Path, default=OUT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    meta = read_json(args.sample)
    try:
        n_sample = int(meta["size"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(
            f"{display(args.sample)} has no integer size"
        ) from exc
    refused = meta.get("refused") or []
    if not isinstance(refused, list):
        raise SystemExit(
            f"{display(args.sample)} refused must be a list"
        )

    label_rows = read_jsonl(args.labels)
    judge_rows = read_jsonl(args.judge)
    try:
        report = agreement_report(
            label_rows,
            judge_rows,
            n_sample=n_sample,
            n_refused=len(refused),
        )
    except AgreementError as exc:
        raise SystemExit(str(exc)) from exc

    models = sorted(
        {str(row.get("model", "?")) for row in judge_rows}
    )
    payload = report.to_dict()
    payload["judge_models"] = models

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(
        f"sample: {report.n_sample} answers, "
        f"{report.n_refused} refusal(s)"
    )
    print(
        f"paired: {report.n_answers} answers, "
        f"{report.n_claims} claims"
    )
    print(f"raw agreement: {report.raw_agreement:.4f}")
    print(f"Cohen's kappa: {report.kappa:.4f}")
    print("judge model(s): " + ", ".join(models))
    print()
    print("confusion matrix (rows = hand, columns = judge)")
    print(
        f"{'':>12}"
        + "".join(f"{label:>12}" for label in LABELS)
        + f"{'total':>12}"
    )
    for label, row, total in zip(
        LABELS, report.matrix, report.human_counts
    ):
        print(
            f"{label:>12}"
            + "".join(f"{count:>12}" for count in row)
            + f"{total:>12}"
        )
    print(
        f"{'total':>12}"
        + "".join(f"{count:>12}" for count in report.judge_counts)
        + f"{report.n_claims:>12}"
    )
    print()
    print(
        "hand counts: "
        + ", ".join(
            f"{label}={count}"
            for label, count in zip(LABELS, report.human_counts)
        )
    )
    print(
        "judge counts: "
        + ", ".join(
            f"{label}={count}"
            for label, count in zip(LABELS, report.judge_counts)
        )
    )
    print(f"wrote {display(args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())