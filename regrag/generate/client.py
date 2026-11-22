"""One persistent Gemini client and one generation call.

Error taxonomy:
- SchemaError: the response text violated the answer contract (D14 may retry).
- GenerationError: the response contained no text.
- google.genai.errors.APIError: transport/quota/entitlement; propagates so the
  caller can apply backoff instead of mistaking it for a bad answer.

Temperature is deliberately absent: Gemini 3.6+ ignores it and warns, and a
future release will reject it.
"""
from __future__ import annotations

import os
from typing import Any, Protocol

from google import genai

from regrag.generate.prompt import Prompt
from regrag.generate.schema import Answer, api_schema, parse_answer
MODEL_NAME = "gemini-3.6-flash"


class GenerationError(RuntimeError):
    """Raised when the model returns no usable text."""


class _Models(Protocol):
    def generate_content(
        self, *, model: str, contents: str, config: dict[str, Any]
    ) -> Any: ...


class GenerativeClient(Protocol):
    models: _Models


def make_client() -> genai.Client:
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise RuntimeError("GEMINI_API_KEY is not set; load .env before calling")
    return genai.Client()


def generate_answer(
    client: GenerativeClient,
    prompt: Prompt,
    *,
    model: str = MODEL_NAME,
) -> Answer:
    response = client.models.generate_content(
        model=model,
        contents=prompt.user,
        config={
            "system_instruction": prompt.system,
            "response_mime_type": "application/json",
            "response_schema": api_schema(Answer),
        },
    )
    text = response.text
    if not text:
        raise GenerationError("model returned no text")
    return parse_answer(text)