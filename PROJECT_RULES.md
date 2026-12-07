# Project Rules — RegRAG

Source of truth: the RegRAG Project Specification + Project Guide
("the ramayana"): Downloads/KAAAAM/PLAN_90D/PROJECTS/REGRAG_SPEC.html and
"RegRAG — Project Guide.docx". Build dir: Downloads/KAAAAM/ai_project/REGRAG.

## Daily commit protocol

- Every working day targets **9 commits**, composed as a batch at end of day.
- If a day cannot reach 9 because an external dependency is unavailable,
  record the count and the blocker in `docs/DECISIONS.md` the same day.
- Fewer than 9 with a recorded blocker is compliant; fewer than 9 with no
  record is the only breach.
- Empty, artificial, or backdated commits are never the remedy.
- Commits are made as a batch at end of day, sliced into logical units
  (setup / code / tests / docs), with clear messages, then pushed.

## Hard rules (from the spec)

- Secrets never in git: `.env` is ignored; only `.env.example` is committed.
- PDFs never committed to git; `data/MANIFEST.json` records source + SHA-256.
- Never cut: citation validator, unanswerable golden questions, injection suite.
- Cost: Gemini free tier; no billing account is attached, so spend is capped at
  zero. The old `.env` spend-cap variable was removed because no code read it;
  do not reintroduce a control the code does not enforce.

## Working format

- One dev (WHITEJACK5) + AI tutor (opencode). Commands run by the dev; AI reads
  real outputs before every next step. Learning is a deliverable, not a side effect.
