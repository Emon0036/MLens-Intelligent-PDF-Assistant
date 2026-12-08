"""Public request and response models for the MLens API."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Question = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=4_000),
]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    ready: bool
    retrieval_ready: bool
    provider: Literal["configured_unverified", "authentication_failed", "not_configured"]
    document_ready: bool
    figures_ready: bool
    tables_ready: bool


class AskRequest(BaseModel):
    question: Question


class Source(BaseModel):
    section: str
    page: int = Field(ge=1, le=48, strict=True, description="One-based physical PDF page.")
    type: Literal["text", "table", "figure", "formula"]
    label: str = Field(description="Verified table/figure label, or an empty string.")


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]
