# RegRAG

Citation-grounded question answering over Indian retail-lending regulation
(RBI Master Directions / circulars) and a synthetic internal lending policy.

**Claim:** every non-refusal answer is checked by code before it is returned.
Each citation must name a supplied document and a page covered by a supplied
excerpt, and its quote must appear verbatim (after whitespace normalisation)
in the parsed text of that page. A failed check triggers one repair with the
same evidence; a second failure returns a refusal. The validator is
unit-tested and accepted the saved D13 answer offline; the fresh D14 live call
is pending provider recovery (Gemini 503).

**Status:** mid-build (D14 of 20 · 9 Nov – 6 Dec 2026). Corpus parsed (405 blocks) and chunked (236 chunks); dense BGE-M3 index built; BM25 + RRF fusion built; `evalkit` (Recall@6, MRR, nDCG@6, bootstrap CI, paired bootstrap) tested; 40-question golden set; reranker measured and removed (p95 68.3 s); generation contract live on Gemini 3.6 Flash (Pydantic-validated JSON with quote-based citations). D14 adds the citation validator: every citation is checked against the supplied excerpt and the parsed page, a failure triggers one repair with the same evidence, and a second failure returns a code-built refusal. 199 tests pass. The saved D13 answer passes the validator offline; five fresh live attempts returned Gemini 503, so the D14 live trace is the first task of the next session. G001's gold chunk was not in the D13 top 6, so retrieval quality remains D18's question. Full README with results, evaluation and ablation tables lands at the end of the build window.

- Educational project. Not legal or financial advice.
- Public RBI documents; PDFs are never committed to git (see `data/MANIFEST.json`
  for checksums, effective dates and statuses).
- Corpus so far: 4 verified RBI documents + the synthetic internal policy
  `data/synthetic_policy_v1.md` (design notes in `docs/CORPUS.md`).

## Known limitations (parser v2)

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

## Golden set

data/golden/golden_set_v1.jsonl holds the 40 evaluation questions
(14 lookup / 10 multihop / 8 numeric / 8 unanswerable). Rules: gold answers
only from parsed blocks you have read; answerable entries carry doc/page/
section provenance; unanswerables have null gold and a recorded silence
search. The spec's five blind questions were unavailable; the set is
builder-written and the deviation is recorded in docs/DECISIONS.md.
Guarded by tests/test_golden_set.py.
Track coverage: python scripts/golden_inventory.py
Retrieval ablation: docs/ABLATION.md
Reranker decision: measured at 68.3 s p95, removed from serving (docs/DECISIONS.md).
