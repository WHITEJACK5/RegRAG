# Judge: claim-level entailment (D15)

## What this measures

The D14 validator answers one question: does the quoted text appear on the
page it names? It checks attribution. It does not check whether the quote
supports the claim built on it.

The judge answers the second question: do the cited quotes entail the claim?
It is an evaluation instrument, not part of the answer path. No user-facing
answer depends on it.

## Why claim-level, and why three labels

An answer with three claims can be two supported and one unsupported. A single
answer-level label destroys exactly the failure this instrument exists to
find, so the unit is the claim.

A binary supported/unsupported scale would force every omission and every
widened scope into one bucket. `partial` is where those live: the core is
entailed but a material element is missing or overstated. Collapsing it into
`supported` hides the most common RAG failure; collapsing it into
`unsupported` overstates it and makes the judge look harsher than it is.

## What the judge sees

For each answer:

- the question, as context for what the claim means - not as evidence;
- each claim's text, and only the quotes that claim cites: `doc_id`, `page`,
  `quote`.

What it never sees:

- the retrieved excerpts beyond the cited quotes;
- another claim's quotes while judging a claim (one call per answer, but each
  claim is judged only against its own citations);
- `source_status` or the `(source withdrawn)` label;
- the validator's report, the rendered answer, the gold answer, or the
  golden `key_facts`;
- any other question or answer.

Why so narrow: a judge with corpus access can reward a claim for being true
somewhere in the corpus even when the cited quote does not support it. That is
precisely the failure this instrument exists to detect.

## Labels

| label         | meaning                                                                                                                                                                                        |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `supported`   | every material element - number, scope, condition, actor, direction, attribution - is entailed by the cited quotes. Paraphrase is fine.                                                        |
| `partial`     | the core is entailed, but a material element is missing or overstated: a limiting condition is dropped, the scope is widened, an exception is omitted, or a number or attribution is loosened. |
| `unsupported` | the quotes do not entail the claim, contradict it, or the claim asserts a fact absent from them.                                                                                               |

Boundary rules:

1. Entailment, not truth. If the quote entails the claim, the label is
   `supported` even if the quote is outdated. Status is out of scope.
2. Asserting less is supported. A claim that states one rule from a quote
   that states three is supported. Omitting a separate rule is not a defect.
3. Dropping a condition that limits the claim is `partial`. The claim is
   broader than its evidence but not contradicted by it.
4. A wrong number, actor, direction, or obligation is `unsupported`. The core
   proposition is not entailed.
5. Absence is `unsupported`, never `partial`. `partial` requires the core to
   be entailed; if the decisive element is simply not in the quotes, the
   claim fails.
6. Attribution is in scope only as text. "The 2016 KYC direction requires X"
   is supported if the quote from that direction says X. Whether the
   direction is withdrawn, or whether "currently" is accurate, is not the
   judge's question.

## Worked examples

Supported, asserting less:

> Quote: "Disbursal and repayment flow directly between the borrower's bank
> account and the Company; neither lending service partners nor recovery
> agents may hold borrower funds."
>
> Claim: "Disbursal flows directly between the borrower's bank account and
> the Company."
>
> `supported` - the claim states one rule from the quote and overstates
> nothing.

Partial, condition dropped:

> Quote: "five calendar days from disbursal on loans of seven days' tenor or
> longer, during which the borrower may exit by paying principal and
> proportionate APR without penalty."
>
> Claim: "The cooling-off period is five calendar days."
>
> `partial` - the number and the subject are right, but the claim drops the
> tenor condition, so it asserts more than the quote does.

Unsupported, wrong number:

> Quote: "The cooling off period shall be determined by the Board of the RE
> as laid down in their loan policy, subject to the period so determined not
> being less than one day."
>
> Claim: "The cooling-off period must be at least three days."
>
> `unsupported` - one day is contradicted, not omitted.

## Output contract

```json
{"verdicts":[{"claim_index":0,"label":"supported","rationale":"..."}]}
- one verdict per claim, with claim_index matching the claim's input
position;
- label is exactly supported, partial, or unsupported;
- rationale is one sentence naming the decisive element, or the missing one;
- coverage is checked in code: every index from 0 to n-1 exactly once. A
missing, duplicate, or out-of-range index fails the run; it is not repaired
and not silently skipped. A skipped claim would bias agreement.
Protocol
Fixed before any judge output is seen:
1. Batch all 40 golden rows through the real pipeline into
data/eval/batch_answers_v1.jsonl. The run is resumable; a provider error
stops it and leaves completed rows on disk.
2. Sample = the first 20 rows in golden order whose type is not
unanswerable. The golden file fixes the sample, not which answers look
interesting.
3. Hand-label those 20 answers claim by claim, blind.
scripts/make_labels.py writes the template from the batch answers only;
it never reads judge output. Labels go to data/eval/labels_v1.jsonl.
4. Run the judge on the same 20 answers into data/eval/judge_v2.jsonl. The
runner refuses to start until every claim in the sample has a hand label,
so the ordering is enforced by the tool rather than by memory.
5. Compute agreement into data/eval/agreement_v2.json.
If a sampled answer is a refusal it has no claims: record it, exclude it from
claim-level agreement, and report the count. Do not substitute a later row;
the sample stays fixed.
Metrics
- Cohen's kappa over claim labels (three categories): chance-corrected
agreement.
- Raw agreement: matches divided by judged claims.
- Confusion matrix: hand label by judge label, 3x3, with marginals.
- Report n answers and n claims separately. Kappa is computed over claims,
but claims within one answer are not independent, so the effective sample
is closer to the number of answers than to the number of claims.
- Report the label distribution. Kappa is unstable when one label dominates,
and high raw agreement with a dominant supported class can hide a kappa
near zero. Both numbers are reported, always.
No pass threshold is set in advance. The number is reported with its
confusion matrix and interpreted in the decision log.
Threats to validity
- Independence: a model may not judge an answer it generated.
  `scripts/judge_answers.py` refuses such a row by q_id. The split is
  gemini-3.8-flash for the sixteen answers 3.6 wrote, and gemini-3.6-flash
  for the four 3.8 wrote (G021-G024). Per-row models are recorded in
  judge_v2.jsonl. This removes self-judging; it does not make either model
  unbiased.
- One annotator, no adjudication. The hand labels are the reference, not
ground truth.
- n = 20 answers. Kappa intervals will be wide; do not over-read.
- Claims within an answer share retrieval and generation, so errors cluster.
- The judge sees only the cited quotes. A claim that is true and supported by
an uncited excerpt is judged on what the answer actually cited, which is
the intended question.
Out of scope
- refusal correctness and threshold: D16;
- injection resistance: D17;
- retrieval quality: D18;
- quote attribution, whether the quote appears on the page: D14 validator;
- whether a cited document is withdrawn: D14 status label.
```
