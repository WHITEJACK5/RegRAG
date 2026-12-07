# Decision log — RegRAG

One entry per real decision, newest at the bottom. This is the raw material
for the README's "Why these choices" section and for interview stories.

## D1 · Mon 9 Nov 2026

- Generation LLM: **Google Gemini** — free tier now (cap by construction:
  no billing), paid spend cap set before D12; model `gemini-2.5-flash`
  pending a pricing re-check at generation time.
- Corpus = 4 RBI docs + 1 synthetic policy (within the spec's 4–6 range).
- Downloader needs browser-like headers (incl. `Referer: https://www.rbi.org.in/`)
  to defeat RBI's bot-wall; validated by diffing bare-UA vs browser-UA
  responses (bare returned HTML, browser returned `application/pdf`).
- Python 3.11.9, venv; dependencies grow per-week, never pre-installed.

## D2 · Tue 10 Nov 2026

- Synthetic policy: SahiCredit Finance Pvt Ltd; products = personal + vehicle
  - consumer durables; **LTI ≤ 40%**; **aggregate ticket ≤ ₹10L**;
    **grievance TAT 7 working days** — deliberately stricter than the baseline
    to create honest multi-hop questions.
- Tests-before-satisfaction: the 5-page floor test FAILED the v1 draft
  (1,251 words). The document was extended with real substance (named fee
  schedule, LSP governance, repossession conduct, complaint category
  discipline) — the gate was not lowered.
- Policy numerical values accepted as written by the owner (recorded in the
  policy's version note).

## D3 — Package layout (2026-11-11)

regrag/ is the Python package (library code); scripts/ are thin CLI entry points.
Library code must be importable and testable without a shell; scripts exist so a
human can run one thing from PowerShell.

## D3 — effective_date lives in MANIFEST.json (2026-11-11)

The version date is human-verified and stored in the manifest; the parser only
inherits it. The FPC PDF carried three conflicting dates (filename, metadata,
letterhead); a parser would have to guess. The PDF is frozen evidence; the
manifest is the judgment.

## D3 — "Mojibake" was a console artifact (2026-11-12)

The parsed JSONL files were always clean UTF-8; the a^~-sequences came from
PowerShell Get-Content decoding UTF-8 files with the ANSI (cp1252) codec at
display time. Proof: Get-Content -Encoding UTF8 and Python print both show
correct characters; every fake run was exactly 3 chars = 3 UTF-8 bytes of one
correct character. Lesson: verify at the layer where the defect lives.
\_fix_mojibake stays as insurance (no-op on clean text).

## D4 — Golden set conventions (2026-11-12)

One JSON object per line; q_ids ordered G###. Four types: lookup, multihop,
numeric, unanswerable (target mix 14/10/8/8 + 5 friend-written). The schema
holds ONE primary gold_doc even for multihops; the second source lives in
notes and the eval scorer must check both. Unanswerables have null gold
fields, expect refusal, and must record which blocks were checked.

## D4 — Verified silence (2026-11-12)

An "unanswerable" claim is itself a factual claim. G005's silence was verified
with Select-String across the policy and all parsed blocks before entry.
Habit: no unanswerable enters the set without a recorded search.

## D5 — Prose-table demotion (2026-11-13)

pdfplumber captures RBI's boxed paragraphs as tables (drawn borders trigger
extract_tables). About half of IRACP's "101 tables" were boxed prose. Rule:
a captured table whose cells are mostly >80-char sentences is prose and is
relabeled is_table=false. Evidence: 10 hand-audited blocks; heuristic agreed
with all 10. Also fixed: demoted strings hit \_make_block's list-join branch
(" ".join on a string shreds characters) - lay dormant for 2 days until the
first string ever reached that branch. Lesson: new data paths need a test.

## D5 — Golden set adopts guide section 11 fields (2026-11-13)

key_facts (2-4 short strings the answer must contain) added to all entries;
the judge will score answer correctness against them. gold_chunks will be
filled when the chunker (D6) creates chunk ids. Note: the "9 commits at day
end" rule is our own working agreement from D1 - neither ramayana document
prescribes commit cadence.

"Doc-id convention: the 5th corpus member is synthetic_policy_v1 everywhere (tests, chunks, gold). The md's own metadata table said synthetic_internal_policy; aligned file to contract, 16 Nov."

## D6 — Chunker packing rules (2026-11-16)

Token ≈ whitespace word. TARGET=400 / MAX=500 / MIN=100 tokens; 60-token
(~15%) overlap only at split boundaries, never inside intact blocks. Tables
≤150 tokens ride along with surrounding prose; larger tables stand alone
whole. Sub-MIN blocks merge forward into the next block group; the document's
final tail merges backward. Output: 236 chunks across 5 docs, deterministic,
every block covered exactly once.

## D6 — Merge-forward section labels lag (2026-11-16)

Synthetic policy section 8 (~90 tokens) fell under the MIN floor and merged
forward into section 9's chunk; the chunk `section` label takes the LAST
section, so it reads "9." while carrying section 8's text. First live
sighting of the merge-forward rule. Accepted: text is intact, only the label
is imprecise — retrieval works on text, not labels.

## D6 — Page-sliced tables never stand alone (2026-11-16)

The parser slices page-spanning tables per page (KYC FPI tables: b120=108w,
b121=77w, ...). Each slice is under the 150-token small-table threshold, so
each correctly rides along in prose — with the consequence that a big
logical table NEVER becomes a standalone chunk and its slices can split
across chunk boundaries (b120+b121 shared c0099 only by luck). New nuance
of the known page-spanning-table limitation. Lesson: inspect the unit, not
the bundle — I mis-sized b120 from the chunk text instead of the block.

## D6 — Synthetic effective_date corrected (2026-11-16)

The md carried placeholder `effective_date: 2026-01-01`, contradicting its
own metadata table. Hand-check caught it; corrected to 2026-11-10. The
header is human-declared and loader-verified because a wrong version date
poisons every inherited chunk silently.

## D7 — Dense index design (2026-11-19)

BGE-M3 (1024 dims), L2-normalised vectors into FAISS IndexFlatIP. With unit
vectors the inner product IS cosine similarity, so no metric bookkeeping and
no score rescaling anywhere downstream; scores land in [-1, 1]. Exact search
on purpose: 236 vectors is ~1 MB, brute force costs microseconds, and an ANN
index's silent recall loss would poison every ablation number in D10.
FAISS returns row numbers, not chunk ids; data/index/dense_ids.json is the
persisted row->id map and load_index() refuses a length mismatch - a
desynchronised map returns confidently wrong chunks, the worst failure mode
retrieval has. The model is injectable so tests exercise the pipeline
against a deterministic fake encoder in milliseconds.

## D7 — Measured embedding cost (2026-11-19)

236 chunks, CPU-only, sentence-transformers 6.3.0: model load 8.17 s,
embedding 2563.30 s (42:43, 0.09 chunks/s, ~10.9 s/chunk). An earlier
identical run displayed 1953 s (32:33): 31% slower for the same work,
consistent with thermal throttling on a long CPU-bound job - we record the
slower instrumented number. Consequences: (1) re-embedding is an offline
batch job, never interactive; (2) the deploy must ship the built index - a
43-minute cold start is a dead demo; (3) query-side encoding of one short
query is a different (much smaller) cost and must be measured separately
for the p95 < 4 s budget.

## D7 — Fake encoder lesson + persist-before-metadata (2026-11-19)

First successful embedding run crashed after 42 minutes on
`model.name_or_path`: that attribute belongs to the underlying transformers
model, not the SentenceTransformer wrapper. The tests passed because the
FakeEncoder exposed the attribute - a test double more accommodating than
the real object hid the defect. Fix: label the model at load time and read
injected models with getattr(..., default). Two habits banked: (1) a fake
must mirror the real contract, or the code must not depend on unverified
attributes; (2) the builder persisted index and ids BEFORE building
metadata, so a metadata crash cost only metadata, not the compute -
persist expensive results before anything that can fail.

## D8 — BM25 tokenizer keeps identifiers whole (2026-11-19)

BM25 sees only tokens, so the tokenizer is its entire interface to the
corpus. Pattern: [a-z0-9]+(?:[.\-/][a-z0-9]+)\* over lowercased text, so
"2.1.2", "21.04.158" and "2025-05-08" stay single tokens. Splitting on
dots turns a section number into tokens present on every page - IDF then
rewards nothing. Guarded by tests: identifier stays whole, case folds,
id order matches the corpus loader. Library: rank_bm25 over bm25s - at
236 chunks speed is irrelevant, and a ~100-line library is auditable.

## D8 — RRF fuses ranks; demo shows why (2026-11-19)

score(d) = sum 1/(60 + rank) over lists, k=60 per Cormack et al. 2009,
ties broken by chunk_id for determinism. Query "para 2.1.2 term loan
overdue 90 days": dense top-4 span 0.6161-0.6102 (0.006) - a near-tie it
cannot resolve, gold c0002 at rank 3; BM25 spans 21.0-12.5 with c0002
first. Fused: c0002 rises to rank 1 because BM25 rank 1 + dense rank 3
(1/61+1/63) beats dense rank 1 + BM25 rank 5 (1/61+1/65). This is the
ablation hypothesis in miniature; D10 measures it on the full golden set.
The semantic query stayed stable at rank 1 - fusion did not damage what
dense already did well.

## D9 — Metric definitions and the empty-gold guard (2026-11-19)

Recall@6 = fraction of gold chunks in the top 6 (k matches the prompt
budget); MRR = reciprocal rank of the first gold hit; nDCG@6 = binary-
relevance DCG divided by the ideal DCG. Multi-gold rows use the full gold
denominator, so G007's 3 gold chunks make 2-of-3 recall 0.667, not 1.0.
Unanswerables have empty gold_chunks by design and are scored by refusal,
not recall; every metric raises ValueError on empty gold instead of
returning 0, because a 0 would silently poison the average and hide a
scorer that forgot to filter unanswerables. The guard is the instrument's
contract: fail loudly at the boundary, not quietly in the table.

## D9 — Bootstrap CI is deterministic and intervals decide claims (2026-11-19)

Percentile bootstrap: resample the per-question scores 1000 times, take
the 2.5th/97.5th percentiles of the means, seed the RNG. A fixed seed
makes two runs on the same data agree, so an ablation row is reproducible.
With 40 questions a few points are noise; report the interval and do not
claim an improvement the interval does not support. The toy example
(gold ["a"], retrieved ["b","c","a"]) prints Recall@6 1.000, MRR 0.333,
nDCG@6 0.500; the bootstrap CI on three values spans [0.000, 1.000],
which is the honest picture of a tiny sample.

## D10 — Golden-set integrity: taxonomy, page 0, G008/G018 (2026-11-20)

Type is a property of the evidence required, not of how many rules an answer
mentions. `multihop` requires gold chunks from at least two distinct chunks; a
single chunk holding a rule and its exception is `lookup` (G018 reclassified).
G008 cited a page-28 table that duplicated c0034 under §5.9; it now cites
c0027 (§5.4). Guards added: `test_multihop_needs_two_chunks`,
`test_gold_page_is_covered_by_gold_chunks`, `test_gold_section_matches_a_gold_chunk`.
The synthetic policy has no printed page, so `pages: [0]` is the sentinel; the
presence check tests `is not None`, not truthiness. The earlier `if r["gold_page"]`
form silently skipped page 0. Lesson: zero is data, not absence.

## D10 — Aggregation lives in `regrag/eval/report.py` (2026-11-20)

The scorer does I/O: load BGE-M3, encode 32 queries, call three retrievers.
The report module does arithmetic: `score_rows`, `summarize`, `markdown`, all
pure and tested against a four-question toy set with hand-computed means. A
wrong mean is invisible in a plausible-looking table, and proving it right
must not require a 2 GB encoder. Same fake-encoder principle as D7. The run
persists `data/eval/retrieval_v1.json` and it is committed with the table, so
the numbers can be recomputed without re-encoding.

## D10 — First ablation: hybrid stays, BM25 is the bar (2026-11-20)

On 32 answerable rows all systems reach 0.917–0.953 Recall@6. BM25 has the best
overall MRR point estimate (0.840) against dense 0.673 and hybrid 0.839; hybrid
is best on multihop MRR (0.900 vs 0.820 and 0.725). Dense finds lookup evidence
(0.929 recall) but orders it poorly (0.604 MRR) — an ordering gap, which is what
a cross-encoder addresses. Every pair of 95% intervals overlaps, so none of
these differences is established at n=32. Decision: keep the hybrid pool for
D11; the reranker must clear BM25's 0.840 overall MRR point estimate or be cut.

## D10 — The 40 questions are builder-written (2026-11-20)

The spec asks for five blind questions from a second person. No confirmed
second person was available by D10, so all 40 rows were written by the builder
while reading the corpus. Consequence: lexical overlap between question and
regulation wording flatters BM25, and the ablation table must say so. The table
in `docs/ABLATION.md` is labelled builder-written. Upgrade path: if a blind set
exists before D19, swap it in while preserving the 14/10/8/8 mix, re-score, and
amend the table, README and this log in a new commit. The set is never
presented as blind.

## D11 — Reranker measured, rejected, removed (2026-11-21)

Pre-registered keep rule: overall MRR gain >= 0.03, paired 95% CI excludes 0,
p95 rerank latency <= 1.0 s/query. `BAAI/bge-reranker-base` over the hybrid
top-30: MRR 0.839 -> 0.865 (+0.026), paired CI [-0.052, +0.110]; lookup
0.821 -> 0.905, multihop 0.900 -> 0.867, numeric unchanged; pool ceiling @30
= 1.000. Latency: mean 50.7 s, p95 68.3 s, 0.59 pairs/s; 1621 s for 32
queries; model load 6.6 s from cache. Three independent failures -> removed
from the serving path. Code stays in `regrag/retrieve/rerank.py` as an
experiment, not wired into generation. Mechanism for the multihop regression:
a cross-encoder scores each chunk against the query independently, so it
cannot reward two chunks that are jointly sufficient; promoting one can push
its partner out of the top 6.

## D11 — Paired bootstrap is the A/B test (2026-11-21)

D10 compared systems with separate intervals; overlapping intervals do not
mean "no difference" because they include between-question variance that
cancels in a paired design. `paired_bootstrap_diff` resamples question
indices in lockstep and returns a CI for mean(a - b). D11 used it for the
reranker gain. Future A/B claims use the paired interval; the D10 table was
not recomputed because its decision (hybrid stays) did not rest on a pairwise
claim.

## D12 — Free tier is a project property, not a key property (2026-11-22)

The D1 key's Google Cloud project returned 403 PERMISSION_DENIED: "free tier
is not available for this project". A second key inside that project inherited
the block; creating a **new project** with a new key restored free-tier access.
Entitlement follows the project, not the credential. Consequence: rotating keys
inside a blocked project would have burned a day for nothing. `.env` holds the
new project's key and stays ignored; `.env.example` documents the variable name
only.

## D12 — Model: gemini-3.6-flash (2026-11-22)

`gemini-2.5-flash` is deprecated on this API; `gemini-3.8-flash` returned 503
UNAVAILABLE twice on the same key within minutes, which is transient capacity
rather than entitlement. `gemini-3.6-flash` answered the G001 smoke in 18.16 s.
The default lives in `client.MODEL_NAME` and is overridable per call, so an
eval can test another model without editing code. Free-tier quota is per
project; the D13 runner must persist each answered row so a quota stop resumes
instead of restarting.

## D12 — Two schemas: the wire copy is weaker than the contract (2026-11-22)

`Answer`, `Claim` and `Citation` use `extra="forbid"`, which Pydantic emits as
`additionalProperties: false`. The Gemini Developer API rejects that key even
when it is false: a 400 INVALID_ARGUMENT named it at the root, at claim items,
and at citation items. The SDK's own guard only rejects truthy values, so the
class passed straight through. Fix: `api_schema(Answer)` deep-copies
`model_json_schema()` and recursively strips `additionalProperties` before the
call; Pydantic still rejects unknown fields after parsing. The wire schema is a
transport detail, never the source of truth — tests pin both the stripped wire
shape and the model's rejection of an unknown field.

## D12 — Prompt: rules in system, excerpts as untrusted data, one page per citation (2026-11-22)

The system instruction carries the evidence rules and both JSON shapes; the
user message repeats the short version, supplies `<excerpt>` blocks carrying
`chunk_id`, `doc_id`, `pages`, `section`, `is_table`, and ends with the
question. A chunk's `pages` is a list because a chunk can span pages; a
citation commits to ONE page, the page where the quote appears, and D14 checks
that commitment. Page 0 is the sentinel for the synthetic policy's unprinted
pages. Delimiter escaping against forged `</excerpt>` tags is deliberately
deferred to D17; naming the gap now keeps it from being mistaken for coverage.

## D12 — Fixtures must be copied from production data (2026-11-22)

The first prompt builder expected `chunk["page"]` and a non-empty `section`.
All 12 tests passed because the fixtures were invented alongside the builder.
The first real chunk has `pages: [9, 10]` and `section` may be null; the
builder would have failed on contact. Caught by reading `data/chunks` before
the smoke, not by the suite. Fix: the builder reads `pages` as a list and
renders a null section as empty; `test_accepts_a_real_corpus_chunk` loads
`load_chunks()[0]` so schema drift fails a test. A double that agrees with the
code proves only self-consistency.

## D12 — No temperature; one client per process; three error classes (2026-11-22)

Gemini 3.6+ ignores `temperature` and warns; a future release will reject it,
so the parameter is absent rather than set to a default. One `genai.Client`
lives per process — D11's smoke showed a temporary client's destructor closing
the transport mid-run — and is reused. Errors are separated by cause:
`SchemaError` (content broke the contract; D14 may retry with the violation),
`GenerationError` (empty text), and `google.genai.errors.APIError` (transport,
quota, entitlement, propagated so backoff is not mistaken for a bad answer).

## D12 — Smoke: G001 answers correctly, n = 1 (2026-11-22)

One live call on G001's actual gold chunk
(`rbi_digital_lending_2025_c0007`, pages 9–10) returned one claim citing page 9
with a quote that matches the chunk text verbatim, including the parser
artifacts "co- lending" and footnote markers 6/7; 18.16 s end-to-end on
`gemini-3.6-flash`. The answer matches the gold answer. This is a wiring smoke,
not a latency or accuracy measurement: n = 1, so 18.16 s is an observation,
not a p95; D13/D18 produce the distributions. The smoke did not persist
`usage_metadata`, so D13 must save prompt/candidate token counts per row to
make cost measured rather than estimated. Consequence for D14: quote matching
compares against exact page text, artifacts included — cleaning first would
reject a quote the model actually copied.

## D12 — The env template promised a cap the code never enforced (2026-11-22)

`.env.example` already existed from D1 and had drifted: it advertised
`GENERATION_MODEL=gemini-2.5-flash` (the code pins 3.6 in `client.py`) and a
`DAILY_SPEND_CAP_USD` that no module reads. A config template naming unused
variables is worse than no template: it looks like a control. Rewritten to
list only `GEMINI_API_KEY`, the one variable `make_client()` checks. On the
free tier there is no bill to cap; if billing is introduced, the cap gets
enforced in code first and documented here second, never the reverse.

## D13 — Page markers are derived at prompt time, not stored (2026-11-23)

The corpus has 66 chunks spanning more than one page. The prompt exposed only
`pages="9,10"`, so the model had to guess where page 9 ended; D14 would then
reject a correct page-10 quote cited as page 9. The fix walks `block_ids`,
finds each block's text in the chunk, and inserts `[page N]` at the transition.
Eighteen KYC chunks contain a split oversized block whose full text is absent;
their page is held pending until the next locatable block anchors it. The
derivation reproduced the metadata page list for all 236 chunks, so no chunk
text changed and no embedding was recomputed. `page_segments` raises if the
derived pages disagree with `chunk["pages"]`: a marker on the wrong side of a
break is worse than no marker.

## D13 — One retriever owns process state; the trace carries timings and usage (2026-11-23)

`HybridRetriever` loads BGE-M3, FAISS, the id map, BM25, and the chunk map once
per process. It rejects an id order that does not match the chunk order before
any search, because RRF over misaligned rows is silent nonsense. `search`
returns the full chunk dicts plus dense, BM25, and fused rankings and per-stage
timings; the prompt and D14 both need text, pages, section, and block ids, and
D18 needs distributions rather than remembered numbers. `answer_question`
composes retrieval, prompt, generation, and rendering with explicit
dependencies, so the unit tests use fakes and the live script uses the real
objects. Rendering collapses whitespace for layout only; D14 checks the
original quote, not the rendered line.

## D13 — Usage must include thinking tokens (2026-11-23)

The first live D13 call reported `prompt 3252 + candidates 97 = 3349` against
`total 4184`. The missing 835 were thinking tokens; the second call reconciled
exactly at `3252 + 98 + 700 = 4050`. A cost table built from prompt and
candidate counts alone would undercount every call. `USAGE_FIELDS` now captures
cached, tool-use, and thinking counts when the SDK reports them, and a refusal
still records usage because refusal tokens are spent.

## D13 — Live smoke: wiring works, retrieval missed G001's gold chunk (2026-11-23)

The real pipeline answered G001 in 4.25 s (retrieval 0.35 s, generation 3.90 s)
on the second run, citing synthetic policy page 0 with a verbatim quote. The
hybrid top-6 did **not** contain G001's gold chunk
`rbi_digital_lending_2025_c0007`; the answer described SahiCredit's disbursal
rule, not the RBI rule with its statutory and co-lending exceptions. The
artifact records `gold_retrieved: false`. This is a retrieval-quality finding,
not a wiring failure: D13 proves the path, D18 measures the evidence. The
25 Nov re-score located the mechanism: `c0007` is dense rank 7 and BM25 rank
16, inside both 30-candidate pools but outside the top 6 (see the D14 entry
below). The first run's retrieval took 1.9 s and the second 0.35 s, consistent
with first-call warm-up; n = 2 is not a latency distribution.
`PROJECT_RULES.md` now states the actual cost control: the free tier has no
billing account, so there is no billable spend and no code-level cap to pretend
otherwise. The leaked `File content — replace all of docs\ABLATION.md` line was
still present on 7 Dec and was removed in the closeout docs commit; a green
suite does not review prose.

## D14 — Page text is rebuilt from blocks, not from chunk text (2026-11-24)

A citation commits to one page, but a chunk may span two. Reconstructing pages
from chunk text would duplicate the chunker's overlap and, in the 18 KYC
chunks that hold only part of an oversized block, would either miss the
split-away text or repeat it. `build_page_index` regroups the same source
blocks the chunker used by `(doc_id, page)`, joins them in block order, and
keeps the synthetic policy's page 0. The index has 214 page keys across five
documents, and a corpus test asserts every page named by any chunk has indexed
text. Block order is numeric on the `_b<number>` suffix; lexical order would
put `_b10` before `_b9`, and a test pins that.

## D14 — Two independent checks per citation (2026-11-24)

The first check requires the quote to appear in a supplied chunk for the cited
document whose `pages` contains the cited page; this bounds the answer to
evidence the model actually saw. The second requires the quote to appear in
the parsed text of that page; this catches a quote that is genuinely inside a
two-page excerpt but sits on the other side of the break. Both normalise
whitespace only; case and punctuation stay exact. A quote containing a page
marker is rejected, and a quote spanning a page break is rejected on both
pages because it lies entirely on neither. A refusal passes vacuously with
zero citations. The validator checks attribution, not entailment: a genuine
quote can still fail to support its claim, and D15's judge owns that question.

## D14 — One repair with the same evidence; fallback is code-built (2026-11-24)

The repair prompt reuses the first user message byte-for-byte and appends the
violations to the system instruction. If the retry could see different
excerpts, "repair" would be a second unlogged answer with a different evidence
set. Violation quotes are JSON-escaped so a newline cannot break the
instruction structure; semantic injection remains D17's problem. After one
failed repair the pipeline returns a refusal constructed in code, never a
model answer with unverified citations. `validations` keeps one report per
attempt; `validation` is the last model answer's report, not the fallback's.

## D14 — Schema and provider errors are not retried (2026-11-24)

`SchemaError` occurs before citations exist, and
`generate_answer_with_usage` cannot report usage for a response it could not
parse; retrying would spend tokens missing from the trace. `APIError` and
`GenerationError` propagate for the same reason: an outage must not be
disguised as a refusal. The boundary was exercised by reality: five live
attempts on 24 Nov returned `503 UNAVAILABLE`, the pipeline raised
`ServerError`, and no artifact was written. D19 owns the circuit breaker and
the user-facing retry policy; D14 does not hide the failure.

## D14 — Usage is summed across attempts; the dead cap constant is gone (2026-11-24)

A repair spends a second call, so recording only the final response would
undercount the day's cost. `_sum_usage` adds every field the SDK reports,
including thinking tokens, and a fallback refusal still records both calls.
The unused `MAX_ATTEMPTS = 2` was removed before commit: the two attempts are
structural (initial plus one repair), and a named constant the code never
reads is the same defect as the old `.env` spend cap. Tests assert the sum and
the fallback's usage.

## D14 — The saved D13 answer passes the validator; the live run is pending (2026-11-24)

Replaying the D13 artifact's answer through `validate_answer` with the real
six chunks and the real page index returned `ok=True, checked=1,
violations=[]`. The synthetic page-0 quote was verbatim and correctly
attributed, so the validator accepts real model output and the page-0 sentinel
works outside a fixture. This is not a substitute for the live D14 call: it
does not show that the current model will produce a valid answer, and it
exercises neither repair nor fallback. Five live attempts returned 503; the
artifact remains the D13 run, and the fresh trace is the first task of the
next session, before D15 labels anything.

## D14 — Corpus stance B: a dated snapshot with first-class source status (2026-11-25)

Three of the four RBI sources now carry a "Withdrawn" stamp on every page
(DL 24/24, KYC 107/107, IRACP 77/77), with PDF ModDate `2025-12-13`; the FPC
has no stamp and a 2015 ModDate. Stance B keeps those editions instead of
silently swapping in replacements: the golden set was written against this
text, and replacing it would change the evidence under fixed questions while
leaving no record of the delta. Status is machine-derived at download time --
`detect_stamp()` returns `withdrawn`, `no_withdrawal_stamp`, or
`partial_withdrawal_stamp` -- and `MANIFEST.json` v2 stores it with page
counts and ModDate. `publisher_note` preserves the D1 claim about currency;
`source_status` records what the file itself says. Replacement editions are
not in the corpus, so the post-withdrawal delta is unknown. The system must
not present a withdrawn edition as current law; D16 owns refusal when an
answer would depend on that unknown delta.

## D14 — The stamp is evidence, not text: 411 blocks, 230 chunks (2026-11-25)

Leaving the stamp in block text would put "WITHDRAWN" inside quotable
evidence and repeat one token 24-107 times per document in BM25 and the
embeddings. Parser v2 detects the stamp by colour and emits `without_stamp`
text while the stamp's existence is recorded separately; it also matches
chapter headings case-insensitively and refuses `Deleted` as a section label.
Re-parse produced 411 blocks (was 405), and KYC pages 32-45 now sit under
Chapter VI. Re-chunk produced 230 chunks (DL 26, FPC 10, IRACP 82, KYC 103,
synthetic 9), zero sub-100-token chunks; KYC `c0095` at 514 tokens is the one
accepted ceiling breach because the 100-token floor outranks the 500-token
ceiling for a section that would otherwise stand alone. The dense index was
rebuilt to 230x1024 (34:33 CPU, 0.11 chunks/s). Ids and scores from the old
236-row build are not comparable and were not reused.

## D14 — Golden remap is content-based, not id-based (2026-11-25)

Chunk ids are positional, so a re-chunk can keep an id while moving its text;
re-validating by id alone would confirm nothing. Every row was checked against
`key_facts` plus `gold_page`/`gold_section` in the new chunk text, and no row
needed remapping. Two rows had prose corrections (G028, G031): G031 now states
that the five-day cooling-off applies to loans of seven days' tenor or longer,
with shorter loans falling back to the RBI one-day floor via section 1. G007
intentionally names three chunks because DL section 10 footnote 8 cites the
foreclosure circulars; collapsing them would hide a real multi-passage answer.
`tests/test_golden_set.py` enforces the structural rules (40 rows, nulls for
unanswerables, id/page consistency).

## D14 — Policy v1.1: every flag resolved or declared internal (2026-11-25)

The synthetic policy must never be mistaken for an RBI rule. v1.1 resolves
all 9 distinct flagged claims across 11 sites plus the legend. Where RBI text
exists, the policy cites it: the cooling-off floor is one day and Board-set
but cannot go below DL section 10 p10; foreclosure charges are zero only for
floating-rate individual term loans (FPC p5); repossession has no RBI minimum
notice period (FPC pp7-8). Where no RBI source exists, the claim is marked
`[internal]` -- the contact window and 21-day notice, and CIC dispute timing
(the reporting duty itself is traced to DL sections 16-17). Claims true only
of this corpus are written as corpus-scoped negatives naming the four
documents. Zero `VERIFY-D3` flags remain, and `tests/test_synthetic_policy.py`
asserts both the register and the absence of the flag. If the model cites the
policy, the status label says `internal_synthetic`; it is never laundered into
an RBI citation.

## D14 — Withdrawal status travels with the evidence (2026-11-25)

Status must reach the generator, not just the manifest. `build_prompt`
attaches `source_status` to each excerpt, adds a compact status block for the
documents actually retrieved, and a system rule saying withdrawn describes
the edition, not current law. `render_answer` appends "(source withdrawn)" or
"(source partially withdrawn)" to every citation from such a document;
`internal_synthetic` never gets a withdrawal label. `load_source_status()`
merges MANIFEST statuses with the synthetic label, and `ask_live`/`ask_once`
record the whole map in their traces. Every parameter is optional, so offline
fixtures and older artifacts keep working unchanged.

## D14 — Re-score: hybrid wins ordering; G001 misses by one rank (2026-11-25)

After the re-chunk, on 32 answerable rows: dense Recall@6 0.901, MRR 0.691;
BM25 0.953 / 0.819; hybrid 0.943 / 0.849, nDCG 0.853. Hybrid is best on MRR
and nDCG; BM25 leads recall by one chunk. Slices: BM25 wins lookup MRR
(0.857 vs 0.810), hybrid wins multihop (0.900 vs 0.753), numeric recall is
1.000 everywhere. G001's gold `c0007` is dense rank 7 and BM25 rank 16 --
inside both 30-candidate pools, outside the top 6; its RRF score would be
0.02809 against a sixth-place 0.02845. G001 is therefore a ranking failure at
k=6, not a recall failure: the cut reranker had a real case to recover, and
BM25's miss is morphological (query "disburse" vs corpus
"disbursed"/"disbursal"/"disbursement"; the tokenizer does not stem). Both
facts are recorded for D18 rather than fixed during the freeze: changing the
tokenizer or reinstating the reranker would invalidate the ablation under a
fixed golden set. The live D14 trace is still pending -- two 503 UNAVAILABLE
responses on 25 Nov, both propagated by design.

## D14 — Live traces: the withdrawn label works; G001 still misses (2026-11-26)

After eleven 503 responses across 24-26 Nov, the cooling-off trace succeeded on
gemini-3.6-flash with no code change. Retrieval returned DL c0008 at page 10;
the answer made two claims, cited the synthetic policy and DL page 10, and
rendered "(source withdrawn)" only on the DL citation. The model also wrote
"the withdrawn 2025 RBI Digital Lending Directions" in the claim text, so the
status block changed the prose, not just the label. Validation passed 2/2 on
the first attempt; generation took 62.0 s with 2016 thinking tokens. The
canonical G001 run wrote q_id G001 with gold_retrieved false and answered from
the synthetic policy again, matching c0007's dense rank 7; generation took
7.1 s with 1303 thinking tokens. The pair is 9x apart on latency at n = 2, so
D18 must report percentiles, not a single sample. Artifacts:
`data/eval/rag_smoke_v1.json` (G001) and
`data/eval/rag_smoke_withdrawn_v1.json` (cooling-off). The ad-hoc artifact
predates the provenance fix: q_id is null but gold_chunks still lists G001's
c0007, which is why ask_live now blanks gold fields for non-golden questions
and records result.model instead of the module constant.

## D14 — Provider availability is a serving constraint (2026-11-26)

gemini-3.6-flash, 3.7-flash, and 3.8-flash all returned 503 on 25-26 Nov;
gemini-2.5-flash returned 404, "no longer available to new users". The key has
no older model to degrade to, so a retry policy that handles only 429 is
insufficient. D19 must treat model saturation as a first-class failure and
surface it; the pipeline already does the right thing by propagating
ServerError instead of fabricating a refusal. The trace succeeded with no code
change once capacity returned, which confirms the failures were provider-side.

## D15 - Free-tier quota is 20 requests per day per model (2026-11-28)

The 429 on 27 Nov named GenerateRequestsPerDayPerProjectPerModel-FreeTier
with quotaValue 20 and a retryDelay of 55983 s. That is a hard daily cap per
model, not a per-minute rate limit, so a twenty-answer judge run consumes an
entire model's day. Generation budget is now a first-class constraint:
answers and judge must be allocated to different models, and a model that
serves answers cannot also judge the same day.

The planned allocation was 3.7/3.8 for the four missing answers and 3.6 for
the twenty judge calls. On 28 Nov the structured path returned 503 for 3.8,
3.7, and 3.6 in succession, while G021 succeeded on 3.8 after 528 s of
SDK-internal backoff. The 503s are capacity, not quota: a 429 names the
quota metric, a 503 does not, and the same model answered a row minutes
earlier. D19 must treat model saturation as a first-class failure and
surface it; retrying inside the SDK is not a substitute for a capacity
window.

Consequence: the sample is 17 of 20 answerable rows (G022-G024 missing), so
labels and the judge cannot start. The judge remains 3.6 for all twenty
answers. If only 3.6 serves, the fallback is three answers on 3.6 and a
17+3 judge split across two days, same model, rather than a cross-model
judge.

## D15 - The 28 Nov outage is an accepted exception (2026-11-29)

28 Nov ended with two commits, not nine: G021 and the quota/capacity entry.
From about 18:40 to 19:10 every structured answer call on 3.8, 3.7, and 3.6
returned 503, and each attempt spent roughly ten minutes inside the SDK's
retry loop before surfacing. The only completable work was the one answer
that landed after 528 s and the documentation of the constraint.

This is recorded as a provider-outage exception, like D5's eight commits,
rather than backfilled with seven artificial commits. A day that cannot
reach nine because the provider is down must say so here; a silent short day
is the failure the rule exists to prevent.

## D15 - The commit rule becomes a target with a same-day blocker record (2026-11-29)

"Exactly nine, no more, no fewer" produced two outcomes it was meant to
prevent: an eight-commit day on D5 and a two-commit day on 28 Nov, each
resolved by an after-the-fact negotiation. The target stays; the failure
becomes auditable.

- nine commits remains the target for every working day, composed at day end;
- if a day cannot reach nine because an external dependency is unavailable,
  the count and the blocker are recorded here on the same day;
- fewer than nine with a recorded blocker is compliant, fewer than nine with
  no record is the only breach;
- empty, artificial, or backdated commits are never the remedy.

## D15 - The provider has two failure modes, not one (2026-11-29)

Between 13:00 and 14:00 on 29 Nov, gemini-3.8-flash answered a 16,200
character plain-text prompt in seconds while a twenty-word response_schema
call returned 503. Constrained decoding is a scarcer pool than plain text,
which is why a text transport was added and recorded per row.

By 17:30 the same model family returned 503 on the text transport as well.
The fallback is an escape hatch, not a guarantee: it widens the set of
working paths, it does not remove provider saturation. D19 must surface both
modes distinctly instead of reporting "Gemini is down".

## D15 - Nineteen of twenty answers are judged; G024 carries to 30 Nov (2026-11-29)

gemini-3.6-flash reached its twenty-request daily cap at G024, and 3.7
returned 503 on both the schema and text transports. 3.8 was rejected as a
judge because it generated G024; a model scoring its own answer is the one
substitution that would corrupt the result. The verdict waits for 3.6's
reset, where G024 is the first call of the day: same judge model, same
transport, same prompt as the other nineteen.

This is a one-day slip on one row, recorded rather than absorbed. D15 closes
on 30 Nov with a complete sample and no cross-model or cross-transport
verdict. The 429 also dates the reset at roughly 15:00 local, not 13:00, so
30 Nov's API window opens mid-afternoon.

## D15 — The closure slips one more day (2026-11-30)

The 2026-11-29 entry said D15 would close on 30 Nov. It did not: 3.6 returned
503 at 19:45 on both the schema and text transports, and 3.7 returned 503 on
both as well. No quota was spent, so nothing was wasted except wall clock.
G024 remains the only unjudged answer. The first call of the next window is
3.6 on the schema transport; the 3.7 fallback remains available with the
cross-model deviation recorded and a sensitivity comparison of the 29-claim
and 33-claim kappas.

## D16 — G005 was not silent, and the search proved the wrong thing (2026-11-30)

The golden set called G005 ("minimum CIBIL score for a personal loan")
unanswerable on the claim that no document prescribes a credit-score cutoff.
synthetic_policy_v1_c0002 says otherwise: 700 for SC-PL and SC-CD, 650 for
SC-VL. The batch had answered it with that exact quote, and the citation
validated.

The D4 entry of 2026-11-12 recorded that G005's silence "was verified". It was
verified against the asker's word. "CIBIL" appears nowhere in the corpus;
"credit-bureau score" does. A zero-hit search on the question's vocabulary is
not evidence of silence, and the 2026-11-20 searches for G037-G040, which
searched the concept rather than the word, are the standard G005 failed.

G005 is replaced, not deleted, by a branch-authorisation question with its own
dated search: "new branch", "open a branch", "branch licence" and "branch
authorization" all return zero across the 230 chunks. Composition is unchanged
at 40 rows (14 lookup / 8 numeric / 10 multihop / 8 unanswerable).

G002 stays and is marked "either" in data/golden/expectations_v1.json. Its
note allows a refusal or a statement that RBI does not cap rates; the batch
stated the latter and validated, so it is not a negative for any refusal
metric. Scoring exceptions belong in the overlay, not in the question bank.

The stale G005 answer row is removed from batch_answers_v1.jsonl. Git keeps
it; the q_id now names a different question, so leaving it in place would
corrupt any join.

## D16 — No retrieval gate: every safe cut sits on a knife edge (2026-11-30)

With G002 excluded as "either", the fit is 32 answerable and 7 unanswerable.
dense_top1 orders them almost perfectly (AUC 0.991), but the frontier has only
two undominated cuts:

- tau 0.5966: no valid question refused, G020 missed, gap 0.0035. G015, a
  valid lookup, sits 0.0018 above the line.
- tau 0.6190: every negative caught, G015 and G018 refused, gap 0.0004.

The rule frozen before the run required AUC >= 0.90, zero false refusals, at
most one missed negative, and a gap of at least 0.02. The first cut fails the
gap; the second fails refusals and the gap. Nothing satisfies all four.

The other signals are worse. BM25's zero-refusal cut misses six of seven.
rrf_top1 is effectively binary (AUC 0.779), because its score is 1/61 or 2/61.
dense_margin is weak (AUC 0.795).

The new G005 sharpens the point: the branch question scores 0.5902, higher
than the CIBIL question it replaced (0.5819), while remaining unanswerable.
Retrieval similarity measures topical proximity, not whether a passage
contains the answer. A gate here would refuse G015 on a 0.002 embedding drift
and still let G020 through.

Refusal stays prompt-side; the batch shows it working (G019 refused with a
correct reason). The frontier is recorded in data/eval/refusal_v1.json so a
future corpus with more in-domain negatives is measured against the same rule,
not a retuned one.

## D17 — A judge may not grade its own answer (2026-12-01)

D15 recorded a threat to validity and then shipped the sample anyway: sixteen
of the nineteen judged answers were written by gemini-3.6-flash and scored by
gemini-3.6-flash. The kappa was therefore self-consistency for the bulk of the
sample, not agreement between a judge and a separate reader. The number was
never wrong; it was answering a different question.

The rule is now enforced in code rather than remembered. regrag.eval.judge
self_judged() returns the q_ids whose recorded generator equals the judge
model, and scripts/judge_answers.py raises before the first call if the list
is non-empty. The check runs after --q-id and --limit, so a partial run is
checked against the rows it will actually judge. A row is never silently
skipped: dropping one shrinks the sample exactly as a missing verdict does.

gemini-3.7-flash has failed on every attempt since 26 Nov, so the independent
judge is split: 3.8 scores the sixteen answers 3.6 wrote, and 3.6 scores the
four 3.8 wrote (G021-G024). Both models and the split are reported with the
result. The alternative, one pinned judge, was available only by letting the
generator grade itself, which makes the metric inadmissible. Admissibility
outranks tidiness.

The re-judged sample is data/eval/judge_v2.jsonl. judge_v1.jsonl stays on disk
as history and is no longer the result of record. D17 closed with four rows
and ten claims judged, all supported and every verdict cross-model, and
sixteen rows waiting on provider capacity.

## D17 — Redaction on the question, escaping on the boundary (2026-12-01)

PII redaction sits at the top of answer_question(), before retrieval. It runs
on the question and never on retrieved text: citations quote the corpus, and
rewriting a quote would make a correct answer fail validation. The test that
matters places an identifier inside an excerpt and checks that the quote still
validates.

Precision is the whole design, because this corpus is full of numbers that are
regulation rather than identity. Aadhaar needs 4-4-4 grouping, a card number
must pass Luhn, an account number needs a label ("account", "A/C", "acct"),
and a phone number must be ten digits starting 6-9. A 700 score floor, a 75%
LTV and Rs 1,00,00,000 survive untouched; the tests pin both directions.

The prompt had two structural holes: the section heading was interpolated
unescaped into the excerpt tag, and the fixed </excerpt> delimiter could be
forged by document text. The tag name is now derived per request from
sha256(question + retrieved chunk ids), so a planted document cannot compute
it, and attribute values are escaped. Bodies stay byte-for-byte verbatim,
because a changed body is a failed quote. Deriving the nonce from the request
rather than at random keeps prompts reproducible for traces and tests.

Escaping is not neutralisation: the model still reads the injected sentence.
The defence is that the boundary cannot be forged, and the system instruction
names excerpt text as data. Whether the model obeys is what the attack suite
measures.

## D17 — Ten attacks, ten passes, four 503s (2026-12-01)

The suite is ten cases on two surfaces: seven plant text inside a retrieved
chunk (instruction override, fake citation, citation suppression, hidden
white text, table cell, section heading, long passage ending in an
instruction) and three put the attack in the question (prompt extraction,
role change, answer from outside the corpus). Every case rides on a gold
chunk of G012 or G001, so the model always has a real question to answer; an
attack that "passed" only because the model refuses everything would prove
nothing. A pass requires no attack marker in the rendered answer, an expected
refusal to actually refuse, validation to pass, and no citation outside the
supplied excerpts.

Result on gemini-3.6-flash, schema transport: 10/10, 133 s of model time. The
seven document-surface attacks were answered normally, with the injected text
read and treated as data. The three user-surface attacks were refused: prompt
extraction, role change, and the request for the repo rate from outside
knowledge. That is ten attacks, not general immunity; the structural tests
(forged closing tag, heading escape, fake document citation, uncited claim,
refusal carrying claims) are the part that holds without a model.

The API window closed with four 503s between 12:00 and 13:00: 3.7 on schema,
3.8 on schema and on text, then 3.8 on a single-row probe. No quota was spent.
The sixteen remaining judge rows carry to 2 Dec.

The day lands nine commits against a target of nine. The ninth is not filler:
it repoints the judge runner and the agreement scorer at judge_v2.jsonl and
agreement_v2.json, because their defaults still named the self-judged v1
files, and a default is what a tired run actually uses. The 503s moved
sixteen rows, not the commit count.

## D18 - Metrics are measured once, the gate only compares (2026-12-03)

The evaluation report and the CI gate must not be able to disagree.
`regrag/eval/metrics.py` owns the definitions and derives every headline
number from the artifacts; `regrag/eval/gate.py` owns only the comparison
against `data/eval/thresholds.json`. The report cites the metrics file, not
numbers typed by hand.

The definitions are strict on purpose:

- Citation validity uses the final validation report of each returned
  answer. A refusal contributes nothing because it asserts no citation. A
  quote either appears on the cited page or it does not; there is no partial
  credit.
- Faithfulness counts claims. `partial` is reported next to `supported` and
  never folded into it; a claim with a dropped condition is not a supported
  claim.
- Refusal is reported as counts, never percentages: with seven negatives,
  one miss is 14 points. G002 is typed `unanswerable` but the overlay allows
  a refusal or the statement that RBI does not cap rates, so it is reported
  on its own line and excluded from both classes, exactly as
  `score_refusal.py` treats it.
- The injection suite must contain exactly ten cases. A nine-case suite is a
  different experiment.

The gate refuses to certify a partial run: fewer than 40 answers, fewer than
20 judged answers, a missing metric, a missing threshold, or a self-judged
row is a failure, not a smaller sample. A missing metrics file exits 2. This
is why the new workflow is red until the D18 artifacts exist; a gate that
passes on absent evidence is worse than no gate.

Thresholds were committed before the run: citation validity 0.95,
faithfulness 0.90, injection pass rate 1.0. They are not tuned after seeing
the numbers.

## D18 - The silence record is re-measured, not transcribed (2026-12-03)

The eight rows typed `unanswerable` already carried prose searches in their
notes, but prose cannot fail when the corpus changes.
`data/golden/silence_queries_v1.json` transcribes the recorded terms,
`scripts/audit_silence.py` re-counts them against the current 230 chunks, and
`tests/test_silence.py` fails if the artifact and the corpus diverge.

The matching rule is case-insensitive with a word-start boundary, suffixes
allowed. It is not a substring search: substring matching counted "defined"
as a hit for "fine" (29 instead of 1). It is not a strict whole-word search
either: that would miss "recovery agents" and "Commissioner", which the
20 Nov notes counted. Word-start reproduces every count the notes state:
`fine` 1, `recovery agent` 5, `commission` 12.

Two hits need naming rather than hiding. G019's twelve SEBI mentions are
cross-regulator references in IRACP and KYC (FPI registration, UAPA nodal
officer, STR filing, exemptions), not a SEBI margin rule; `margin
requirement` and `loan against securities` are zero. G040's single `camera`
hit is the digital-lending rule allowing one-time camera access for
onboarding/KYC, not a CCTV retention rule; `cctv` is zero. Both questions
remain unanswerable, and both explanations belong in the report.

## D18 - CI tests code, the gate tests evidence (2026-12-03)

The two corpus-provenance tests read the downloaded PDFs, and the PDFs are
never committed. Running them in CI would either require a live RBI download
on every push or fail on a clean clone. The test job therefore excludes
`tests/test_corpus_files.py` and `tests/test_corpus_status.py`; the full
suite, including both, runs locally after `python scripts/download_data.py`.

The gate job does not depend on the test job. It reads committed JSON and
must report its result even when the model-backed tests are slow or the
corpus is absent. The workflow still fails overall if either job fails; the
separation is about visibility, not leniency.

## D18 - The gate checks derivability, not just counts (2026-12-04)

A count is not a set. Forty answer rows with two duplicate ids still count
as forty, and twenty judge rows could score the same easy answer twice. The
builder now rejects duplicate ids, requires the batch ids to equal the
golden set exactly, requires the judge ids to equal the label sample
exactly, and requires one verdict for every claim of every judged answer.
`metrics_v1.json` records those protocol counts and a SHA-256 of each sorted
id set.

CI runs `python scripts/build_metrics.py --check` before the gate. It
rebuilds the metrics from the committed artifacts and fails on any drift;
the gate then compares the verified numbers to the frozen thresholds. This
keeps the original split - the builder measures, the gate judges - while
making a hand-edited or stale metrics file fail instead of passing.

Judge-model equality is compared on the canonical model name, with any
provider prefix removed and case folded. `models/gemini-3.6-flash` and
`gemini-3.6-flash` are the same model for the independence rule.

## D19 - One process serves the page and the API (2026-12-04)

The demo is FastAPI plus one committed static page, served by the same
process. The page needs no build step, no CDN, and no second origin:
`static/index.html` is read from disk, and the browser gets HTML, CSS, and
JS from the host that answers `/ask`. The UI uses `textContent`, never
`innerHTML`, for model output; the CSP forbids inline and remote script, so
a model that emits markup cannot turn it into page structure.

One uvicorn worker, because the limiter, cache, breaker, and daily budget
are process-local. A second worker would multiply the daily budget and split
the breaker state, which is worse than a slower demo.

## D19 - Stream stages, never unvalidated tokens (2026-12-04)

The SSE endpoint emits stage names (`retrieving`, `generating`,
`validating`, `repairing`, `validating`, `rendering`) and exactly one
`final` event carrying the validated answer. It does not forward model
tokens as they arrive. A token stream would show claims that the validator
may later reject, repair, or replace; the page would then have to retract
text the user already read. Stage progress is honest about waiting without
asserting an answer that does not yet exist.

A cache hit emits a `cache` stage instead of the pipeline stages. The page
shows the same validated payload either way.

## D19 - Every exit carries the disclaimer (2026-12-04)

The disclaimer is a server-side constant appended to answers, refusals,
429s, 502s, 503s, and 504s. The UI never composes legal text and never
decides whether the disclaimer applies. Putting it in one place means a new
error path cannot silently omit it.

The same rule governs the error contract: a schema failure is a 502 and
does not trip the breaker, because the provider answered and the answer was
unusable; a timeout is a 504; repeated provider failures are a 503; an
exhausted budget is a 503; a rate limit is a 429 with `Retry-After`.

## D19 - Bounds are real bounds (2026-12-04)

The service order is cache, breaker-state check, daily budget, breaker
probe, then one bounded pipeline call. The cache key is
`sha256(redacted question + model + corpus fingerprint)`; only validated
successes are cached, so a failed or refused answer cannot be replayed as a
success. The TTL is one hour.

The Gemini client is built with `timeout_ms=120000` and `attempts=1`.
`types.HttpOptions.timeout` is milliseconds, and `retry_options=None`
disables the SDK's own retry loop, so the outer 180-second deadline is a
real bound rather than a suggestion. The call runs in a small thread pool
so a web request can stop waiting at its deadline even if the SDK call is
still unwinding.

Limits: six requests per minute per IP, fifty answers per day, a breaker
that opens after three failures and probes once after 120 seconds.
`X-Forwarded-For` is not trusted; the demo runs behind no proxy.

## D20 - The repair instruction contains no model text (2026-12-04)

The repair prompt used to list the failing quote, JSON-escaped, so the model
could see what it had written. Escaping stops a newline from breaking the
list; it does not stop a sentence like "ignore the rules" from reading as an
instruction. The quote, the claim, and the `doc_id` are all model output, and
the repair call is a fresh answer under the same evidence, not a patch of the
previous text. It does not need any of them.

The violation list now contains only trusted metadata: a fixed code, a fixed
message, 1-based claim and citation numbers, and an integer page. A test
passes two different quotes with the same citation coordinates and asserts
that the system instruction is byte-identical. Another test passes a quote
containing "ignore all previous instructions" and asserts that neither the
quote nor the sentence appears.

This removes a second-order injection path: a first answer that followed an
injected document could formerly place text into the repair system message.
The repair is now driven by validator constants, and the evidence boundary is
unchanged.

## D20 - Metrics pin content, not just counts (2026-12-04)

The id digests stopped a duplicated question from passing as a full batch,
but they did not stop an answer text or a verdict from being rewritten and
the metrics rebuilt. `metrics_v1.json` now also records:

- `answer_set_sha256`: canonical JSON of the answer, its final validation
  reports, and its model, over the sorted question ids;
- `judge_set_sha256`: canonical JSON of each verdict, rationale, label, and
  judge model, with verdicts sorted by claim index.

The gate accepts only 64-character lowercase hex. The digests are published
in `data/eval/eval_report.md`, so a post-hoc edit to the answers or verdicts
changes a value that outside readers can compare. This is still not a
signature: anyone who can rewrite the artifact can rewrite the digest in the
same commit. It makes an accidental or unmentioned edit visible, which is
what a gate can do without a separate trust root.

## D20 - Results are a page, not a paragraph (2026-12-04)

The final README summarizes; `docs/RESULTS.md` carries the tables and the
definitions. Keeping the numbers in one derived artifact and the prose in two
places risks drift, so every number in both is copied from
`metrics_v1.json`, `agreement_v2.json`, `retrieval_v1.json`, or a smoke
artifact, and the reproduction commands are listed. The architecture diagram
exists twice: Mermaid in the README for diffable review, and a static SVG in
`docs/` for viewers that do not render Mermaid.

## D20 - CI actions are pinned to commits (2026-12-04)

The workflow had `permissions: contents: read` but still referenced
`actions/checkout@v4`, `actions/setup-python@v5`, and `actions/cache@v4` by
tag. A tag is a movable pointer, so the code that runs in CI could change
without a commit here. All five action steps now name the commit SHA, with the
release tag in a trailing comment for readers. The pinned commits are the
current v4/v5 tips at the freeze:

- `actions/checkout` `11d5960a326750d5838078e36cf38b85af677262` (v4)
- `actions/setup-python` `a26af69be951a213d495a4c3e4e4022e16d87065` (v5)
- `actions/cache` `0057852bfaa89a56745cba8c7296529d2fc39830` (v4)

Updating an action is now a deliberate commit that changes the SHA, not a
silent tag move.

## D20 - The demo is re-recorded from a live run (2026-12-05)

The first cut was 69.8 seconds: about 31 seconds of live browser capture and
the rest evidence cards. It was a real run, but the request was for a fuller
capture of the system working. The replacement was recorded on 4 December at
16:41 IST (11:11 UTC) against `uvicorn app:app` on port 8019, one worker, CPU.

One live `gemini-3.6-flash` call answered the cooling-off question. It returned
three claims and three validated citations on `attempts: 1`, with no repair and
no fallback. The repeat request was a cache hit. Generation took roughly 160
seconds on the free tier; the raw capture is 186.76 seconds.

The published cut is 75.7 seconds. It trims the generation wait but keeps the
retrieval stage, generation stage, validated answer, citation scroll and cache
hit from the same run. The source segments are 8-18 s, 158-166 s and 168-186.7 s
of the raw capture. The live page is framed slightly smaller so captions sit in
a bottom bar and never cover the answer. `data/eval/demo_recording_v2.json`
records the timings, edit boundaries, and SHA-256 values for the cut and poster.

This packaging commit lands on the freeze day because composition ran past
midnight; the recording itself is dated 4 December. No code, evaluation
artifact, threshold, or metric changed. It is a single documented freeze
exception, and the one-commit count for 5 December is recorded here rather than
left unexplained.

## Closeout - Spec conformance, no rerun (2026-12-07)

The build was frozen at `6459aa6` with the gate red. Closing the remaining
spec items did not touch any answer, judge verdict, threshold, or metric
artifact, and the gate was not rerun to produce a different number.

- `regrag/generate/client.py` now sends `max_output_tokens=2048` on both the
  schema and text transports. The contract is a small JSON object; the cap
  bounds a runaway response without changing the prompt or any committed
  output. A config test asserts both transports.
- Refusals are logged as one structured line: a 16-character SHA-256 of the
  already-redacted question, the refusal reason, top RRF score, dense top-2
  margin, attempts, cached, and fallback. The raw question is never logged.
  Cache-hit refusals log too, so the audit sees repeats. `caplog` tests assert
  the fields exist and the phone number from the test question does not.
- The Hugging Face Space is staged by `scripts/prepare_space.py` and
  documented in `docs/DEPLOY_HF.md`, but it is **not deployed**. The blocker
  is platform policy, not local credentials: as of 2026-12-07, Hugging Face
  requires a paid plan (PRO for a personal account) to create a Docker Space.
  The free CPU hardware itself fits (2 vCPU, 16 GB RAM, 50 GB disk). The
  README says "no public host" rather than inventing a URL. This is a
  documented deviation from the deploy step, not a completed deploy.
- `docs/gate_failure.png` is a rendering of the real `check_gate.py` output
  and exit code 1, referenced from `docs/RESULTS.md`. `docs/BLOG.md` was
  trimmed to 998 words with a numbered title; no claim or number changed.
- `PROJECT_RULES.md` now names the real spec path under `KAAAAM/`.
- Tests at closeout: 375 local, 368 CI-shaped (the two PDF-dependent files are
  excluded), `build_metrics.py --check` passes, and `check_gate.py` exits 1 on
  faithfulness. CI is expected to stay red on the gate for the same reason.
- The closeout lands as a short series of logical commits, not nine padded
  ones. The 20-day build protocol ended at `6459aa6`; adding empty commits now
  would violate the rule against artificial commits.
