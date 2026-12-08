"""Identify the textbook's visual structure and preserve logical continuations."""

import re
from dataclasses import dataclass, field

from .formulas import Formula, find_formulas
from .layout import Box, Line, PageLayout, bounds
from .normalize import TextNormalizer, display_spans

SECTION = re.compile(r"((?:[1-9]|A)\.\d+)\s+(.+)")
CAPTION = re.compile(r"(Table|Figure) ((?:[1-9]|A)\.\d+\.\d+)\.\s+")
DEFINITION = re.compile(r"Definition ((?:[1-9]|A)\.\d+\.\d+)\b")
EXERCISE = re.compile(r"([1-9]\.\d+)\s+")
LIST_ITEM = re.compile(r"(\d+)\.\s+")
SENTENCE_END = re.compile(r"""[.!?…:;][\s)’”"']*$""")
NON_NARRATIVE = {"layout_text", "table_caption", "figure_caption"}
CALLOUTS = {"chapter_summary", "worked_example"}


@dataclass
class Unit:
    lines: tuple[Line, ...]
    kind: str = ""
    label: str = ""
    formula: Formula | None = None

    @property
    def box(self) -> Box:
        return bounds(line.bbox for line in self.lines)


@dataclass(frozen=True)
class Fragment:
    page: PageLayout
    lines: tuple[Line, ...]

    @property
    def box(self) -> Box:
        return bounds(line.bbox for line in self.lines)

    def to_record(self) -> dict:
        return {
            "pdf_page": self.page.number,
            "printed_page": self.page.printed_page,
            "bbox": self.box,
            "block_ids": list(dict.fromkeys(line.block_id for line in self.lines)),
            "line_ids": [line.id for line in self.lines],
        }


@dataclass
class Content:
    kind: str
    label: str
    section: str
    chapter: str
    fragments: list[Fragment]
    formula: Formula | None = None
    context_ids: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"content-{self.fragments[0].lines[0].id}"

    def to_record(self, normalizer: TextNormalizer) -> dict:
        anchor = self.fragments[0]
        lines = [line for fragment in self.fragments for line in fragment.lines]
        if self.formula:
            content = self.formula.content
        elif self.kind == "layout_text":
            content = "\n".join(display_spans(line.spans) for line in lines)
        else:
            breaks = set()
            if self.kind in CALLOUTS and len(lines) > 1:
                breaks.add(lines[1].id)
            if self.kind == "chapter_summary":
                breaks.update(line.id for line in lines if line.text.startswith("•"))
            if self.kind == "numbered_list":
                breaks.update(line.id for line in lines if LIST_ITEM.match(line.text))
            content = normalizer.prose(lines, break_before=breaks)
        if self.kind == "front_matter_heading" and anchor.page.number == 1:
            content = content.replace("MachineLearning", "Machine Learning")

        locations = [fragment.to_record() for fragment in self.fragments]
        record = {
            "id": self.id,
            "content": content,
            "content_type": self.kind,
            "label": self.label,
            "chapter": self.chapter,
            "section": self.section,
            "pdf_page": anchor.page.number,
            "printed_page": anchor.page.printed_page,
            "bbox": anchor.box,
            "locations": locations,
        }
        if self.formula:
            record["context_record_ids"] = self.context_ids
            record["fraction_path_id"] = self.formula.fraction_path_id
        return record


@dataclass
class Flow:
    chapter: str = ""
    section: str = "Front matter"
    exercises: bool = False


def visual_order(line: Line) -> tuple[float, float]:
    return line.bbox[1], line.bbox[0]


def section_match(lines: tuple[Line, ...]) -> re.Match[str] | None:
    first = lines[0]
    if not first.is_bold or not 13 <= first.first_span.size <= 18:
        return None
    # Mixed italic/bold headings can be split into separate PDF lines at
    # the same height (e.g. the start of section 6.1).
    heading = " ".join(
        line.text for line in lines
        if abs(line.first_span.origin[1] - first.first_span.origin[1]) < 1.5
    )
    return SECTION.fullmatch(heading)


def contains(box: Box, line: Line) -> bool:
    x, y, right, bottom = line.bbox
    return box[0] - 1 <= x and box[1] - 1 <= y and right <= box[2] + 1 and bottom <= box[3] + 1


def blue_callout_borders(page: PageLayout) -> list[Box]:
    # The PDF template draws the blue border as a wide filled rectangle.
    blue = (0.12, 0.31, 0.47)
    return [
        path.bbox
        for path in page.vector_paths
        if path.fill and len(path.fill) == 3
        and all(abs(value - target) < 0.025 for value, target in zip(path.fill, blue))
        and path.bbox[2] - path.bbox[0] > page.width * 0.7
    ]


def chapter_unit(lines: list[Line]) -> Unit | None:
    number = next(
        (line for line in lines if line.first_span.size > 45 and re.fullmatch(r"[1-9A]", line.text)),
        None,
    )
    if number is None:
        return None
    title = [
        line for line in lines
        if line is not number and line.bbox[1] > number.bbox[1]
        and line.is_bold and 22 <= line.first_span.size < 40
    ]
    return Unit((number, *title), "chapter_heading", number.text)


def page_units(page: PageLayout, parent: Content | None) -> list[Unit]:
    lines = sorted(
        (line for block in page.blocks for line in block.lines if line.id not in page.marginalia),
        key=visual_order,
    )
    units = [
        Unit(formula.lines, "formula", formula.label, formula)
        for formula in find_formulas(page, lines)
    ]
    chapter = chapter_unit(lines)
    if chapter:
        units.append(chapter)
    claimed = {line.id for unit in units for line in unit.lines}

    borders = blue_callout_borders(page)
    for line in lines:
        if line.id in claimed or not line.is_bold:
            continue
        if line.text == "Chapter Summary":
            kind, label = "chapter_summary", ""
        elif line.text.startswith("Worked Example:"):
            kind, label = "worked_example", line.text.partition(":")[2].strip()
        else:
            continue
        box = next((box for box in borders if contains(box, line)), None)
        if box is None:
            raise ValueError(f"Callout layout not recognized on PDF page {page.number}.")
        callout_lines = tuple(
            item for item in lines if item.id not in claimed and contains(box, item)
        )
        units.append(Unit(callout_lines, kind, label))
        claimed.update(item.id for item in callout_lines)

    if parent and parent.kind in CALLOUTS and parent.fragments[-1].box[3] >= page.height * 0.90:
        first = next((line for line in lines if line.id not in claimed), None)
        if first and not first.is_bold:
            box = next((box for box in borders if box[1] < page.height * 0.09 and contains(box, first)), None)
            if box:
                tail = tuple(item for item in lines if item.id not in claimed and contains(box, item))
                units.append(Unit(tail, "callout_continuation"))
                claimed.update(item.id for item in tail)

    for block in page.blocks:
        remainder = tuple(
            line for line in block.lines if line.id not in page.marginalia and line.id not in claimed
        )
        if remainder:
            units.append(Unit(remainder))
    return sorted(units, key=lambda unit: (unit.box[1], unit.box[0]))


def is_layout_text(lines: tuple[Line, ...]) -> bool:
    # Preserve right/left cell positions and plot labels as layout, not prose.
    if all(line.first_span.size < 9.5 for line in lines):
        return True
    ordered = sorted(lines, key=lambda line: line.first_span.origin[1])
    for left, right in zip(ordered, ordered[1:]):
        if (
            abs(left.first_span.origin[1] - right.first_span.origin[1]) < 1.5
            and (left.bbox[2] + 3 < right.bbox[0] or right.bbox[2] + 3 < left.bbox[0])
        ):
            return True
    return False


def classify(unit: Unit, flow: Flow, sections: dict[str, str]) -> tuple[str, str, str]:
    first = unit.lines[0]
    if unit.kind == "chapter_heading":
        flow.chapter = unit.label
        flow.section = " ".join(line.text for line in unit.lines)
        flow.exercises = False
        return unit.kind, unit.label, flow.section
    if unit.kind in CALLOUTS:
        section = f"Chapter {flow.chapter} Summary" if unit.kind == "chapter_summary" else flow.section
        return unit.kind, unit.label, section
    if unit.kind == "formula":
        return unit.kind, unit.label, sections.get(unit.label.rsplit(".", 1)[0], flow.section)
    if match := section_match(unit.lines):
        flow.section = sections[match[1]]
        flow.exercises = False
        return "section_heading", match[1], flow.section
    if first.text == "Exercises" and first.is_bold and first.first_span.size >= 13:
        flow.section = f"Chapter {flow.chapter} Exercises"
        flow.exercises = True
        return "section_heading", "", flow.section
    if first.is_bold and (match := CAPTION.match(first.text)):
        kind = f"{match[1].lower()}_caption"
        return kind, f"{match[1]} {match[2]}", sections.get(match[2].rsplit(".", 1)[0], flow.section)
    if first.is_bold and (match := DEFINITION.match(first.text)):
        return "definition", f"Definition {match[1]}", sections.get(match[1].rsplit(".", 1)[0], flow.section)
    if flow.exercises and first.is_bold and (match := EXERCISE.match(first.text)):
        return "exercise", match[1], flow.section
    if not flow.chapter and first.is_bold and first.first_span.size >= 22:
        flow.section = first.text if first.text in {"Preface", "Contents"} else "Cover"
        return "front_matter_heading", "", flow.section
    if not unit.kind and (match := LIST_ITEM.match(first.text)):
        return "numbered_list_item", match[1], flow.section
    kind = "layout_text" if is_layout_text(unit.lines) else "text"
    return kind, "", flow.section


def link_page_break(previous: Content, current: Content) -> bool:
    left = previous.fragments[-1]
    right = current.fragments[0]
    return (
        previous.kind in {"text", "definition", "exercise"}
        and current.kind == "text"
        and previous.section == current.section
        and left.page.number + 1 == right.page.number
        and left.box[3] >= left.page.height * 0.90
        and not SENTENCE_END.search(left.lines[-1].text)
        and right.lines[0].text[0].islower()
        and not right.lines[0].is_bold
    )


def group_lists(records: list[Content]) -> list[Content]:
    grouped: list[Content] = []
    previous_number = 0
    for record in records:
        if record.kind != "numbered_list_item":
            grouped.append(record)
            previous_number = 0
            continue
        number = int(record.label)
        if previous_number and grouped[-1].section == record.section and number == previous_number + 1:
            fragments = grouped[-1].fragments
            for fragment in record.fragments:
                if fragments[-1].page.number == fragment.page.number:
                    fragments[-1] = Fragment(fragment.page, (*fragments[-1].lines, *fragment.lines))
                else:
                    fragments.append(fragment)
        else:
            record.kind = "numbered_list"
            record.label = ""
            grouped.append(record)
        previous_number = number
    return grouped


def link_formula_context(records: list[Content]) -> None:
    for previous, formula in zip(records, records[1:]):
        if formula.kind != "formula" or previous.kind not in {"definition", "text"}:
            continue
        earlier, equation = previous.fragments[-1], formula.fragments[0]
        if earlier.page.number == equation.page.number and previous.section == formula.section:
            if 0 <= equation.box[1] - earlier.box[3] <= 30:
                formula.context_ids.append(previous.id)


def extract_structure(pages: list[PageLayout]) -> list[Content]:
    sections = {
        match[1]: f"{match[1]} {match[2]}"
        for page in pages for block in page.blocks
        if (match := section_match(block.lines))
    }
    flow = Flow()
    records: list[Content] = []
    previous_body = None
    for page in pages:
        first_body = True
        for unit in page_units(page, previous_body):
            fragment = Fragment(page, unit.lines)
            if unit.kind == "callout_continuation" and previous_body:
                previous_body.fragments.append(fragment)
                first_body = False
                continue
            kind, label, section = classify(unit, flow, sections)
            record = Content(kind, label, section, flow.chapter, [fragment], unit.formula)
            if kind in NON_NARRATIVE:
                records.append(record)
                continue
            if first_body and previous_body and link_page_break(previous_body, record):
                previous_body.fragments.append(fragment)
            else:
                records.append(record)
                previous_body = record
            first_body = False
    records = group_lists(records)
    link_formula_context(records)
    return records
