"""One persistent Gemini client and one generation call.

Error taxonomy:
- SchemaError: the response text violated the answer contract (D14 may retry).
- GenerationError: the response contained no text.
- google.genai.errors.APIError: transport/quota/entitlement; propagates so the
  caller can apply backoff instead of mistaking it for a bad answer.

Temperature is deliberately absent: Gemini 3.6+ ignores it and warns, and a
future release will reject it.

Usage is returned beside the answer, never inferred: D13 persists the SDK's
own token counts so cost claims come from the provider, not from a words/4
guess. Thinking tokens are included because total_token_count counts them
even when prompt and candidate counts do not.

The structured variant accepts any Pydantic model, so D15's judge uses the
same call path as the answer generator instead of a second, drifting copy.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from google import genai
from pydantic import BaseModel, ValidationError

from regrag.generate.prompt import Prompt
from regrag.generate.schema import Answer, SchemaError, api_schema

MODEL_NAME = "gemini-3.6-flash"
USAGE_FIELDS = (
    "prompt_token_count",
    "cached_content_token_count",
    "candidates_token_count",
    "tool_use_prompt_token_count",
    "thoughts_token_count",
    "total_token_count",
)

class GenerationError(RuntimeError):
    """Raised when the model returns no usable text."""


class _Models(Protocol):
    def generate_content(
        self, *, model: str, contents: str, config: dict[str, Any]
    ) -> Any: ...


class GenerativeClient(Protocol):
    models: _Models


@dataclass(frozen=True)
class Generation:
    answer: Answer
    usage: dict[str, int]


SchemaT = TypeVar("SchemaT", bound=BaseModel)


@dataclass(frozen=True)
class StructuredGeneration(Generic[SchemaT]):
    value: SchemaT
    usage: dict[str, int]


def make_client() -> genai.Client:
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise RuntimeError("GEMINI_API_KEY is not set; load .env before calling")
    return genai.Client()


def _usage(response: Any) -> dict[str, int]:
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return {}
    usage: dict[str, int] = {}
    for name in USAGE_FIELDS:
        value = getattr(metadata, name, None)
        if isinstance(value, int) and not isinstance(value, bool):
            usage[name] = value
    return usage


def generate_structured_with_usage(
    client: GenerativeClient,
    prompt: Prompt,
    schema: type[SchemaT],
    *,
    model: str = MODEL_NAME,
) -> StructuredGeneration[SchemaT]:
    """One call, one JSON schema, one parsed value."""
    response = client.models.generate_content(
        model=model,
        contents=prompt.user,
        config={
            "system_instruction": prompt.system,
            "response_mime_type": "application/json",
            "response_schema": api_schema(schema),
        },
    )
    text = response.text
    if not text:
        raise GenerationError("model returned no text")
    try:
        value = schema.model_validate_json(text)
    except ValidationError as exc:
        raise SchemaError(
            f"response does not match {schema.__name__}: {exc}"
        ) from exc
    return StructuredGeneration(value=value, usage=_usage(response))


def generate_answer_with_usage(
    client: GenerativeClient,
    prompt: Prompt,
    *,
    model: str = MODEL_NAME,
) -> Generation:
    result = generate_structured_with_usage(client, prompt, Answer, model=model)
    return Generation(answer=result.value, usage=result.usage)


def generate_answer(
    client: GenerativeClient,
    prompt: Prompt,
    *,
    model: str = MODEL_NAME,
) -> Answer:
    """Answer-only wrapper; D12 callers keep working unchanged."""
    return generate_answer_with_usage(client, prompt, model=model).answer