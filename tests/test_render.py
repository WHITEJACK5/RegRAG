"""D13 renderer contracts: stable labels, visible evidence, no mutation."""
from regrag.generate.render import citation_label, render_answer
from regrag.generate.schema import Answer, Citation, Claim


def _answer() -> Answer:
    return Answer(
        claims=[
            Claim(
                text="Cooling-off lasts at least one day.",
                citations=[
                    Citation(
                        doc_id="rbi_digital_lending_2025",
                        page=10,
                        quote="not being less than one day",
                    )
                ],
            ),
            Claim(
                text="Fees must be disclosed upfront.",
                citations=[
                    Citation(
                        doc_id="rbi_digital_lending_2025",
                        page=10,
                        quote="disclosed to the customer upfront in KFS",
                    ),
                    Citation(
                        doc_id="synthetic_policy_v1",
                        page=0,
                        quote="no processing fee",
                    ),
                ],
            ),
        ],
        refuse=False,
        reason="",
    )


def test_claims_are_numbered_and_citations_follow_their_claim():
    rendered = render_answer(_answer())
    lines = rendered.splitlines()
    assert lines[0] == "1. Cooling-off lasts at least one day."
    assert lines[1].strip().startswith(
        '- [rbi_digital_lending_2025 p.10] "not being less than one day"'
    )
    assert lines[2] == "2. Fees must be disclosed upfront."
    assert len(lines) == 5


def test_page_zero_is_labelled_unpaginated():
    assert citation_label(
        Citation(doc_id="synthetic_policy_v1", page=0, quote="x")
    ) == "[synthetic_policy_v1 unpaginated]"
    assert "p.0" not in render_answer(_answer())


def test_multiple_citations_stay_attached_to_one_claim():
    rendered = render_answer(_answer())
    assert rendered.index("2. Fees must be disclosed upfront.") < rendered.index(
        "synthetic_policy_v1"
    )
    assert rendered.count("   - [") == 3


def test_refusal_shows_the_reason_and_no_claims():
    answer = Answer(
        claims=[],
        refuse=True,
        reason="The excerpts do not state a maximum interest rate.",
    )
    assert render_answer(answer) == (
        "Refused: The excerpts do not state a maximum interest rate."
    )


def test_whitespace_is_collapsed_for_display_only():
    answer = Answer(
        claims=[
            Claim(
                text="A claim\nspanning lines.",
                citations=[
                    Citation(
                        doc_id="rbi_kyc_2016",
                        page=4,
                        quote="a quote\n  with   spacing",
                    )
                ],
            )
        ],
        refuse=False,
        reason="",
    )
    rendered = render_answer(answer)
    assert "A claim spanning lines." in rendered
    assert '"a quote with spacing"' in rendered
    assert "\n  with" not in rendered


def test_rendering_does_not_mutate_the_answer():
    answer = _answer()
    before = answer.model_dump()
    render_answer(answer)
    assert answer.model_dump() == before


def test_withdrawn_source_is_labelled_on_every_citation():
    status = {"rbi_digital_lending_2025": "withdrawn"}
    rendered = render_answer(_answer(), status)
    assert rendered.count("(source withdrawn)") == 2
    assert "[synthetic_policy_v1 unpaginated]" in rendered
    assert "[synthetic_policy_v1 unpaginated] (source withdrawn)" not in rendered


def test_citation_label_without_a_status_map_is_unchanged():
    citation = Citation(
        doc_id="rbi_digital_lending_2025", page=10, quote="x"
    )
    assert citation_label(citation) == "[rbi_digital_lending_2025 p.10]"