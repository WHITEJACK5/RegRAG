"""The answer contract: the shape every answer must have.

A claim without a citation cannot be constructed. A refusal cannot carry
claims. This module enforces shape and internal consistency only; D14
checks the external claim that a quote appears on the cited page.
"""
from __future__ import annotations

import copy
from typing import Annotated


from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SchemaError(ValueError):
    """Raised when raw model output does not satisfy the answer contract."""


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: NonEmptyStr
    page: int = Field(ge=0)
    quote: NonEmptyStr


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: NonEmptyStr
    citations: list[Citation] = Field(min_length=1)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim]
    refuse: bool
    reason: str

    @model_validator(mode="after")
    def refusal_is_consistent(self) -> "Answer":
        if self.refuse:
            if self.claims:
                raise ValueError("a refusal must not contain claims")
            if not self.reason.strip():
                raise ValueError("a refusal must state a reason")
        elif not self.claims:
            raise ValueError("a non-refusal must contain at least one claim")
        return self


def parse_answer(raw: str) -> Answer:
    """Parse one model response into an Answer, or raise SchemaError."""
    try:
        return Answer.model_validate_json(raw)
    except ValidationError as exc:
        raise SchemaError(f"answer does not match the contract: {exc}") from exc


def _strip_unsupported(node: object) -> None:
    if isinstance(node, dict):
        node.pop("additionalProperties", None)
        for value in node.values():
            _strip_unsupported(value)
    elif isinstance(node, list):
        for value in node:
            _strip_unsupported(value)


def api_schema(model: type[BaseModel]) -> dict:
    """The wire copy of a model's schema, minus keys the Gemini API rejects.

    The Developer API accepts a subset of OpenAPI 3.0 and rejects the
    `additionalProperties: false` that `extra="forbid"` emits. Pydantic still
    enforces that rule after parsing, so the wire schema is the weak copy and
    the model remains the strong contract.
    """
    schema = copy.deepcopy(model.model_json_schema())
    _strip_unsupported(schema)
    return schema

    