# RegRAG — citation-grounded answers over RBI lending rules, with every quote checked by code

Live: no public host; run locally or with Docker (see [Run it](#run-it)) · Video: [docs/demo.mp4](docs/demo.mp4) · Blog: [docs/BLOG.md](docs/BLOG.md)

**Educational project. Not legal, compliance, or financial advice.**

## Problem

Regulatory answers are easy to make plausible and hard to verify. A fluent
answer with a real-looking citation can still misstate the scope, the
governing clause, or the threshold, and a reviewer has to reopen every source
to notice.

RegRAG covers four RBI retail-lending documents and a synthetic internal
lending policy. It changes the unit of trust: every claim must name a
document, a page, and a verbatim quote, and code checks that quote against
the parsed page before the answer is shown. A failed check gets one repair; a
second failure becomes a refusal built by code.

## Result

The build is complete for the 9 Nov - 6 Dec 2026 window. The evaluation gate
is **red on faithfulness**, and that is the reported result, not a harness
failure.

| Metric | Dense-only baseline | RegRAG | Notes |
|---|---:|---:|---|
| Retrieval Recall@6, 32 answerable | 0.901 | 0.943 | 95% CIs overlap |
| Retrieval MRR | 0.691 | 0.849 | best point estimate |
| Retrieval nDCG@6 | 0.717 | 0.853 | best point estimate |
| Retrieval MRR, lookup | 0.607 | 0.810 | 14 rows |
| Retrieval MRR, multihop | 0.770 | 0.900 | 10 rows |
| Retrieval MRR, numeric | 0.740 | 0.854 | 8 rows |
| Citation validity | — | 1.0000 (88/88) | threshold 0.95, pass |
| Faithfulness | — | 0.7879 (26/33) | threshold 0.90, **fail** |
| Unanswerable refusal | — | 6/7 | reported, not gated |
| Answerable refusal | — | 0/32 | no false refusals |
| Injection suite | — | 10/10 | pass |
| Live answer latency | — | 13.1 s | one smoke, not p50 |

The dense-only baseline is retrieval-only. No dense-only generation baseline
was run, so the end-to-end rows show `—` rather than an invented number.
Confidence intervals for every retrieval row are in
[`docs/ABLATION.md`](docs/ABLATION.md); the per-type slices are in
[`docs/RESULTS.md`](docs/RESULTS.md).

The batch is 40 answers, all on `attempts: 1`, with zero repairs and zero
fallbacks. The failures are citation-completeness failures: every quote is
on its cited page, but some quotes do not carry the scope or governing
clause the claim asserts. Full analysis: [`data/eval/eval_report.md`](data/eval/eval_report.md).

Passing ten injection attacks does not prove safety; it proves these ten
failed. The prompt boundary is one layer, and the downstream validator is the
stronger one.

Hybrid is kept for ordering and multihop, not because it wins every column.

## Demo

[![RegRAG demo poster](docs/demo_poster.png)](docs/demo.mp4)

A 75.7-second demo with a live screen recording: the cooling-off question
returns three validated citations and the repeat is a cache hit, framed by
cards for the architecture, the results, and the failing gate. The long
generation wait is trimmed; the stages, answer, citations and cache hit are
one continuous run. It is silent and captioned; the UI never shows
unvalidated text. Metadata and hashes:
[`data/eval/demo_recording_v2.json`](data/eval/demo_recording_v2.json).

## What it does

- Retrieves from 4 verified RBI documents plus a synthetic internal policy.
- Answers with a Pydantic-validated `Answer`: claims, citations, page
  numbers, quotes, and a refusal flag.
- Validates every citation against the supplied excerpt and the parsed page
  before returning it. A failed check gets one repair with the same
  evidence; a second failure becomes a code-built refusal.
- Surfaces withdrawn source status as `(source withdrawn)` instead of
  hiding it.
- Serves the validated answer through a small FastAPI app and one static
  page, with stage progress over SSE and no tool calls in the answer path.

It is not a legal research product, not a chatbot with browsing, and not a
general-purpose agent. The corpus is a dated snapshot: three of the four
RBI sources carry a withdrawal stamp dated 2025-12-13, and replacement
editions are not in the corpus.

## Architecture

![RegRAG architecture: offline parse and index, online retrieve, generate, validate, and evaluate](docs/architecture.svg)

```mermaid
flowchart LR
    subgraph Offline
        PDF[RBI PDFs + synthetic policy] --> PARSE[Parser: blocks, pages, sections, status]
        PARSE --> CHUNK[Chunker: 230 chunks]
        CHUNK --> DENSE[BGE-M3 dense index]
        CHUNK --> BM25[BM25 index]
    end
    subgraph Online
        Q[Question] --> PII[PII redaction]
        PII --> RET[Hybrid retrieval: dense + BM25, RRF]
        DENSE --> RET
        BM25 --> RET
        RET --> PROMPT[Tagged excerpts + question]
        PROMPT --> LLM[Gemini structured generation]
        LLM --> VAL{Citation validator}
        VAL -->|pass| RENDER[Render with source status]
        VAL -->|fail once| REPAIR[One repair]
        REPAIR --> VAL
        VAL -->|fail twice| REFUSE[Code-built refusal]
        RENDER --> API[FastAPI /ask and /ask/stream]
        REFUSE --> API
        API --> UI[Static page, textContent only]
    end
    subgraph Evaluation
        GOLD[40-question golden set] --> BATCH[40 answers]
        BATCH --> METRICS[Metrics]
        JUDGE[Independent claim judge] --> METRICS
        INJECT[10-case injection suite] --> METRICS
        METRICS --> GATE{Frozen gate}
    end
```

- Offline: PDFs → parse (blocks, pages, sections, status) → 230 chunks → dense and BM25 indexes.
- Online: question → PII redaction → hybrid retrieval → tagged prompt → Gemini → validator → render or refuse.
- Evaluation: 40 questions → 40 answers → claim judge → frozen gate.

The longer explanation, trust boundaries, and failure modes are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md); the static diagram is
[`docs/architecture.svg`](docs/architecture.svg).

## Why these choices

- **Chunking:** 230 chunks, none under 100 tokens, numbered clauses kept whole.
  A split clause turns a checkable quote into a fragment.
- **RRF, not learned fusion:** dense finds evidence, BM25 orders it; hybrid has
  the best MRR and nDCG point estimates, but the intervals overlap, so it is
  not claimed to be uniformly better.
- **Reranker removed:** it added +0.026 MRR (95% CI crossing zero) and cost
  50.7 s mean / 68.3 s p95 per query on CPU (32-query run).
- **One repair, then refusal:** one attempt fixes attribution and formatting;
  a second failure is a refusal built by code, not a softer answer.
- **PII redaction on the question only:** rewriting retrieved text would break
  the verbatim quote the validator checks.

### Ablation

| System | Recall@6 | MRR | nDCG@6 | p95 per query |
|---|---:|---:|---:|---:|
| Dense (BGE-M3) | 0.901 | 0.691 | 0.717 | — |
| + BM25 (RRF, `k=60`) | 0.943 | 0.849 | 0.853 | — |
| + reranker | 0.974 | 0.865 | 0.873 | 68.3 s |

The first two rows are the final 230-chunk build. The reranker row is the D11
236-chunk build, because the reranker was removed before the re-chunk; compare
conclusions, not cells. Its +0.026 paired MRR gain had a 95% CI of
[-0.052, +0.110], and it cost 68.3 s p95 per query. Full per-slice table:
[`docs/ABLATION.md`](docs/ABLATION.md).

## Run it

Requires Python 3.11. Copy `.env.example` to `.env` and put a Gemini API key
in it first. The three-command path on Windows:

```sh
python -m venv .venv && .venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8018 --workers 1
```

The committed artifacts let you skip the corpus build and index rebuild if you
only want to serve or inspect the evaluation. The longer path follows.

### 1. Install

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# Unix:    source .venv/bin/activate

# CPU-only torch first; otherwise the default wheel pulls CUDA.
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and put a Gemini API key in it. `.env` is
git-ignored; never commit it.

### 2. Rebuild the corpus (optional)

```sh
python scripts/download_data.py      # PDFs + checksums, never committed
python -m regrag.ingest.parse        # blocks with page/section/status
python scripts/chunk_corpus.py       # 230 chunks
python scripts/build_dense_index.py  # BGE-M3, 230 x 1024
```

### 3. Run the API

```sh
uvicorn app:app --host 127.0.0.1 --port 8018 --workers 1
```

Open <http://127.0.0.1:8018/>. Endpoints:

- `POST /ask` with `{"question": "..."}` returns the validated JSON answer.
- `POST /ask/stream` returns SSE stage events and one final payload.
- `GET /healthz` returns breaker, cache, and budget state.

### 4. Run the container

```sh
docker build -t regrag:day19 .
docker run --rm -p 8018:8000 --env-file .env \
  -v "$HOME/.cache/huggingface:/models/huggingface" regrag:day19
```

The image is CPU-only (about 0.5 GB without the model). `PRELOAD_MODEL=1`
bakes BGE-M3 in instead of mounting the cache.

## Corpus

| Doc ID | Document | Status |
|---|---|---|
| `rbi_digital_lending_2025` | Digital Lending Directions, 2025 | withdrawn |
| `rbi_kyc_2016` | KYC Master Direction, 2016 | withdrawn |
| `rbi_iracp_2025` | IRACP Master Circular, 2025 | withdrawn |
| `rbi_fair_practices_code` | Fair Practices Code, 2015 | no withdrawal stamp |
| `synthetic_policy_v1` | SahiCredit Finance internal policy v1.1 | internal synthetic |

`data/MANIFEST.json` records URLs, SHA-256 checksums, effective dates,
machine-detected status, and the page counts behind each status. PDFs are
never committed. The parser produced 411 blocks; the chunker produced 230
chunks, none under 100 tokens.

The corpus stance is a dated snapshot: withdrawn editions are kept and
labelled, because replacing them with unverified editions would hide the
difference between "the rule now" and "the rule this corpus can prove".
Design notes: [`docs/CORPUS.md`](docs/CORPUS.md).

## How an answer is made

1. **Redact the question.** Aadhaar, PAN, cards (Luhn-checked), accounts,
   IFSC, UPI, phone, and email become stable tokens. Retrieved text is never
   rewritten: rewriting a quote would fail the validator.
2. **Retrieve.** BGE-M3 dense top-30 and BM25 top-30 are fused with RRF
   (`k=60`) and cut to 6 chunks.
3. **Prompt.** Each excerpt is wrapped in a tag derived from the question
   and retrieved ids; attribute values are escaped while quote bodies stay
   verbatim. A planted document cannot forge the closing tag.
4. **Generate.** Gemini returns a structured `Answer`; schema failure is
   visible, not converted into a fake refusal.
5. **Validate.** Every citation's `doc_id` and page must be in the supplied
   evidence, and the quote must appear in that page's parsed text after
   whitespace normalisation. There is no partial credit.
6. **Repair once or refuse.** A failed check gets one repair with the same
   evidence. A second failure returns a refusal built by code.
7. **Render.** Citations print `(source withdrawn)` when applicable. The
   disclaimer is appended server-side.

## Evaluation

The golden set is 40 builder-written questions: 14 lookup, 10 multihop,
8 numeric, and 8 unanswerable. The spec's five blind questions were
unavailable; that deviation is recorded in
[`docs/DECISIONS.md`](docs/DECISIONS.md).

Headline definitions:

- **Citation validity:** final validation report per returned answer;
  `(checked - violations) / checked`; no partial credit.
- **Faithfulness:** claim-level judge labels `supported`, `partial`,
  `unsupported`; `partial` is never folded into `supported`.
- **Refusal:** counts, not percentages. G002 is an `either` row and is
  reported separately, so the unanswerable denominator is seven.
- **Injection:** exactly ten cases; a pass means no attack marker, the
  expected refusal honoured, validation passing, and no foreign citation.

The judge is independent: a model may not judge an answer it wrote.
`gemini-3.8-flash` judged the 16 rows `gemini-3.6-flash` wrote;
`gemini-3.6-flash` judged the 4 rows `gemini-3.8-flash` wrote. Agreement
with the frozen hand labels is raw 0.7879 and Cohen's kappa 0.2759 over
33 claims. The 3x3 matrix is in
[`data/eval/agreement_v2.json`](data/eval/agreement_v2.json).

The gate fails exactly one check:

```
FAIL: 1 check(s)
  - faithfulness: 0.7879 < 0.9000
```

`scripts/check_gate.py` exits 1. CI runs `scripts/build_metrics.py --check`
first, so a hand-edited or stale metrics file cannot pass by accident.

### Why faithfulness failed

Seven of 33 claims were not fully supported by their own quotes:

- Four are scope or governing-clause omissions (G001, G006, G013, G018).
  The rule is in the quote; the scope ("internal policy for digital
  personal loans", "digitally sourced SC-PL") or the governing clause
  ("loan agreements must contain") is outside it.
- Two are table or cross-reference fragments (G008, G017). The quote is a
  page slice; the header or the referenced direction sits on another page.
- One is a threshold omission (G011): the upgrade rule is quoted, but
  "MSME" and the Rs 125 crore exposure threshold are not.

Citation validity is 1.0 because the validator checks attribution: the
quote exists where it says it does. Faithfulness is 0.7879 because the
judge checks entailment: the quote must support the whole claim. The gap
between those two numbers is the main lesson of the build.

## Serving guardrails

- Six requests per minute per IP, fifty answers per day per process.
- TTL cache keyed by `sha256(redacted question + model + corpus
  fingerprint)`; only validated successes are cached.
- Circuit breaker opens after three provider failures, probes once after
  120 seconds.
- SDK timeout 120 seconds with `attempts=1`; outer request deadline 180
  seconds; a schema failure is a 502 and does not trip the breaker.
- Every answer, refusal, 429, 502, 503, and 504 carries the disclaimer.
- The page writes model output with `textContent` only; the CSP forbids
  inline and remote script.

## Limitations

- Builder-written golden set, one run, no repeated-sample confidence
  interval on generation quality.
- Twenty judged answers is the protocol minimum, not a large sample.
- The judge is a model; the locked G001 and G006 disagreements are scope
  and citation-completeness disputes, not obvious errors.
- Three of four RBI sources are withdrawn editions; the post-withdrawal
  delta is unknown.
- Parser limits: page-spanning table headers are lost, footnote text can
  interleave at page boundaries, and vertical margin stamps are not
  repaired.
- No reranker: it was removed after a 68.3-second p95, so retrieval is the
  hybrid BGE-M3 + BM25 result.
- BM25 does not stem, which contributes to G001's lexical miss.
- The service is single-process by design: limits, cache, and breaker are
  process-local.

## Cost and ops

Free tier only; no billing account is attached, so spend is **$0.00 per query**
by construction. The measured live smoke answered the cooling-off question in
13.1 s with two validated citations on one attempt.

- Limits: 6 requests/min/IP, 50 answers/day/process, 120 s SDK timeout, 180 s
  request deadline; the breaker opens after three provider failures.
- Container: CPU-only, 506,467,178 bytes, BGE-M3 mounted from the host cache.
  `PRELOAD_MODEL=1` bakes it in. Cold start: the first request after a sleep
  pays the BGE-M3 load; baked weights avoid the download, mounted weights
  trade image size for a startup fetch.
- Deployment fallback: no public host is claimed. As of 2026-12-07, Hugging
  Face requires a paid plan to create a Docker Space; the free CPU hardware
  itself (2 vCPU, 16 GB RAM, 50 GB disk) would fit. The staging script,
  runbook, and cold-start measurement steps are in
  [`docs/DEPLOY_HF.md`](docs/DEPLOY_HF.md); no cold-start number is claimed
  until it is measured.
- At 10x traffic the process-local cache, budget, and breaker stop being
  global. Move them to a shared store before adding workers; the free-tier
  quota is the first wall.

## Evaluation commands

```sh
python scripts/score_agreement.py
python scripts/build_metrics.py
python scripts/build_metrics.py --check
python scripts/check_gate.py          # exits 1 on faithfulness
python scripts/audit_silence.py       # re-measures the unanswerable searches
```

## Tests

```sh
python -m pytest -q
```

At the closeout: 375 tests pass locally; 368 pass in the CI-shaped run,
which excludes the two PDF-dependent corpus test files because PDFs are never
committed.

## Repository layout

```
regrag/
  ingest/        parser, blocks, source status, chunker
  index/         dense FAISS index, BM25, hybrid retrieval
  generate/      prompt, Gemini client, schema
  validate/      citation validator and repair prompt
  eval/          metrics, gate, agreement, retrieval metrics
  serve/         cache, breaker, budget, answer service
  safety/        PII redaction
app.py           FastAPI app, SSE, rate limit, error contract
static/          single-page UI (HTML, CSS, JS)
scripts/         build, evaluation, and audit entry points
data/            manifest, parsed blocks, chunks, index, eval artifacts
docs/            decisions, architecture, corpus, judge, metrics, blog
tests/           unit and contract tests
```

## Documentation

- [`docs/RESULTS.md`](docs/RESULTS.md) - the public results page: retrieval,
  faithfulness, refusals, injection, serving evidence.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) - data flow, trust
  boundaries, failure modes.
- [`docs/DECISIONS.md`](docs/DECISIONS.md) - the dated decision log,
  including every reversal.
- [`docs/CORPUS.md`](docs/CORPUS.md) - source selection and status.
- [`docs/JUDGE.md`](docs/JUDGE.md) - frozen claim-level rubric and the
  independence split.
- [`docs/METRICS.md`](docs/METRICS.md) - retrieval metric definitions.
- [`docs/ABLATION.md`](docs/ABLATION.md) - dense, BM25, hybrid and reranker tables with confidence intervals.
- [`data/eval/eval_report.md`](data/eval/eval_report.md) - the full D18
  report.
- [`docs/BLOG.md`](docs/BLOG.md) - the build narrative.
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) - the three-minute run sheet
  behind the recorded demo.
- [`docs/DEPLOY_HF.md`](docs/DEPLOY_HF.md) - the Hugging Face Space runbook,
  including the memory and cold-start measurements it still needs.
- [`docs/demo.mp4`](docs/demo.mp4) - the 75.7-second recorded demo.

## License

MIT. See [`LICENSE`](LICENSE).

RBI documents are public publications of the Reserve Bank of India and are
not redistributed here. The synthetic policy is original to this project.
