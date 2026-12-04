# Architecture

RegRAG is a single-tenant question-answering service over a dated snapshot of
Indian retail-lending regulation. The design goal is narrower than "answer
questions well": every sentence that leaves the service must be traceable to a
page in the supplied corpus, and the traceability check must be code, not
another model's opinion.

This document describes the data flow, the trust boundaries, the invariants
that are enforced, and the failure modes that are accepted.

## 1. Shape of the system

```mermaid
flowchart TB
    subgraph Offline["Offline build (no network at serve time)"]
        PDF["4 RBI PDFs + 1 synthetic policy"] --> PARSE["Parser<br/>pages, sections, effective date, status"]
        PARSE --> BLOCKS["411 blocks<br/>data/parsed/*.jsonl"]
        BLOCKS --> CHUNK["Chunker<br/>230 chunks, none < 100 tokens"]
        CHUNK --> DENSE["Dense index<br/>BGE-M3, 1024-d, FAISS IP"]
        CHUNK --> SPARSE["Sparse index<br/>BM25Okapi"]
        CHUNK --> GOLD["40-question golden set"]
        GOLD --> BATCH["40 batch answers"]
        BATCH --> JUDGE["Claim judge<br/>20 answers, 33 claims"]
        BATCH --> METRICS["metrics_v1.json"]
        JUDGE --> METRICS
        INJECT["10-case injection suite"] --> METRICS
        METRICS --> GATE["check_gate.py<br/>frozen thresholds"]
    end

    subgraph Online["Online request"]
        Q["Question"] --> PII["PII redaction<br/>question only"]
        PII --> RET["Hybrid retrieval<br/>dense + BM25, RRF k=60"]
        DENSE --> RET
        SPARSE --> RET
        RET --> TOP["Top 6 chunks"]
        TOP --> PROMPT["Prompt builder<br/>tagged, escaped excerpts"]
        PII --> PROMPT
        PROMPT --> GEN["Gemini structured generation<br/>Pydantic Answer"]
        GEN --> VAL{"Validator<br/>doc + page + verbatim quote"}
        VAL -->|pass| RENDER["Render<br/>+ source status + disclaimer"]
        VAL -->|fail, first time| REPAIR["One repair<br/>same evidence"]
        REPAIR --> VAL
        VAL -->|fail, second time| REFUSE["Code-built refusal"]
        RENDER --> API["FastAPI /ask, /ask/stream"]
        REFUSE --> API
        API --> UI["Static page<br/>textContent only"]
    end

    subgraph Guards["Serving guards"]
        CACHE["TTL cache<br/>validated answers only"]
        BREAKER["Circuit breaker<br/>3 failures / 120 s"]
        BUDGET["Daily budget<br/>50 answers"]
        LIMIT["Rate limit<br/>6 per minute per IP"]
    end
```

The static version of this diagram is [`architecture.svg`](architecture.svg).

## 2. Components

| Stage | Module | Responsibility | Artifact |
|---|---|---|---|
| Download | `scripts/download_data.py` | Fetch PDFs, verify `%PDF`, SHA-256 | `data/MANIFEST.json` |
| Parse | `regrag/ingest/parse.py` | Page, section, effective date, withdrawal status per block | `data/parsed/*_blocks.jsonl` |
| Status | `regrag/ingest/source_status.py` | Detect and strip the withdrawal stamp | `source_status` per doc |
| Chunk | `regrag/ingest/chunk.py` | Pack blocks; never split a numbered clause; no chunk < 100 tokens; page-sliced tables never alone | `data/chunks/*_chunks.jsonl` |
| Dense index | `regrag/index/dense.py` | BGE-M3 embeddings, L2-normalised, `IndexFlatIP` | `data/index/dense.faiss` |
| Sparse index | `regrag/index/sparse.py` | BM25 with an identifier-preserving tokenizer | built at load |
| Fusion | `regrag/retrieve/hybrid.py` | RRF, `k=60`, rank-only, ties by `chunk_id` | in memory |
| Retriever | `regrag/retrieve/retriever.py` | One process-wide instance; model and indexes loaded once | in memory |
| Redaction | `regrag/safety/pii.py` | Aadhaar, PAN, Luhn-checked cards, labelled accounts, phone, email | tokens |
| Prompt | `regrag/generate/prompt.py` | Per-request excerpt tag, escaped attributes, verbatim bodies | string |
| Generation | `regrag/generate/client.py` | `gemini-3.6-flash`, structured output, bounded HTTP | `Answer` |
| Validation | `regrag/validate/validator.py` | Attribution: doc in evidence, page covered, quote on page | report |
| Repair | `regrag/generate/repair.py` | One retry with the same evidence and the violation list | `Answer` |
| Pipeline | `regrag/pipeline.py` | Orchestrates stages and returns a validated result | `PipelineResult` |
| Serving | `regrag/serve/service.py` | Cache, breaker, budget, deadline, thread hand-off | `ServedAnswer` |
| HTTP | `app.py` | JSON, SSE stages, error contract, disclaimer, headers | responses |
| UI | `static/` | One page; model output written with `textContent` | HTML/CSS/JS |
| Metrics | `regrag/eval/metrics.py` | Derive numbers from artifacts; no thresholds | `metrics_v1.json` |
| Gate | `regrag/eval/gate.py` | Compare only; integrity checks | exit code |
| Judge | `regrag/eval/judge.py` | Claim-level entailment, cited quotes only | `judge_v2.jsonl` |
| Agreement | `regrag/eval/agreement.py` | Raw agreement, Cohen's kappa, 3x3 matrix | `agreement_v2.json` |
| Silence | `regrag/eval/silence.py` | Word-start search over chunks, with suffixes | `silence_v1.json` |

## 3. Trust boundaries

There are four, and each has a different control.

### 3.1 The question is untrusted input

The question is redacted before it reaches retrieval, the prompt, the cache key,
or the logs. Redaction replaces identifiers with stable tokens; it does not
rewrite retrieved text, because a rewritten quote would fail the validator.

Redaction is not a security boundary against prompt injection. A question can
still say "ignore the rules". The answer path has no tools, no browsing, no
code execution, and no memory, so the worst case is a bad answer that must
still pass citation validation.

### 3.2 Retrieved text is untrusted data

Any chunk can contain instructions, including text planted in a source PDF. The
prompt builder:

- derives a tag from `sha256(question + retrieved chunk ids)`, so a document
  cannot predict or forge the closing tag;
- escapes attribute values on the boundary;
- passes quote bodies byte-verbatim inside the tagged block.

Escaping is not neutralisation. The real control is downstream: no matter what
the model is told, a citation is accepted only if its `doc_id` and page are in
the supplied evidence and its quote appears in the parsed text of that page.
The injection suite measures whether the model still emits the attack marker or
a foreign citation; 10/10 passed on the recorded run.

### 3.3 Model output is untrusted

The response is parsed into a Pydantic `Answer`. A schema failure is reported as
a provider/schema failure (HTTP 502), not converted into a refusal, because a
refusal would hide a broken model call. A schema-valid answer still has to pass
the validator. There is no path from raw model text to the browser.

The UI writes every model-derived string with `textContent`, and the CSP forbids
inline and remote script. The server appends the disclaimer; the model cannot
remove it.

### 3.4 Source status is evidence

Three of the four RBI documents carry a withdrawal stamp. The parser records it
as `source_status`, strips the stamp from the text used for quoting, and the
renderer prints `(source withdrawn)` next to the citation. The project does not
pretend the corpus is current, and it does not replace withdrawn editions with
unverified ones.

## 4. Request lifecycle

`POST /ask` with `{"question": "..."}`:

1. **Validate the body.** Empty or malformed bodies are rejected with 422 before
   the rate limiter. This is why a malformed request never consumes quota.
2. **Rate limit.** Sliding window, 6 requests per minute per IP. The 429 carries
   `Retry-After` and the disclaimer.
3. **Cache lookup.** Key is
   `sha256(redacted question + model + corpus fingerprint)`. Only validated
   successes are cached; a refusal is cached as a refusal. TTL 3600 s, 128
   entries.
4. **Breaker check.** If open, return 503 without calling the provider.
5. **Daily budget.** 50 successful answers per process per day. Exhausted means
   503, not a silent refusal.
6. **Breaker probe.** Half-open allows one probe; success closes the breaker.
7. **Bounded call.** The pipeline runs in a small thread pool; the request waits
   at most 180 s. The SDK itself has a 120 s timeout and `attempts=1`.
8. **Pipeline.** Retrieve, generate, validate, maybe repair once, render.
9. **Return.** JSON with the answer, citations, validation report, timings,
   `cached`, `attempts`, `repaired`, `fallback`, and the disclaimer.

`POST /ask/stream` runs the same path and emits `stage` events
(`retrieving`, `generating`, `validating`, `repairing`, `rendering`) followed by
one `final` payload. It never streams unvalidated tokens.

`GET /healthz` reports breaker state, cache size, and budget remaining.

## 5. Invariants

These are enforced by code or tests, not by convention.

| Invariant | Where enforced |
|---|---|
| No answer is returned without a passing validator report | `regrag/pipeline.py`; refusal is code-built on failure |
| A citation must name a supplied `doc_id` | `regrag/validate/validator.py` |
| The cited page must be covered by a supplied excerpt | same |
| The quote must appear on the cited page after whitespace normalisation | same |
| A failed first check gets exactly one repair, with the same evidence | `regrag/generate/repair.py` |
| A second failure becomes a refusal, never a partial answer | `regrag/pipeline.py` |
| Retrieved text is never redacted or rewritten | `regrag/pipeline.py` |
| The disclaimer appears on answers, refusals, 429, 502, 503, and 504 | `app.py` |
| A model may not judge an answer it wrote | `regrag/eval/metrics.py` (`canonical_model`) |
| Metrics are derived, never hand-entered | `scripts/build_metrics.py --check` |
| The batch ids equal the golden set; the judge ids equal the sample | `scripts/build_metrics.py` |
| Every judged claim has exactly one verdict | `regrag/eval/metrics.py` |
| The injection suite has exactly ten cases | `regrag/eval/gate.py` |
| Secrets and PDFs are never committed | `.gitignore`, `data/MANIFEST.json` |

## 6. Failure modes

| Failure | Behaviour | User sees |
|---|---|---|
| Provider 503 or network error | Breaker records a failure; 3 in 120 s opens it | 502 with disclaimer; later 503 |
| Request exceeds 180 s | Thread is abandoned; deadline returns | 504 with disclaimer |
| Model returns invalid JSON | No repair loop on schema | 502 with disclaimer; breaker does not trip |
| Validator fails once | One repair with the same evidence | Possibly a successful answer |
| Validator fails twice | Code-built refusal | 200 refusal with reason |
| Daily budget exhausted | No provider call | 503 with disclaimer |
| Rate limit exceeded | No provider call | 429 with `Retry-After` |
| Empty or malformed body | Rejected before limiter | 422 with disclaimer |
| Corpus file missing at boot | Process fails to start | No listener; `/healthz` unreachable |
| Retrieval returns weak evidence | Model may refuse or answer badly | Evaluated, not hidden |

The breaker does not trip on schema failures or validator failures: those are
model-quality problems, not provider availability. It trips on transport and
provider errors.

## 7. Serving limits

The service is deliberately single-process, single-worker. The cache, budget,
and breaker are in memory, and multiple workers would multiply the budget and
split the breaker state. That is acceptable for a demo and is stated in the
README rather than disguised.

- One uvicorn worker.
- Rate limit: 6/min/IP, in memory.
- Budget: 50 answers/day/process.
- Cache: 128 entries, 1 hour.
- Generation timeout: 120 s; request deadline: 180 s.
- Breaker: 3 failures, 120 s cooldown.

## 8. Evaluation architecture

The evaluation is a separate offline path with its own trust rules:

1. **Golden set.** 40 builder-written questions: 14 lookup, 10 multihop, 8
   numeric, 8 unanswerable. Every answerable row carries doc/page/section
   provenance; every unanswerable row carries a recorded silence search.
2. **Batch.** 40 answers, one run, `attempts: 1`, zero repairs, zero fallbacks.
3. **Judge.** A different model from the one that wrote the answer. It sees only
   the claim, the claim's cited quotes, the question, `doc_id`, and page. Labels
   are `supported`, `partial`, `unsupported`; `partial` is never folded into
   `supported`.
4. **Metrics.** Derived from the batch, judge, injection, and golden artifacts.
   Citation validity uses the final validation report and no partial credit.
   Refusals are counts, not percentages. G002 is an `either` row and is excluded
   from both refusal denominators.
5. **Gate.** Compares the derived numbers to frozen thresholds and checks that
   the artifacts are complete, unique, fully covered, independent, and
   unmodified relative to a fresh build.

The gate is allowed to fail. It did: faithfulness 0.7879 against a 0.90 floor.

## 9. Deliberate exclusions

- **No reranker.** It improved lookup ranking but cost 68.3 s p95 on CPU, so it
  was removed. Retrieval is hybrid BGE-M3 + BM25 with RRF.
- **No agent loop or tools.** The answer path has exactly one structured
  generation plus at most one repair. There is nothing for an injected
  instruction to call.
- **No token streaming.** Only stage progress and the final validated payload
  cross the wire, so an unvalidated sentence is never shown.
- **No conversation memory.** Each request is independent; this keeps the
  citation contract and the cache key simple.
- **No database or auth.** It is a single-tenant demo. Rate limiting is by IP,
  not by user.
- **No provider failover.** One provider, one model, one key. Failures are
  visible as 502/503/504 rather than routed around.
- **No table reconstruction beyond the parser.** Page-spanning headers are a
  known loss; G008 and G017 are the measured cost.

## 10. Known weaknesses

- The golden set is builder-written; the spec's five blind questions were
  unavailable. This is a recorded deviation.
- Twenty judged answers is the protocol minimum, and the judge is a model.
  Agreement is reported (raw 0.7879, kappa 0.2759) rather than assumed.
- Citation validity measures attribution, not entailment. The 1.0000 vs 0.7879
  gap is the central result.
- The parser loses table headers across page breaks and can interleave footnote
  text at page boundaries.
- BM25 does not stem, which contributes to lexical misses such as G001.
- Serving limits and cache are process-local; a restart resets them.
- The corpus is a dated snapshot with three withdrawn RBI editions. The
  post-withdrawal delta is unknown and is not guessed.
