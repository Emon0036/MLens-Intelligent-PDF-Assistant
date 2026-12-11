"""Strict structured outputs exchanged with the answer provider."""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, FiniteFloat, StrictBool, StrictInt


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceQuote(StrictModel):
    evidence_id: str = Field(min_length=1)
    quote: str = Field(min_length=1, max_length=2_000)


class Claim(StrictModel):
    text: str = Field(min_length=1, max_length=2_000)
    evidence: list[EvidenceQuote] = Field(min_length=1, max_length=8)


Numeric = StrictInt | Annotated[FiniteFloat, Field(strict=True)]
Vector = Annotated[list[Numeric], Field(min_length=1, max_length=256)]
Matrix = Annotated[list[Vector], Field(min_length=1, max_length=256)]


def _null_as_empty(value):
    # The draft instructions allow unused fields to be null; for optional
    # list fields that means "none", not a malformed response.
    return [] if value is None else value


NullableList = BeforeValidator(_null_as_empty)


class CalculationPlan(StrictModel):
    formula_id: str = Field(pattern=r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    evidence_id: str = Field(min_length=1)
    inputs: dict[str, Numeric | Vector | Matrix] = Field(max_length=16)
    input_units: dict[str, str] = Field(max_length=16)
    input_provenance: dict[str, list[str]] = Field(max_length=16)


class AnswerDraft(StrictModel):
    status: Literal["answer", "correction", "insufficient_evidence"]
    claims: Annotated[list[Claim], NullableList] = Field(default_factory=list, max_length=12)
    calculation: CalculationPlan | None = None
    calculations: Annotated[list[CalculationPlan], NullableList] = Field(default_factory=list, max_length=8)


class CalculationDraft(StrictModel):
    """Calculation-only provider output, with no field for model arithmetic."""

    status: Literal["answer", "insufficient_evidence"]
    calculation: CalculationPlan | None = None
    calculations: Annotated[list[CalculationPlan], NullableList] = Field(default_factory=list, max_length=8)


class ProseDraft(StrictModel):
    status: Literal["answer", "correction", "insufficient_evidence"]
    claims: Annotated[list[Claim], NullableList] = Field(default_factory=list, max_length=12)


class ClaimReview(StrictModel):
    supported: list[StrictBool] = Field(max_length=12)
