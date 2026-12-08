"""Group numbered display equations and recover simple stacked fractions."""

import re
from dataclasses import dataclass

from .layout import Line, PageLayout, Span
from .normalize import display_spans

NUMBERED_FORMULA = re.compile(r"\(((?:[1-9]|A)\.\d+\.\d+)\)")


@dataclass(frozen=True)
class Formula:
    label: str
    lines: tuple[Line, ...]
    content: str
    fraction_path_id: str | None


def render_fraction(
    spans: list[Span], page: PageLayout, label: Line
) -> tuple[str, str] | None:
    label_baseline = label.first_span.origin[1]
    for path in page.vector_paths:
        left, y, right, bottom = path.bbox
        if (
            not path.is_line or bottom - y > 0.2 or right - left < 12
            or abs(y - label_baseline) > 5 or right >= label.bbox[0]
        ):
            continue
        # A horizontal stroke is only a fraction bar if glyphs fit within
        # it both above and below. Keep all other spans outside the fraction.
        numerator, denominator, prefix, suffix = [], [], [], []
        for span in spans:
            if span.bbox[0] >= left - 0.6 and span.bbox[2] <= right + 0.6:
                group = numerator if span.origin[1] < y else denominator
            else:
                group = prefix if span.origin[0] < left else suffix
            group.append(span)
        top = display_spans(numerator, formula=True)
        bottom_text = display_spans(denominator, formula=True)
        if top and bottom_text:
            lead = display_spans(prefix, formula=True)
            tail = display_spans(suffix, formula=True)
            return f"{lead} ({top}) / ({bottom_text}){tail}".strip(), path.id
    return None


def find_formulas(page: PageLayout, lines: list[Line]) -> list[Formula]:
    formulas = []
    for label in lines:
        match = NUMBERED_FORMULA.fullmatch(label.text)
        if not match or label.bbox[0] < page.width * 0.8:
            continue
        baseline = label.first_span.origin[1]
        candidates = tuple(
            line for line in lines
            if line != label and line.direction == (1.0, 0.0)
            and line.bbox[0] < label.bbox[0]
            and abs(line.first_span.origin[1] - baseline) <= 9
        )
        if not candidates:
            continue
        spans = [span for line in candidates for span in line.spans]
        fraction = render_fraction(spans, page, label)
        if fraction:
            content, path_id = fraction
        else:
            ordered = sorted(candidates, key=lambda line: (line.bbox[1], line.bbox[0]))
            content = "\n".join(display_spans(line.spans, formula=True) for line in ordered)
            path_id = None
        formulas.append(Formula(match[1], (*candidates, label), content, path_id))
    return formulas
