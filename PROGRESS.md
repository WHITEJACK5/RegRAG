# Build Progress — RegRAG (9 Nov → 6 Dec 2026)

Deliverable focus comes straight from the spec's §9 build order. Dates glide
with sessions; the window end (Sun 6 Dec) does not.

| Day | Focus (ramayana) | Status |
| --- | --- | --- |
| D1 · Mon 9 Nov | repo+venv · spend cap · downloader+checksums · corpus chosen & verified | ✅ DONE |
| D2 · Tue 10 Nov | synthetic internal policy drafted + corpus-contract tests | ✅ DONE |
| D3–D4 · Wed–Thu 11–12 Nov | parser with page/section/effective-date metadata; 20-chunk hand-check per document ,parser v2, 405 blocks, 15 tests |✅DONE✅DONE|
| D5 · Fri 13 Nov | table extraction to markdown with page provenance (time-box ~6 h) |✅DONE  |
| D6 · Mon 16 Nov | chunker + automated chunk checks (no <100-token chunks; no split numbered clause) | ✅ DONE (236 chunks, 43 tests) |
| D7 · Tue 17 Nov | dense index (BGE-M3); measure embedding time | ✅ DONE (236×1024; 42:43 CPU; 0.09 chunks/s) |
| D8 · Wed 18 Nov | BM25 over the same chunk ids; RRF fusion | ✅ DONE (54 tests; fused demo verified) |
| D9 · Thu 19 Nov | `evalkit`: Recall@k, MRR, nDCG@k, bootstrap CI, with tests | ✅ DONE (63 tests) |
| D10 · Fri 20 Nov | golden set to 40 questions; retrieval scoring; first ablation rows | ✅ DONE (40: 14/10/8/8; dense/BM25/hybrid scored; 69 tests) |
| D11 · Sat 21 Nov | cross-encoder reranker; measure CPU latency; keep-or-remove decision | ✅ DONE (78 tests; p95 68.3 s; removed) |
| D12 · Sun 22 Nov | generation JSON contract · instruction hierarchy · live one-question smoke | ✅ DONE (115 tests; G001 18.16 s, n=1) |
| D13 · Mon 23 Nov | wire retrieval → prompt → generation; render citations and refusals | ✅ DONE (151 tests; live smoke 4.25 s, n=2; G001 gold chunk not retrieved) |
| D14 · Tue 24 – Thu 26 Nov | citation validator; one retry; fallback to refusal; corpus status v2, re-parse/re-chunk, policy v1.1, re-score; live traces | ✅ DONE (210 tests; 411 blocks / 230 chunks; cooling-off 62.0 s with withdrawn label; G001 7.1 s, gold still rank 7) |
| D15 · Fri 27 Nov | judge rubric; hand-label 20 answers; judge agreement reported | ✅ DONE (20/20 judged; independent split; agreement v2; kappa 0.2759) |
| D16 · Mon 30 Nov | refusal threshold tuned on the unanswerable set | ✅ DONE (measured, no gate; G005 audit fix) |
| D17 · Tue 1 Dec | PII redaction; 10-attack injection suite | ✅ DONE (10/10 live; judge independence enforced) |
| D18 · Wed 2 Dec | full evaluation run; `eval_report.md`; CI gate; break it once on purpose | ✅ DONE (40 answers, 20 judged; citation 1.0; faithfulness 0.7879 → **gate RED**) |
| D19 · Thu 3 Dec | deploy; streaming UI; disclaimer; request caps + per-IP rate limit | ✅ DONE (FastAPI + static page; SSE stages; guards; CPU image; smoke evidence) |
| D20 · Fri 4 – Sun 6 Dec | README (full skeleton), architecture diagram, blog post, demo video; freeze Sat | ✅ DONE (README, RESULTS, ARCHITECTURE + SVG, BLOG, DEMO_SCRIPT, demo.mp4) |

**D14 closed (Thu 26 Nov):** all 12 `VERIFY-D3` flags are resolved or marked
`[internal]` in policy v1.1; the synthetic chunks were rebuilt; KYC
`c0029`–`c0042` now sit under Chapter VI; regression tests were added; the
corpus, dense index, and retrieval scores were regenerated. The live trace
landed after the provider outage and wrote both artifacts. This was
prerequisite work, not a new day.

**Final status (Fri 4 Dec 2026):** the build is complete for the window.
The evaluation gate passes citation validity (1.0000), injection (10/10),
and completeness (40 answers, 20 judged), and fails faithfulness
(0.7879 < 0.90). The failure is reported in the README, `docs/RESULTS.md`,
and `data/eval/eval_report.md`; the thresholds were not changed. Serving
evidence is in the two smoke artifacts; the full suite is green at 373
tests locally and 366 in the CI-shaped run without PDFs.

