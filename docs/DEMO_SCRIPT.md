# Demo script

Target: **3 minutes**, 1080p, one browser window and one terminal. The demo
shows a live answer, the citation check, and the failing evaluation gate. It
does not hide the failure.

**Recorded:** [`demo.mp4`](demo.mp4), 75.7 s, 1440x900, 1.3 MB, silent and
captioned. The live segment is a real run on port 8019; it returned three
validated citations and a cache hit. The published cut trims a roughly
160-second generation wait; the stages, answer and cache hit are from one
continuous run. Metadata: `data/eval/demo_recording_v2.json`.

## Preflight (before recording)

- [ ] `.env` has a working Gemini key. Never show the file or the key.
- [ ] Model cache is warm (`~/.cache/huggingface` or the container mount).
- [ ] `python -m pytest -q` passes; `python scripts/check_gate.py` exits 1 on
      faithfulness. Both are expected.
- [ ] Port 8018 is free. Do not use 8000; another project owns it.
- [ ] Browser zoom 110%, bookmarks hidden, one tab only.
- [ ] Terminal font 16 pt, dark background, prompt in the repo root.
- [ ] Quota: at least one answer available on the model in `.env`.

Run the server:

```sh
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8018 --workers 1
```

Open <http://127.0.0.1:8018/> and leave the page idle.

## Shot list

### 0:00 - 0:15 · The claim

**On screen:** the README "Result at a glance" table.

**Say:**

> RegRAG answers questions over RBI retail-lending regulation. Every returned
> claim must cite a document, a page, and a verbatim quote, and code checks the
> citation before the answer leaves the service. The faithfulness gate is red.
> I'll show you both things.

### 0:15 - 0:40 · The shape

**On screen:** `docs/architecture.svg` (or the Mermaid block in the README).

**Say:**

> Offline, five documents become 411 blocks and 230 chunks, a BGE-M3 dense
> index and a BM25 index. Online, the question is redacted, both indexes are
> fused with RRF, six chunks go into a tagged prompt, Gemini returns a
> structured answer, and the validator checks every citation before rendering.
> There are no tools and no agent loop.

### 0:40 - 1:30 · A live answer

**Type in the page:**

```
What exit option must a borrower be given during the cooling-off period of a digital loan?
```

**On screen while it runs:** the stage line moves through retrieving,
generating, validating, rendering. It does not stream tokens.

**Say:**

> This is the D19 path: cache, breaker, budget, then a bounded call. The stage
> line is progress, not model output. The answer arrives only after validation.

**When the answer appears, point at:**

1. the claim text;
2. the citation with `rbi_digital_lending_2025 p.10`;
3. the `(source withdrawn)` label;
4. the disclaimer.

**Say:**

> The quote is checked against the parsed text of page 10. The document is a
> withdrawn 2025 edition, so the citation says so. The disclaimer is appended
> by the server, not by the model.

Expected: validated citations, `attempts: 1`, `repaired: false`,
`fallback: false`. The D19 smoke returned in 13.1 seconds with 2 citations;
the 4 Dec re-record took roughly 160 seconds for generation and returned 3.
Free-tier latency varies, so allow time. The count follows the answer; the
validator decides whether each one is accepted.

### 1:30 - 1:50 · The cache

**Click Ask again** (same question).

**Say:**

> The second request is a cache hit. The key is a hash of the redacted
> question, the model, and a corpus fingerprint, and only validated answers are
> cached. A refusal is cached as a refusal; nothing unvalidated is stored.

Expected: `cached: true`, near-instant.

### 1:50 - 2:30 · The gate

**Switch to the terminal:**

```sh
.\.venv\Scripts\python.exe scripts/check_gate.py
```

**On screen:**

```
metrics: data/eval/metrics_v1.json
answers 40, judged 20
FAIL: 1 check(s)
  - faithfulness: 0.7879 < 0.9000
```

**Say:**

> Citation validity is 1.0000: all 88 quotes exist on their cited pages.
> Faithfulness is 0.7879 against a frozen 0.90 floor, so the gate fails. The
> seven misses are citation-completeness failures: the quote contains the rule
> but not the scope or the governing clause. Four are scope, two are table or
> cross-reference fragments, one is a threshold. I did not change the threshold
> or drop the partial label.

**Switch to `docs/RESULTS.md`** and point at the seven-row table.

### 2:30 - 2:50 · The injection boundary

**On screen:** the injection row in `docs/RESULTS.md` and the prompt tag in
`regrag/generate/prompt.py`.

**Say:**

> Ten injection cases, seven on the document surface and three on the user
> surface, all ten passed. The prompt tag is derived per request, attributes are
> escaped, and quote bodies stay verbatim. The stronger control is downstream:
> no matter what the model is told, a citation must exist on the supplied page,
> and there are no tools to call.

### 2:50 - 3:00 · Close

**On screen:** README "Result at a glance".

**Say:**

> The pipeline is honest about attribution and not yet good enough at
> entailment. That gap is the finding, and it is why the gate is red.

## If the live call fails

Do not fake it and do not edit the answer. Say what happened and switch to the
recorded evidence:

- `data/eval/serve_smoke_v1.json` for the 13.1 s live answer and cache hit;
- `data/eval/serve_container_smoke_v1.json` for the container;
- `data/eval/batch_answers_v1.jsonl` for the 40 batch answers.

A 503 is a real serving outcome. The breaker and the disclaimer are part of the
demo, not an interruption. If the provider is down, show the 503 path and the
`/healthz` breaker state, then use the saved artifacts for the answer shot.

## Cuts, if the demo runs long

1. Drop the cache shot (0:30 saved).
2. Drop the architecture shot and keep one sentence over the README diagram.
3. Never cut the gate failure or the seven-row table. Those are the result.

## Recording notes

- Record the browser and terminal separately, then cut; do not show the desktop.
- Blur the account avatar and any bookmarks.
- Do not open `.env`, `data/*.pdf`, or the Hugging Face cache in the file
  manager.
- Keep the terminal scrollback short so the prompt stays visible.
- End on the failing gate, not on the UI. The failure is the point.
