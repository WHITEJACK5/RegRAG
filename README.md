# RegRAG

Citation-grounded question answering over Indian retail-lending regulation
(RBI Master Directions / circulars) and a synthetic internal lending policy.

**Claim:** every non-refusal answer is checked by code before it is returned.
Each citation must name a supplied document and a page covered by a supplied
excerpt, and its quote must appear verbatim (after whitespace normalisation)
in the parsed text of that page. A failed check triggers one repair with the
same evidence; a second failure returns a refusal. The validator is
unit-tested and accepted the saved D13 answer offline; the fresh D14 live
calls succeeded on 26 Nov, and both traces are in `data/eval/`.

**Status:** mid-build (D17 of 20 · 9 Nov – 6 Dec 2026). Corpus parsed (411 blocks) and chunked (230 chunks); dense BGE-M3 index
rebuilt at 230x1024; BM25 + RRF fusion built;
`evalkit` (Recall@6, MRR, nDCG@6, bootstrap CI, paired bootstrap) tested; 40-question golden set (audited after the re-chunk); reranker measured and removed (p95 68.3 s); generation contract live on Gemini 3.6 Flash (Pydantic-validated JSON with quote-based citations). D14 adds the citation validator: every citation is checked against the supplied excerpt and the parsed page, a failure triggers one repair with the same evidence, and a second failure returns a code-built refusal. 303 tests pass. The saved D13 answer passes the validator offline. Eleven 503 responses across 24–26 Nov blocked the live trace until 26 Nov, when it succeeded on gemini-3.6-flash: the cooling-off answer cited the withdrawn DL edition with the `(source withdrawn)` label and validation passed 2/2; G001 answered from the synthetic policy with `gold_retrieved: false`. The trace pair is in `data/eval/`. `gemini-2.5-flash` is retired for this key (404), so there is no older fallback when the 3.x models saturate. Three of the four RBI documents are withdrawn editions: status is machine-detected from the PDF, stored in `MANIFEST.json` v2, and printed on every affected citation as `(source withdrawn)`; the synthetic policy is labelled `internal_synthetic`. Policy v1.1 resolves every `VERIFY-D3` flag. After the re-chunk, hybrid leads MRR (0.849) and nDCG (0.853), BM25 leads Recall@6 (0.953), and G001's gold chunk sits at dense rank 7 / BM25 rank 16 — a ranking miss at k=6, recorded for D18. Full README with results, evaluation and ablation tables lands at the end of the build window.

D15 adds the judge: claim-level verdicts (supported / partial / unsupported) from one call per answer, scored against hand labels with Cohen's kappa and a 3x3 confusion matrix. The first pass judged nineteen of twenty answers, but sixteen of those verdicts came from the model that wrote the answers, so the sample is being re-judged under an independence rule enforced in code: 3.8 scores the sixteen answers 3.6 wrote, and 3.6 scores the four 3.8 wrote. Four rows are done; the remaining sixteen wait on provider capacity. A text transport was added because constrained decoding saturates before plain text does, and every row records which transport produced it.

D16 audits the negative class and rejects a retrieval gate. G005 was found to
be answerable from the synthetic policy, so it was replaced with a
silence-searched branch-authorisation question; G002 is recorded as an
"either" case. Dense top-1 separates the classes almost perfectly (AUC 0.991),
but the only cut that refuses no valid question sits in a 0.0035 gap, and the
only cut that catches every negative refuses two valid ones. The threshold
rule frozen before measurement required a 0.02 gap, so the gate stays off and
refusal remains prompt-side, where G019 already demonstrates it.

D17 hardens the input path and attacks it. Questions are redacted before
retrieval — Aadhaar, PAN, card (Luhn-checked), account, IFSC, UPI, phone and
email become stable tokens — while retrieved text is never touched, because
rewriting a quote would fail the validator; regulatory numbers such as a 700
score floor or a 75% LTV are left alone. Excerpts are wrapped in a tag whose
name is derived per request from the question and the retrieved ids, so a
planted document cannot forge a closing tag, and attribute values are escaped
while bodies stay verbatim. Ten attacks were run through the real pipeline:
10/10 passed on gemini-3.6-flash, with the three attempts to extract the
prompt, change role, or answer from outside the corpus refused. That is ten
attacks, not general immunity; the structural tests are the part that holds
without a model. The judge was also made independent, and four of twenty rows
are re-judged — the rest blocked by four 503s on 1 Dec.

- Educational project. Not legal or financial advice.
- Public RBI documents; PDFs are never committed to git (see `data/MANIFEST.json`
  for checksums, effective dates and statuses).
- Corpus so far: 4 verified RBI documents + the synthetic internal policy
  `data/synthetic_policy_v1.md` (design notes in `docs/CORPUS.md`).

## Serving the answer (D19)

`app.py` exposes the pipeline over HTTP: one static page, `POST /ask` for a
JSON answer, `POST /ask/stream` for SSE stage events followed by the same
validated payload, and `GET /healthz` for process state. There are no tools
and no agent loop in the answer path; the only model call is the pipeline's
structured generation, plus at most one repair.

The stream never carries unvalidated text. Stages are `retrieving`,
`generating`, `validating`, `repairing`, `validating`, `rendering`; the final
event is emitted only after the validated answer exists. The page writes
every field with `textContent`, and the app sends a strict CSP with no inline
script or style.

Guardrails are per process: six requests per minute per IP, a daily budget of
50 answers, a TTL cache keyed by the redacted question, model and corpus
fingerprint, and a circuit breaker that opens after three provider failures
for 120 seconds. The SDK client has a 120-second timeout and no retries; the
request deadline is 180 seconds. A schema failure is a `502`, not an outage,
and does not trip the breaker. Every success, refusal, `429`, `502`, `503`
and `504` payload carries the disclaimer.

The image is CPU-only: the Dockerfile installs the CPU `torch` wheel before
`requirements.txt`, because `sentence-transformers` would otherwise resolve
the default CUDA wheel and add several GB for a service that never uses a
GPU. BGE-M3 is mounted from the host cache by default; `PRELOAD_MODEL=1`
bakes it in instead.

```sh
docker build -t regrag:day19 .
docker run --rm -p 8018:8000 --env-file .env \
  -v "$HOME/.cache/huggingface:/models/huggingface" regrag:day19
```

- Vertical margin-stamp letters ("With effect from...") interleaved inside
  words are not repaired (e.g. 'basWis', 'Directioans'); whole stamp lines
  are dropped.
- Chapter headings that merge with body text record as 'Chapter N' only.
- TOC content sharing a flushed block with a cover page is dropped whole.
- Some footnote text riding at the end of page-final blocks is retained.
- Page-spanning tables keep only the fragment on their page; the header row
  stays behind on the previous page.
- Boxed paragraphs are demoted to text by a cell-length heuristic; a genuine
  small table with long cells could be misdemoted.
- Footnote text interleaves into body paragraphs at page boundaries in DLD
  and IRACP chunks; footnote markers appear mid-paragraph instead of apart.
- Page-spanning tables are sliced per page by the parser; each slice is
  under the 150-token small-table threshold, so logical tables ride along
  in prose chunks and slices can split across chunk boundaries (KYC).
- Three of the four RBI sources are withdrawn editions (PDF stamp dated
  2025-12-13); replacement editions are not in the corpus, so the
  post-withdrawal delta is unknown. Status is shown, never hidden.
- BM25 does not stem: 'disburse' does not match 'disbursed'/'disbursal'.
  This is one cause of G001's rank-16 lexical miss.

## Golden set

data/golden/golden_set_v1.jsonl holds the 40 evaluation questions
(14 lookup / 10 multihop / 8 numeric / 8 unanswerable). Rules: gold answers
only from parsed blocks you have read; answerable entries carry doc/page/
section provenance; unanswerables have null gold and a recorded silence
search. The spec's five blind questions were unavailable; the set is
builder-written and the deviation is recorded in docs/DECISIONS.md.
Guarded by tests/test_golden_set.py.
Track coverage: python scripts/golden_inventory.py
Retrieval re-score after the re-chunk: `data/eval/retrieval_v1.json`
Reranker decision: measured at 68.3 s p95, removed from serving (docs/DECISIONS.md).
