"""Validate held-out questions and keep their expected facts out of the chatbot."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from backend.app.answering.service import _public_sources
from backend.app.retrieval.corpus import Corpus
from backend.app.schemas import Question, Source

Category = Literal["text", "table", "figure", "calculation", "out_of_book"]
Nonempty = Annotated[str, Field(min_length=1)]


class ExpectedNumber(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: list[FiniteFloat] = Field(min_length=1)
    unit: Nonempty
    operation: Nonempty
    inputs: dict


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Nonempty
    category: Category
    difficulty: Literal["easy", "medium", "hard"]
    question: Question
    expected_outcome: Literal["answer", "clarification", "refusal"]
    expected_key_facts: list[Nonempty] = Field(min_length=1)
    expected_evidence_ids: list[Nonempty]
    expected_sources: list[Source]
    optional_sources: list[Source] = Field(default_factory=list)
    acceptable_numerical_tolerance: Annotated[FiniteFloat, Field(ge=0)] | None
    expected_numeric: ExpectedNumber | None = None
    missing_input: Nonempty | None = None
    verification_note: Nonempty | None = None

    @model_validator(mode="after")
    def check_expectations(self):
        if self.expected_outcome == "refusal":
            if self.expected_evidence_ids or self.expected_sources or self.optional_sources:
                raise ValueError("An expected refusal must not require citations.")
        elif not self.expected_evidence_ids or not self.expected_sources:
            raise ValueError("An answerable case needs expected evidence and sources.")
        if bool(self.expected_numeric) != (self.acceptable_numerical_tolerance is not None):
            raise ValueError("A numeric expectation needs a tolerance, and vice versa.")
        if (self.expected_outcome == "clarification") != bool(self.missing_input):
            raise ValueError("A clarification must specify the missing input.")
        if len(set(self.expected_evidence_ids)) != len(self.expected_evidence_ids):
            raise ValueError("Duplicate expected evidence IDs.")
        return self


def source_key(source: Source) -> tuple:
    return source.page, source.section, source.type, source.label


def known_sources(corpus: Corpus) -> set[tuple]:
    records = [record for record in corpus.chunks.values() if not record["parent_id"]]
    return {source_key(Source.model_validate(source)) for source in _public_sources(records)}


def load_cases(path: Path) -> list[Case]:
    cases = [Case.model_validate(raw) for raw in json.loads(path.read_bytes())]
    if (not cases or len({case.id for case in cases}) != len(cases) or
            len({case.question.casefold() for case in cases}) != len(cases)):
        raise ValueError("The evaluation requires nonempty, unique case IDs and questions.")
    return cases


def validate_evidence(cases: list[Case], corpus: Corpus) -> None:
    valid = known_sources(corpus)
    for case in cases:
        if any(identifier not in corpus.chunks or corpus.canonical_id(identifier) != identifier
               for identifier in case.expected_evidence_ids):
            raise ValueError(f"Case {case.id} uses missing or noncanonical evidence IDs.")
        records = [corpus.chunks[identifier] for identifier in case.expected_evidence_ids]
        found = {source_key(Source.model_validate(source)) for source in _public_sources(records)}
        if not {source_key(source) for source in case.expected_sources} <= found:
            raise ValueError(f"Case {case.id} requires a source not supported by its expected evidence.")
        if not {source_key(source) for source in case.optional_sources} <= valid:
            raise ValueError(f"Case {case.id} uses an unknown optional source.")
