# 0.7879: the quote was on the page. The claim still wasn't supported.

I spent four weeks building RegRAG, a retrieval-augmented question-answering
system over Indian retail-lending regulation and a synthetic lender's policy.
Every answer had to cite a document, a page, and a verbatim quote, and code
checked the citation before the answer was returned.

The code works. The evaluation gate is red. That is the most useful thing I can
write about it.

## The corpus had a status problem

I picked four public RBI documents and added a synthetic internal policy for a
fictional lender. Three of the four RBI documents had been withdrawn on
2025-12-13. Swapping in replacements would make the system look current while
hiding what the corpus can prove. I kept the withdrawn editions and made source status a first-class
field: the parser records the stamp, strips it from quoted text, and the
renderer prints `(source withdrawn)` beside every affected citation. A dated
snapshot is not a bug if the date and status travel with the evidence.

## Retrieval: BM25 was the surprise

The corpus is 411 parsed blocks, 230 chunks, five documents. BGE-M3 provides the
dense index; BM25 runs over the same chunk ids. The rankings are fused with
reciprocal rank fusion at `k=60`, and the pipeline takes six chunks.

| System | Recall@6 | MRR | nDCG@6 |
|---|---:|---:|---:|
| Dense | 0.901 | 0.691 | 0.717 |
| BM25 | 0.953 | 0.819 | 0.850 |
| Hybrid | 0.943 | 0.849 | 0.853 |

I expected dense to win. It didn't: the questions use the documents' own
vocabulary, and BM25 is very good at that. Dense usually found the right chunk
but ranked it third to sixth. Hybrid had the best ordering overall and the best
multihop MRR (0.900), so it stayed; the intervals overlap, so I report them.

The reranker improved lookup MRR from 0.821 to 0.905 but regressed multihop MRR
from 0.900 to 0.867, and cost 50.7 s mean / 68.3 s p95 for 32 queries on CPU.
The paired gain was +0.026 with a 95% interval of [-0.052, +0.110], which
included zero. I removed it and wrote down the measurement.

## The validator checks attribution, not truth

The contract is a Pydantic `Answer`: claims, each with citations naming a
document, a page, and a quote. The prompt tags six excerpts with a hash of the
question and chunk ids, so a document cannot predict the closing tag.

The validator checks that the document is supplied, the page is covered, the
quote appears in that page's parsed text after whitespace normalisation, and
the report has no violation. No partial credit: one repair with the same
evidence, then a refusal built by code.

## The judge found the gap

I sampled 20 of the 40 answers and judged all 33 claims. The judge sees the
claim, its quotes, the question, and the cited page. Labels are `supported`,
`partial`, and `unsupported`; `partial` is never folded into `supported`.

A model may not judge its own answer: `gemini-3.8-flash` judged 16 rows from
`gemini-3.6-flash`; `gemini-3.6-flash` judged four from `gemini-3.8-flash`.

The result: 26 supported, 4 partial, 3 unsupported. Faithfulness **0.7879**
against a frozen floor of 0.90. The gate exits 1.

None of the seven is a fabrication: all 88 citations exist on the cited page,
so validity is 1.0000. They are completeness failures: scope omissions (G001,
G018), missing governing clauses (G006, G013), table or cross-reference
fragments (G008, G017), and a threshold omission (G011). Four share one shape:
the model cites the rule but not the scope or governing verb. The quote is
true; the claim is larger.

That is the central lesson. A validator can make a system honest about where its
words came from without making it honest about what those words prove. The gap
between 1.0000 attribution and 0.7879 entailment is where RAG systems mislead
people.

## Agreement and injection

I hand-labelled all 33 claims before seeing the judge's labels: raw agreement
0.7879, Cohen's kappa 0.2759. Kappa is low because `supported` dominates and
the `partial` boundary is where disagreement lives. I kept the 3x3 matrix and
the two locked disagreements (G001, G006).

All ten injection cases passed first time, but passing ten attacks does not
prove safety; it proves these ten failed. The stronger control is downstream:
the model still has to produce a citation whose quote exists on the cited page.
There are no tools, no browser, no code execution, and no memory, so the blast
radius is a bad answer, not an action.

## Serving made the bounds real

The demo is one FastAPI process and one static page. The answer path is cache,
breaker, daily budget, and a bounded thread. The cache key hashes the redacted
question, model, and corpus fingerprint; only validated successes are cached.
The limit is six requests per minute per IP, fifty answers per day.

The SSE endpoint emits stages (`retrieving`, `generating`, `validating`,
`rendering`) and one final validated payload; it never streams unvalidated text.
Every exit, including 429, 502, 503, and 504, carries the disclaimer.

The live smoke answered the cooling-off question in 13.1 s with two validated
citations on the first attempt; the repeat was a cache hit.

## What I would do next

The gate failure points at the work: claim-level citation coverage, a
table-aware retriever, a larger judged sample, a second judge, and answer
hashes in the gate. None is a threshold change. The threshold did its job.

## The takeaway

RAG demos show the happy path: retrieve, generate, cite, done. The useful
engineering is in the unhappy path. A citation is not evidence until someone
checks that it exists, and it is not support until someone checks that it
entails the claim. A system that only does the first can look perfect while
being wrong.

RegRAG does the first check in code and the second in evaluation. The first
passes 88/88. The second fails at 0.7879. Both numbers are in the README because
the distance between them is the project.
