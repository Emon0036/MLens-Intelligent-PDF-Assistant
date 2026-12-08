"""Verify numeric operands against occurrences in question/evidence text."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from unicodedata import normalize

from .operations import CalculationError

_NUMBER = re.compile(
    r"(?<![\w.])[-+]?(?:\d{1,3}(?:[, ]\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?"
    r"(?![\d]|\.\d)|(?<![\w.])[-+]?\.\d+(?:[eE][+-]?\d+)?(?![\d]|\.\d)"
)
_UNITS = (
    ("percent", re.compile(r"\s*(?:%|percent\b|per\s+cent\b)")),
    ("m2", re.compile(r"\s*(?:m\s*\^?\s*2\b|square\s+met(?:er|re)s?\b)")),
    ("years", re.compile(r"[\s-]*(?:years?|yrs?)\b")),
    ("different_area", re.compile(r"\s*(?:ft\s*\^?\s*2\b|sq\.?\s*(?:ft|feet)\b|square\s+(?:feet|foot|yards?)\b)")),
    ("different_age", re.compile(r"[\s-]*(?:months?|weeks?|days?|decades?)\b")),
    ("thousand_dollars", re.compile(r"\s*(?:thousand\s+dollars?|k\s+dollars?)\b")),
    ("dollars", re.compile(r"\s*(?:dollars?|usd)\b")),
    ("bits", re.compile(r"\s*bits?\b")),
)


@dataclass(frozen=True)
class Occurrence:
    value: Decimal
    unit: str


def number_occurrences(text: str) -> list[Occurrence]:
    normalized = normalize("NFKC", text).casefold().replace("−", "-").replace("–", "-")
    occurrences = []
    for match in _NUMBER.finditer(normalized):
        suffix = normalized[match.end():]
        match_unit = next((unit for unit, pattern in _UNITS if pattern.match(suffix)), "")
        # Do not match the numeric prefix of an identifier such as kNN40,
        # an exponent written without a value, or a currency abbreviation.
        if not match_unit and suffix and suffix[0].isalnum():
            continue
        if not match_unit and normalized[:match.start()].rstrip().endswith("$"):
            match_unit = "dollars"
        try:
            value = Decimal(match.group().replace(",", "").replace(" ", ""))
        except InvalidOperation:
            continue
        if value.is_finite():
            occurrences.append(Occurrence(value, match_unit))
    return occurrences


def _leaves(value):
    if isinstance(value, list):
        for item in value:
            yield from _leaves(item)
    else:
        yield Decimal(str(value))


def verified_units(name: str, value, expected_unit: str, text: str) -> set[str]:
    """Require ordered, distinct occurrences within an operand; return explicit units."""
    probability = "probability" in expected_unit
    physical_unit = normalize("NFKC", expected_unit).casefold().replace(" ", "")
    required = physical_unit if physical_unit in {"m2", "years"} else ""
    occurrences = iter(number_occurrences(text))
    found_units = set()
    for leaf in _leaves(value):
        wrong_unit = False
        for occurrence in occurrences:
            parsed = (
                occurrence.value / Decimal(100)
                if occurrence.unit == "percent" and probability else occurrence.value
            )
            if parsed != leaf:
                continue
            allowed = (
                occurrence.unit == required if required else
                occurrence.unit in {"", "percent"} if probability else
                occurrence.unit in {"", "dollars", "thousand_dollars"} if expected_unit in {"target units", "target units squared"} else
                occurrence.unit in {"", "bits"} if expected_unit == "impurity units" else
                not occurrence.unit
            )
            if allowed:
                found_units.add(occurrence.unit)
                break
            wrong_unit = True
        else:
            if wrong_unit:
                raise CalculationError(f"Provide {name} in the textbook's stated unit: {expected_unit}.")
            return set()
    return found_units
