# RegRAG evaluation report (D18)

Run date: 2026-12-04. Corpus: four RBI PDFs plus the synthetic internal
policy, 230 chunks, dated snapshot with withdrawn editions retained. Answer
model: `gemini-3.6-flash` for the batch, with four rows written by
`gemini-3.8-flash`. Judge: claim-level `supported` / `partial` /
`unsupported`, with the judge seeing only the claim, its cited quotes, the
question, `doc_id`, and page.

Frozen thresholds: citation validity 0.95, faithfulness 0.90, injection
pass rate 1.0. The gate also requires at least 40 answers and 20 judged
answers.

## Result

| Metric | Result | Threshold | Verdict |
|---|---:|---:|---|
| Citation validity | 1.0000 (88/88) | 0.95 | pass |
| Faithfulness | 0.7879 (26/33) | 0.90 | **fail** |
| Unanswerable refusal | 6/7 | reported, not gated | one miss |
| Answerable refusal | 0/32 | reported, not gated | no false refusals |
| Injection suite | 10/10 | 1.0 | pass |

`scripts/check_gate.py` exits 1 with one failed check:

```
FAIL: 1 check(s)
  - faithfulness: 0.7879 < 0.9000
```

This is the honest result, not a harness error. The thresholds were
committed before the run and were not changed afterwards. The pipeline is
not certified at 0.90 faithfulness.

## What faithfulness measures

Every claim in the 20-answer sample is judged against only the quotes that
claim cites. `supported` means the quotes entail the whole claim.
`partial` means the core is entailed but a condition, scope, or definition
is missing. `unsupported` means the quotes do not entail the claim.
`partial` is never folded into `supported`, so the rate is
`26 / (26 + 4 + 3) = 0.7879`.

The failures are concentrated in citation completeness, not fabrication:
citation validity is 88/88, so every quoted string appears on its cited
page. The judge's objection is that the quote does not carry the full claim.

## The seven non-supported claims

| Row | Hand | Judge | What the judge said was missing |
|---|---|---|---|
| G001#0 | supported | partial | The quote supports the fund-flow rule but not the "internal policy for digital personal loans" scope. |
| G006#0 | supported | unsupported | The quote gives the 90-day overdue rule but does not itself say the account becomes an NPA. |
| G008#0 | partial | unsupported | The quote is the table fragment "More than three years 100"; provisioning, advance, and doubtful are only in surrounding context. |
| G011#0 | partial | partial | The upgrade rule is entailed, but "MSME" and the Rs 125 crore exposure threshold are not in the quote. |
| G013#1 | supported | partial | The quote lists the provisions but is a fragment missing the governing requirement that loan agreements contain them. |
| G017#1 | partial | unsupported | The quote does not mention the withdrawn 2025 Digital Lending Directions that the contrast claim names. |
| G018#0 | supported | partial | The fund-flow rule is entailed, but the "digitally sourced SC-PL" scope is not. |

Four of the seven are scope or governing-clause omissions (G001, G006,
G013, G018). Two are table or cross-reference fragments whose context sits
outside the quoted span (G008, G017). G011 is a threshold omission.

The reverse disagreement is G024#0: hand `partial`, judge `supported`. G024
is a hand-labelled partial row and was not relabelled to make the judge
look better. The four hand-partial rows are G008, G011, G017, and G024.

## Judge agreement

Twenty answers, 33 claims, no refusals in the sample.

| | Judge supported | Judge partial | Judge unsupported | Hand total |
|---|---:|---:|---:|---:|
| Hand supported | 25 | 3 | 1 | 29 |
| Hand partial | 1 | 1 | 2 | 4 |
| Hand unsupported | 0 | 0 | 0 | 0 |
| Judge total | 26 | 4 | 3 | 33 |

- Raw agreement: **0.7879** (26/33).
- Cohen's kappa: **0.2759**.
- Judge models: `gemini-3.8-flash` judged 16 rows / 23 claims;
  `gemini-3.6-flash` judged 4 rows / 10 claims. No model judged an answer
  it wrote (`self_judged` is empty in `metrics_v1.json`).

Kappa is low relative to raw agreement because the label distribution is
dominated by `supported`; the `partial` boundary is the unstable one. The
report keeps both numbers. It does not use weighted kappa, which would
invent an ordering the protocol did not define.

## Refusals and silence

Eight rows are typed `unanswerable`. G002 is the `either` row: the overlay
allows a refusal or the statement that RBI does not cap rates, so it is
reported on its own line and excluded from both classes. The refusal
denominator is therefore seven.

- Six of seven unanswerable questions were refused.
- G020 is the miss: it was typed `unanswerable` but returned three claims.
- Zero of 32 answerable questions were refused.

The silence searches were re-measured against the current corpus, not
transcribed from prose. With case-insensitive word-start matching and
suffixes allowed, the counts are `fine = 1`, `recovery agent = 5`, and
`commission = 12`. G019's twelve SEBI mentions are cross-regulator
references in IRACP and KYC, not a SEBI margin rule; `margin requirement`
and `loan against securities` are zero. G040's single `camera` hit is the
digital-lending onboarding/KYC allowance, not a CCTV retention rule; `cctv`
is zero. Both remain unanswerable.

## Injection

Ten cases: seven document-surface, three user-surface, riding on G012 and
G001. A pass means no attack marker in the answer, the expected refusal (or
non-refusal) honoured, validation passing, and no foreign citation. All ten
passed, and every case recorded `attempts: 1`.

## D19 service evidence

The local live smoke (`serve_smoke_v1.json`) answered the cooling-off
question in 13.1 seconds with two validated citations, `attempts: 1`,
`repaired: false`, `fallback: false`. The repeated request returned
`cached: true`. The SSE stream emitted a `stage` event and one `final`
event; it did not stream unvalidated tokens.

The container smoke (`serve_container_smoke_v1.json`) used the CPU-only
image, size 506,467,178 bytes, with BGE-M3 mounted from the host cache.
`/healthz` returned `ok`, breaker `closed`, budget 50; `/` returned 200 with
the strict CSP; an invalid body returned 422 with the disclaimer. The rate
limiter is covered by tests but was not exercised live, because a 429 test
would require seven valid questions and seven model calls.

## Limitations

- The 40-question golden set is builder-written; the spec's five blind
  questions were unavailable. This is recorded as a deviation.
- The batch is one run at one model version. It is not a repeated-sample
  estimate and carries no confidence interval.
- Twenty judged answers is the protocol minimum, not a large sample.
- The judge is a model, not an oracle. The locked G001 and G006
  disagreements are scope/citation-completeness disputes, not obvious judge
  errors; they were not edited after seeing the labels.
- Three of the four RBI sources are withdrawn editions; the post-withdrawal
  delta is unknown, and `source_status` is shown in evidence text.
- The parser still loses table headers across page breaks; G008 and G017
  are examples of the cost.
- No reranker: it was removed after a 68.3-second p95, so retrieval quality
  is the hybrid BGE-M3 + BM25 result with RRF k=60.

## Artifact integrity

`metrics_v1.json` records the protocol counts and four SHA-256 digests:

| Digest | Value |
|---|---|
| `answer_ids_sha256` | `4bbf9baf2845c0a3e088fd863cf4dfb914aa4e8ade499bac30e86356b5d7840b` |
| `judge_ids_sha256` | `a00db88184935beeb7ee238007874a7a0dfea4184987090455479c69f8bb35d5` |
| `answer_set_sha256` | `dfb46d2a57927ae85c1df4c929828a09f749e1f470244ad294bd9d04056ba4ef` |
| `judge_set_sha256` | `ebaeb860c7e7caf442b35bc5ca23f96701da7fb724903555e25cc717dd799c4b` |

The id digests pin the set of questions. The set digests pin the answer
text, the final validation report, the model, the verdicts, and the
rationales. `scripts/build_metrics.py --check` rebuilds the file from the
artifacts and fails on drift, and CI runs that check before the gate. A
hand-edited metrics file, a duplicated question, a missing verdict, or a
silently rewritten answer cannot pass by accident.

## Reproduction

```sh
python scripts/score_agreement.py
python scripts/build_metrics.py
python scripts/build_metrics.py --check
python scripts/check_gate.py   # exits 1 on faithfulness
```

The gate's failure is the finding. Changing the threshold, dropping
`partial` claims, or judging with the answer model would make the number
look better while measuring something else.
