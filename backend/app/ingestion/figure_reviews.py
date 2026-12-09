"""Schema and local-file handling for human-reviewed figure descriptions."""

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..config import PROJECT_ROOT
from .artifacts import write_json
from .figure_layout import FIGURE_PAGES
from .figure_vision import VisionDescription

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class FigureReviewEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    replacement: VisionDescription | None = None
    corrections: dict[str, object] | None = None
    model_description_sha256: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_review(self):
        if self.replacement is not None and self.corrections is not None:
            raise ValueError("A review entry cannot contain both a replacement and corrections.")
        if self.corrections is not None:
            if self.model_description_sha256 is None:
                raise ValueError("Corrections require the hash of the generated description.")
            unknown = set(self.corrections) - set(VisionDescription.model_fields)
            if unknown:
                raise ValueError("A review entry contains an unknown description field.")
        if self.model_description_sha256 is not None and not _SHA256.fullmatch(self.model_description_sha256):
            raise ValueError("The generated-description hash must be a SHA-256 digest.")
        return self


class FigureReviewLedger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crop_sha256: dict[str, str] = Field(default_factory=dict)
    descriptions: dict[str, FigureReviewEntry] = Field(default_factory=dict)

    @field_validator("crop_sha256")
    @classmethod
    def validate_crop_hashes(cls, hashes: dict[str, str]) -> dict[str, str]:
        for number, image_hash in hashes.items():
            if number not in FIGURE_PAGES or not _SHA256.fullmatch(image_hash):
                raise ValueError("The ledger contains an unknown figure or invalid crop SHA-256.")
        return hashes

    @field_validator("descriptions")
    @classmethod
    def validate_figure_numbers(cls, descriptions: dict[str, FigureReviewEntry]) -> dict[str, FigureReviewEntry]:
        if set(descriptions) - set(FIGURE_PAGES):
            raise ValueError("The ledger contains an unknown figure number.")
        return descriptions

    @model_validator(mode="after")
    def require_crop_review_for_description(self):
        reviewed = {
            number for number, entry in self.descriptions.items()
            if entry.replacement is not None or entry.corrections is not None
        }
        if reviewed - set(self.crop_sha256):
            raise ValueError("A description review must include its visually checked crop hash.")
        return self


def resolve_ledger_path(path: Path) -> Path:
    return path if path.is_absolute() else PROJECT_ROOT / path


def _empty_ledger(figure_numbers: list[str] | None = None) -> dict:
    return FigureReviewLedger(
        descriptions={number: FigureReviewEntry() for number in figure_numbers or []},
    ).model_dump(mode="json", exclude_none=True)


def load_figure_review_ledger(path: Path) -> dict:
    resolved = resolve_ledger_path(path)
    try:
        content = resolved.read_bytes()
    except FileNotFoundError:
        return _empty_ledger()
    try:
        ledger = FigureReviewLedger.model_validate(json.loads(content))
    except (UnicodeDecodeError, ValueError, TypeError, ValidationError):
        raise ValueError("The local figure review ledger is invalid.") from None
    return ledger.model_dump(mode="json")


def initialize_figure_review_ledger(path: Path, figure_numbers: list[str]) -> Path:
    resolved = resolve_ledger_path(path)
    if resolved.exists():
        raise FileExistsError("A figure review ledger already exists; it was not overwritten.")
    if set(figure_numbers) != set(FIGURE_PAGES):
        raise ValueError("Cannot initialize a ledger from an incomplete figure inventory.")
    write_json(resolved, _empty_ledger(figure_numbers))
    return resolved
