"""Stage a Hugging Face Docker Space from this repository.

The Space needs the runtime files only: the app, package, static page, the
corpus artifacts the service fingerprints, and a Space-specific README with
the YAML metadata. Tests, docs, evaluation artifacts, virtualenvs, logs, and
`.env` are deliberately excluded.

Usage:
    python scripts/prepare_space.py
    hf upload <user>/regrag build/space --repo-type space
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "build" / "space"

SPACE_README = """---
title: RegRAG
emoji: "\U0001F4DA"
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 8000
pinned: false
---

# RegRAG

Citation-grounded question answering over RBI retail-lending regulation and a
synthetic internal lending policy. Every claim names a document, a page, and a
verbatim quote; code validates the quote before the answer is shown.

Source, results, and the failing evaluation gate:
<https://github.com/WHITEJACK5/RegRAG>

Educational project. Not legal, compliance, or financial advice.
"""

COPIES = (
    "app.py",
    "Dockerfile",
    "requirements.txt",
    "regrag",
    "static",
)
DATA_COPIES = (
    "data/MANIFEST.json",
    "data/synthetic_policy_v1.md",
    "data/index",
    "data/chunks",
    "data/parsed",
)
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


def stage(out: Path = DEFAULT_OUT, *, preload_model: bool = True) -> Path:
    """Write a clean Space staging directory and return it."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for name in COPIES:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, out / name, ignore=IGNORE)
        else:
            shutil.copy2(source, out / name)

    for name in DATA_COPIES:
        source = ROOT / name
        if source.is_dir():
            shutil.copytree(source, out / name, ignore=IGNORE)
        else:
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, out / name)

    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    if preload_model:
        dockerfile = dockerfile.replace(
            "ARG PRELOAD_MODEL=0", "ARG PRELOAD_MODEL=1", 1
        )
    (out / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    (out / "README.md").write_text(SPACE_README, encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="staging directory"
    )
    parser.add_argument(
        "--no-preload",
        action="store_true",
        help="download BGE-M3 at startup instead of baking it into the image",
    )
    args = parser.parse_args()
    out = stage(args.out, preload_model=not args.no_preload)
    print(f"staged: {out}")
    print("next: hf upload <user>/regrag " f"{out} --repo-type space")


if __name__ == "__main__":
    main()
