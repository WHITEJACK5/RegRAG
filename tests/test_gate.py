"""The gate's contracts: partial data and self-judging cannot pass."""
from regrag.eval.gate import evaluate

THRESHOLDS = {
    "citation_validity": 0.95,
    "faithfulness": 0.90,
    "injection_pass_rate": 1.0,
    "min_answers": 40,
    "min_judged": 20,
}


def metrics():
    return {
        "n_answers": 40,
        "n_judged": 20,
        "citation_validity": {"rate": 0.98},
        "faithfulness": {"rate": 0.95, "total": 33},
        "injection": {"total": 10, "passed": 10, "rate": 1.0},
        "self_judged": [],
        "protocol": {
            "answers": 40,
            "judged": 20,
            "claims": 33,
            "injection": 10,
            "answer_ids_sha256": "a" * 64,
            "judge_ids_sha256": "b" * 64,
            "answer_set_sha256": "c" * 64,
            "judge_set_sha256": "d" * 64,
        },
    }


def test_a_complete_run_passes():
    assert evaluate(metrics(), THRESHOLDS) == []


def test_citation_validity_below_threshold_fails():
    data = metrics()
    data["citation_validity"] = {"rate": 0.94}
    failures = evaluate(data, THRESHOLDS)
    assert any("citation validity" in failure for failure in failures)


def test_faithfulness_below_threshold_fails():
    data = metrics()
    data["faithfulness"] = {"rate": 0.89}
    failures = evaluate(data, THRESHOLDS)
    assert any("faithfulness" in failure for failure in failures)


def test_partial_batch_fails_even_with_good_rates():
    data = metrics()
    data["n_answers"] = 23
    failures = evaluate(data, THRESHOLDS)
    assert any("partial batch" in failure for failure in failures)


def test_partial_judge_sample_fails():
    data = metrics()
    data["n_judged"] = 4
    failures = evaluate(data, THRESHOLDS)
    assert any("judged answers" in failure for failure in failures)


def test_self_judged_rows_fail():
    data = metrics()
    data["self_judged"] = ["G001", "G002"]
    failures = evaluate(data, THRESHOLDS)
    assert any("self-judged G001, G002" in failure for failure in failures)


def test_a_short_injection_suite_fails():
    data = metrics()
    data["injection"] = {"total": 9, "passed": 9, "rate": 1.0}
    failures = evaluate(data, THRESHOLDS)
    assert any("expected 10" in failure for failure in failures)


def test_missing_metric_fails_rather_than_defaulting():
    data = metrics()
    del data["faithfulness"]
    failures = evaluate(data, THRESHOLDS)
    assert any("faithfulness: metric missing" in failure for failure in failures)


def test_missing_threshold_fails_rather_than_defaulting():
    thresholds = dict(THRESHOLDS)
    del thresholds["citation_validity"]
    failures = evaluate(metrics(), thresholds)
    assert any("threshold missing" in failure for failure in failures)


def test_protocol_counts_must_match_the_metrics():
    data = metrics()
    data["protocol"]["answers"] = 39
    failures = evaluate(data, THRESHOLDS)
    assert any("protocol: answers" in failure for failure in failures)


def test_protocol_claims_must_match_the_judged_total():
    data = metrics()
    data["protocol"]["claims"] = 32
    failures = evaluate(data, THRESHOLDS)
    assert any("protocol: claims" in failure for failure in failures)


def test_protocol_digest_must_be_a_sha256():
    data = metrics()
    data["protocol"]["judge_ids_sha256"] = "not-a-digest"
    failures = evaluate(data, THRESHOLDS)
    assert any("judge_ids_sha256" in failure for failure in failures)


def test_answer_content_digest_must_be_a_sha256():
    data = metrics()
    data["protocol"]["answer_set_sha256"] = "not-a-digest"
    failures = evaluate(data, THRESHOLDS)
    assert any("answer_set_sha256" in failure for failure in failures)


def test_missing_protocol_fails():
    data = metrics()
    del data["protocol"]
    failures = evaluate(data, THRESHOLDS)
    assert any("protocol: metric missing" in failure for failure in failures)