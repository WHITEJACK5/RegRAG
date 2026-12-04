"""D19 HTTP contracts: disclaimer, limits, errors, and SSE ordering."""
import html
import json

from fastapi.testclient import TestClient

from app import Settings, create_app
from regrag.serve.service import (
    DISCLAIMER,
    AnswerTimeout,
    ServedAnswer,
    UpstreamUnavailable,
)


def served(question="q"):
    return ServedAnswer(
        question=question,
        rendered='1. A claim.\n   - [doc p.1] "quoted text"',
        claims=(
            {
                "text": "A claim.",
                "citations": [
                    {
                        "doc_id": "doc",
                        "page": 1,
                        "quote": "quoted text",
                        "source_status": "withdrawn",
                    }
                ],
            },
        ),
        refused=False,
        reason="",
        model="test-model",
        attempts=1,
        repaired=False,
        fallback=False,
        timings={"total_seconds": 0.1},
        source_status={"doc": "withdrawn"},
    )


class FakeService:
    breaker_state = "closed"
    cache_entries = 0
    budget_remaining = 10

    def __init__(self, result=None, error=None):
        self.result = result if result is not None else served()
        self.error = error
        self.calls = []

    def ask(self, question, on_stage=None):
        self.calls.append(question)
        if self.error is not None:
            raise self.error
        if on_stage is not None:
            on_stage("retrieving")
            on_stage("generating")
        return self.result


def make_app(service=None, **settings):
    return create_app(
        service=service or FakeService(),
        settings=Settings(**settings),
    )


def sse_events(body):
    events = []
    for block in body.strip().split("\n\n"):
        name = "message"
        data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if data:
            events.append((name, json.loads(data)))
    return events


def test_index_renders_the_disclaimer():
    with TestClient(make_app()) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert html.escape(DISCLAIMER) in response.text
    assert "/static/app.js" in response.text


def test_ask_returns_claims_and_disclaimer():
    with TestClient(make_app()) as client:
        response = client.post("/ask", json={"question": "q"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["citations"] == 1
    assert payload["claims"][0]["citations"][0]["source_status"] == "withdrawn"


def test_blank_question_is_rejected_with_disclaimer():
    with TestClient(make_app()) as client:
        response = client.post("/ask", json={"question": "   "})
    assert response.status_code == 422
    payload = response.json()
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["error"]["code"] == "invalid_request"


def test_rate_limit_returns_disclaimer_and_retry_after():
    app = make_app(rate_limit_per_minute=1)
    with TestClient(app) as client:
        first = client.post("/ask", json={"question": "q"})
        second = client.post("/ask", json={"question": "q"})
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["disclaimer"] == DISCLAIMER
    assert second.headers["retry-after"]


def test_timeout_maps_to_504_with_disclaimer():
    app = make_app(service=FakeService(error=AnswerTimeout()))
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "q"})
    assert response.status_code == 504
    payload = response.json()
    assert payload["error"]["code"] == "timeout"
    assert payload["disclaimer"] == DISCLAIMER


def test_stream_sends_stages_before_the_final_answer():
    with TestClient(make_app()) as client:
        response = client.post("/ask/stream", json={"question": "q"})
    assert response.status_code == 200
    events = sse_events(response.text)
    assert [name for name, _ in events] == ["stage", "stage", "final"]
    assert events[0][1]["stage"] == "retrieving"
    assert events[1][1]["stage"] == "generating"
    final = events[-1][1]
    assert final["disclaimer"] == DISCLAIMER
    assert final["claims"][0]["citations"][0]["source_status"] == "withdrawn"


def test_stream_error_keeps_the_disclaimer():
    app = make_app(service=FakeService(error=UpstreamUnavailable()))
    with TestClient(app) as client:
        response = client.post("/ask/stream", json={"question": "q"})
    events = sse_events(response.text)
    assert events[-1][0] == "error"
    payload = events[-1][1]
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["error"]["code"] == "provider_unavailable"


def test_health_reports_service_state():
    with TestClient(make_app()) as client:
        response = client.get("/healthz")
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["disclaimer"] == DISCLAIMER
    assert payload["breaker"] == "closed"


def test_security_headers_are_present():
    with TestClient(make_app()) as client:
        response = client.get("/")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in response.headers["content-security-policy"]