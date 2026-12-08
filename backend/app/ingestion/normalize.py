"""Conservative, source-auditable cleanup for this textbook's text."""

import re
from collections.abc import Iterable

import pymupdf

from .layout import Line, Span

WORD = r"[^\W\d_]+"
LEFT_WRAP = re.compile(rf"({WORD})([-\u00ad])$")
RIGHT_WRAP = re.compile(rf"^({WORD})")
WORD_FORMS = re.compile(rf"{WORD}(?:-{WORD})*")
SUPERSCRIPT_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")

# Reviewed word wraps whose complete forms do not occur elsewhere in the PDF.
# Uncertain wraps, including meaningful compounds, keep their hyphen.
REVIEWED_JOINS = frozenset(
    {"bottleneck", "contrastive", "contributes", "interactions", "symmetric"}
)


def display_spans(spans: Iterable[Span], *, formula: bool = False) -> str:
    spans = list(spans)
    nominal_size = max((span.size for span in spans if span.text.strip()), default=0)
    parts = []
    raised = []
    for span in spans:
        if (
            span.text.strip()
            and span.flags & pymupdf.TEXT_FONT_SUPERSCRIPT
            and span.size < nominal_size * 0.88
            and (formula or span.text.strip().isascii() and span.text.strip().isdigit())
        ):
            raised.append(span.text.strip())
            continue
        if raised:
            parts.append(format_superscript("".join(raised)))
            raised.clear()
        parts.append(span.text)
    if raised:
        parts.append(format_superscript("".join(raised)))
    return "".join(parts).strip()


def format_superscript(text: str) -> str:
    if text.isascii() and text.isdigit():
        return text.translate(SUPERSCRIPT_DIGITS)
    return f"^({text})"


class TextNormalizer:
    def __init__(self, lines: Iterable[Line]) -> None:
        self.vocabulary = {
            word.casefold() for line in lines for word in WORD_FORMS.findall(line.text)
        }
        self.joined_wraps = 0
        self.preserved_wraps = 0

    def prose(
        self,
        lines: Iterable[Line],
        *,
        break_before: set[str] | None = None,
    ) -> str:
        return self.reflow(
            (display_spans(line.spans), bool(break_before and line.id in break_before))
            for line in lines
        )

    def reflow(
        self, lines: Iterable[tuple[str, bool]], *, join_wrapped_en_dash: bool = False
    ) -> str:
        parts: list[str] = []
        previous = ""
        for current, paragraph_break in lines:
            if not parts:
                parts.append(current)
            elif paragraph_break:
                parts.extend(("\n", current))
            else:
                left = LEFT_WRAP.search(previous)
                right = RIGHT_WRAP.match(current)
                if join_wrapped_en_dash and previous.endswith("–") and right and right[1][0].islower():
                    parts.append(current)
                elif left and right and right[1][0].islower():
                    joined = (left[1] + right[1]).casefold()
                    hyphenated = f"{left[1]}-{right[1]}".casefold()
                    if left[2] == "\u00ad" or (
                        hyphenated not in self.vocabulary
                        and (joined in self.vocabulary or joined in REVIEWED_JOINS)
                    ):
                        parts[-1] = parts[-1][:-1]
                        self.joined_wraps += 1
                    else:
                        self.preserved_wraps += 1
                    parts.append(current)
                else:
                    parts.extend((" ", current))
            previous = current
        return "".join(parts)
