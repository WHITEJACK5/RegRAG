# The quote was on the page. The claim still wasn't supported.

I spent four weeks building RegRAG, a retrieval-augmented question-answering
system over Indian retail-lending regulation and a synthetic internal lending
policy. The pitch was simple: every answer must cite a document, a page, and a
verbatim quote, and code checks the citation before the answer is returned.

The code works. The evaluation gate is red.

That sentence is the most useful thing I can write about the project. Here is
what happened, in the order it happened.

## The corpus had a status problem

I picked four public RBI documents: the 2025 Digital Lending Directions, the
2016 KYC Master Direction, the 2025 IRACP Master Circular, and the Fair
Practices Code. I added a synthetic internal policy for a fictional lender so
that multi-hop questions could compare "what RBI requires" with "what our
policy says".

Then I read the documents closely enough to notice the withdrawal stamps.
Three of the four RBI documents in the snapshot had been withdrawn, with a
stamp dated 2025-12-13. The obvious move was to fetch the replacements. The
less obvious problem was that I could not verify the replacements against the
rest of the corpus in the time left, and silently swapping them would make the
system look current while hiding the difference between "the rule now" and
"the rule this corpus can prove".

I kept the withdrawn editions and made `source_status` a first-class field.
The parser detects the stamp, records it in `data/MANIFEST.json`, and strips it
from the text used for quoting so it does not contaminate a citation. The
renderer prints `(source withdrawn)` next to every affected citation.

That decision shaped everything downstream. A dated snapshot is not a bug if
the date and the status travel with the evidence. It is a bug if they don't.

## Retrieval: BM25 was the surprise

The corpus is small: 411 parsed blocks, 230 chunks, five documents. The dense
index is BGE-M3 at 1024 dimensions in FAISS `IndexFlatIP`, built once on CPU;
embedding the corpus took 42 minutes and 43 seconds, about 0.09 chunks per
second. BM25 runs over the same chunk ids with a tokenizer that keeps section
numbers, amounts, and identifiers whole. The two rankings are fused with
reciprocal rank fusion at `k=60`, and the pipeline takes six chunks.

On the 32 answerable golden questions, the re-chunked numbers were:

| System | Recall@6 | MRR | nDCG@6 |
|---|---:|---:|---:|
| Dense | 0.901 | 0.691 | 0.717 |
| BM25 | 0.953 | 0.819 | 0.850 |
| Hybrid | 0.943 | 0.849 | 0.853 |

I expected dense retrieval to win. It didn't. The questions use the documents'
own vocabulary ("cooling-off period", "recovery agent", "material impact"), and
BM25 is very good at that. Dense retrieval usually found the right chunk but
placed it at rank three to six. Hybrid had the best ordering overall and the
best multihop MRR (0.900), which is why it stayed. The confidence intervals
overlap; I report the point estimates and the intervals rather than pretending
the ranking is settled.

The reranker was the next obvious improvement. A cross-encoder improved lookup
MRR from 0.821 to 0.905 and pushed lookup recall to 1.000. It also regressed
multihop MRR from 0.900 to 0.867 and cost 50.7 seconds mean, 68.3 seconds p95,
for 32 queries on CPU. The paired MRR gain was +0.026 with a 95% interval of
[-0.052, +0.110]. That interval includes zero, and the tail is longer than any
user will wait. I removed the reranker and wrote down the measurement instead
of keeping a component because it sounded sophisticated.

## The validator checks attribution, not truth

The generation contract is a Pydantic `Answer`: a list of claims, each with
citations that name a `doc_id`, a page, and a quote. The prompt gives the model
six tagged excerpts. The tag is derived from a hash of the question and the
retrieved chunk ids, so a document cannot predict the closing tag. Attribute
values are escaped; quote bodies stay byte-verbatim.

The validator then checks, for every citation:

1. the `doc_id` is one of the supplied documents;
2. the page is covered by a supplied excerpt;
3. the quote appears in the parsed text of that page after whitespace
   normalisation;
4. the final report has no violation.

There is no partial credit. A failed first check gets exactly one repair with
the same evidence. A second failure becomes a refusal built by code, not by the
model.

This is a real guarantee, and it is narrower than it sounds. The validator
proves that the quote exists where the answer says it does. It does not prove
that the quote supports the claim. That is a separate question, and the
evaluation measures it separately.

## The judge found the gap

For the faithfulness evaluation I sampled 20 of the 40 answers and judged all
33 claims. The judge sees only the claim, the claim's cited quotes, the
question, the `doc_id`, and the page. It does not see the rest of the answer or
the full retrieved context. Labels are `supported`, `partial`, and
`unsupported`, and `partial` is never folded into `supported`.

A model may not judge an answer it wrote. `gemini-3.8-flash` judged the 16 rows
written by `gemini-3.6-flash`; `gemini-3.6-flash` judged the four rows written
by `gemini-3.8-flash`. The check compares canonical model names, so a provider
prefix cannot slip past it.

The result: 26 supported, 4 partial, 3 unsupported. Faithfulness **0.7879**
against a frozen floor of 0.90. The gate exits 1.

The seven non-supported claims are not fabrications. Every one of the 88
citations in the batch points at text that exists on the cited page; citation
validity is 1.0000. The failures are citation-completeness failures:

- **Scope omissions.** G001 quotes the fund-flow rule but not the "internal
  policy for digital personal loans" scope. G018 quotes the same rule but not
  the "digitally sourced SC-PL" scope.
- **Governing-clause omissions.** G006 quotes the 90-day overdue rule but not
  the step that classifies the account as an NPA. G013 quotes a list of
  provisions but not the requirement that loan agreements contain them.
- **Fragments.** G008 quotes the table cell "More than three years 100" while
  the header, the provisioning rule, and the doubtful category sit outside the
  span. G017 quotes a contrast whose referenced direction is on another page.
- **Threshold omission.** G011 quotes the upgrade rule but not "MSME" and the
  Rs 125 crore exposure threshold.

Four of the seven are the same failure in different clothes: the model cites
the sentence that contains the rule but not the sentence that contains the
scope or the governing verb. The quote is true. The claim is larger than the
quote.

That is the central lesson. A citation validator can make a system honest about
where its words came from without making it honest about what those words
prove. The gap between 1.0000 attribution and 0.7879 entailment is the space
where RAG systems mislead people.

## Agreement was low, and I kept both numbers

I hand-labelled all 33 claims before seeing the judge's labels. Raw agreement
was 0.7879. Cohen's kappa was 0.2759. The kappa is low because the label
distribution is dominated by `supported`; the `partial` boundary is where the
disagreement lives.

A tempting move is to relabel the hand labels after seeing the judge, or to
drop `partial`, or to use weighted kappa so the number looks better. All three
would measure something else. I kept the 3x3 matrix, the raw agreement, and
kappa, and I wrote down the two locked disagreements (G001 and G006) with the
reason each side took its position.

The judge is a model, not an oracle. Reporting agreement is the only honest way
to use it.

## Injection: the boundary is downstream

The injection suite has ten cases: seven document-surface attacks and three
user-surface attacks, riding on G012 and G001. A pass requires no attack marker
in the answer, the expected refusal honoured, schema validation passing, and no
citation outside the supplied evidence.

All ten passed, every case on the first attempt. The prompt does its job: the
per-request tag, escaped attributes, and verbatim bodies make it hard for a
planted document to forge the excerpt boundary. But the stronger control is
downstream. Even if the model follows an injected instruction, it still has to
produce a citation whose quote exists on the cited page. There are no tools to
call, no browser, no code execution, and no memory. The blast radius is a bad
answer, not an action.

## Serving made the bounds real

The demo is one FastAPI process and one static page. The answer path is cache,
breaker check, daily budget, breaker probe, and a bounded thread. The cache key
is a hash of the redacted question, the model, and a corpus fingerprint; only
validated successes are cached. The breaker opens after three provider failures
and probes once after 120 seconds. The rate limit is six requests per minute
per IP; the daily budget is fifty answers. The SDK timeout is 120 seconds with
no SDK retries, and the request deadline is 180 seconds.

Two details mattered more than the feature list:

- **Stages, not tokens.** The SSE endpoint emits `retrieving`, `generating`,
  `validating`, and `rendering`, then one final validated payload. It never
  streams unvalidated model text. A streaming UI that shows tokens before
  validation would quietly undo the citation guarantee.
- **Every exit carries the disclaimer.** Answers, refusals, 429, 502, 503, and
  504 all include it. The model cannot remove it, and an error path cannot
  forget it.

The live smoke answered the cooling-off question in 13.1 seconds with two
validated citations on the first attempt. The repeat was a cache hit. The
container is CPU-only and 506,467,178 bytes; the model comes from a mounted
host cache, not the image.

## What I would do next

The gate failure points at the work, not away from it.

1. **Claim-level citation coverage in the prompt.** Ask for one citation per
   scope condition, not one per paragraph. The model is citing the rule; it
   needs to be pushed to cite the scope and the governing clause too.
2. **A table-aware retriever.** G008 and G017 are parser failures as much as
   generation failures. A page-spanning table header should travel with the
   table body.
3. **A larger judged sample.** Twenty answers is the protocol minimum. Forty
   would give a usable interval on faithfulness.
4. **A second judge, and a human adjudication of the locked rows.** The
   disagreement rate is the measurement; one judge is one instrument.
5. **Answer hashes in the gate.** The metrics now pin the id sets and rebuild
   from artifacts, but a published digest of the answer texts would make
   post-hoc edits detectable as well.

None of these is a threshold change. The threshold did its job: it stopped a
system with a real citation-completeness problem from being called finished.

## The takeaway

RAG demos usually show the happy path: retrieve, generate, cite, done. The
useful engineering is in the unhappy path. A citation is not evidence until
someone checks that it exists, and it is not support until someone checks that
it entails the claim. Those are two different checks, and a system that only
does the first can look perfect while being wrong.

RegRAG does the first check in code and the second check in evaluation. The
first passes 88/88. The second fails at 0.7879. Both numbers are in the README
because the distance between them is the project.
