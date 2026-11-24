"""The one repair prompt: same evidence, stricter system instruction.

A retry must not become a second question. The user message is reused
unchanged, so the model cannot fix a citation by quietly seeing different
evidence. Only the system instruction grows: it names every violation and
restates the quoting rule.

Violation quotes are JSON-escaped, so a quote containing a newline cannot
break the line structure of the instructions. That is escaping, not
neutralisation: semantic injection through model-generated text remains D17's
concern.
"""
from __future__ import annotations

import json

from regrag.generate.prompt import Prompt
from regrag.validate.validator import ValidationReport

REPAIR_RULES = (
    "Your previous answer failed citation validation. Repair it using the "
    "same excerpts and the same question.\n"
    "Repair rules:\n"
    "1. Change only what the violations require. Do not add evidence, and do "
    "not cite a document or page that was not supplied.\n"
    "2. Copy each quote character for character from the excerpt text. Keep "
    "case and punctuation; do not paraphrase or splice text across a page "
    "break.\n"
    "3. A quote must lie entirely on the single page you cite. Page markers "
    "such as [page 9] are not text and must never appear in a quote.\n"
    "4. If a claim cannot be supported by a legal quote, remove the claim. If "
    "no claim survives, return the refusal shape.\n"
    "5. Return JSON only, with no markdown fences and no text outside the "
    "JSON.\n"
)


def build_repair_prompt(prompt: Prompt, report: ValidationReport) -> Prompt:
    """Append the violations to the system instruction; keep the user message."""
    if report.ok:
        raise ValueError("nothing to repair: the report has no violations")

    lines = [REPAIR_RULES, "Violations:"]
    for violation in report.violations:
        lines.append(
            f"- [{violation.code}] {violation.describe()}\n"
            f"  quote={json.dumps(violation.quote, ensure_ascii=False)}"
        )

    system = prompt.system.rstrip() + "\n\n" + "\n".join(lines)
    return Prompt(system=system, user=prompt.user)
