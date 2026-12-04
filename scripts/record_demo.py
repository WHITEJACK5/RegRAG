"""Record the D20 browser demo against a running local server.

This is a recording tool, not part of the test suite. It needs Playwright and
the Edge channel; neither is a runtime dependency of RegRAG.

    python -m pip install playwright
    python scripts/record_demo.py --base-url http://127.0.0.1:8019

The output is a WebM in data/eval/demo_video/ plus two PNG stills and a JSON
record of what the page showed. The script refuses to overwrite a recording.
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "eval" / "demo_video"
QUESTION = (
    "What exit option must a borrower be given during the cooling-off "
    "period of a digital loan?"
)


def wait_for_meta(page, needle: str, timeout_ms: int = 180_000) -> str:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        text = page.locator("#answer-meta").inner_text()
        if needle in text:
            return text
        page.wait_for_timeout(250)
    raise TimeoutError(f"answer meta never contained {needle!r}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8019")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()

    out: Path = args.out
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"refusing to overwrite {out}; move it first")
    out.mkdir(parents=True, exist_ok=True)

    started = datetime.now(timezone.utc).isoformat()
    record: dict[str, object] = {
        "started_utc": started,
        "base_url": args.base_url,
        "question": QUESTION,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(out),
            record_video_size={"width": 1440, "height": 900},
            device_scale_factor=1,
        )
        page = context.new_page()
        page.goto(args.base_url, wait_until="networkidle")
        page.wait_for_selector("#ask-form")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out / "shot_home.png"), full_page=False)

        page.fill("#question", QUESTION)
        page.wait_for_timeout(600)
        page.click("#ask-button")
        fresh_meta = wait_for_meta(page, "fresh")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(out / "shot_answer.png"), full_page=False)
        record["fresh_meta"] = fresh_meta
        record["fresh_status"] = page.locator("#status").inner_text()

        # Let the viewer read the claim and the citation block.
        page.evaluate(
            "window.scrollTo({top: document.body.scrollHeight, behavior: 'smooth'})"
        )
        page.wait_for_timeout(2200)
        page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        page.wait_for_timeout(1000)

        page.click("#ask-button")
        cached_meta = wait_for_meta(page, "cached")
        page.wait_for_timeout(1800)
        page.screenshot(path=str(out / "shot_cached.png"), full_page=False)
        record["cached_meta"] = cached_meta
        record["cached_status"] = page.locator("#status").inner_text()

        video = page.video
        page.close()
        context.close()
        browser.close()

        if video is None:
            raise SystemExit("Playwright did not produce a video")
        saved = Path(video.path())
        target = out / "demo.webm"
        shutil.move(str(saved), target)
        record["video"] = str(target.relative_to(ROOT))
        record["finished_utc"] = datetime.now(timezone.utc).isoformat()
        (out / "recording.json").write_text(
            json.dumps(record, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    print(json.dumps(record, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
