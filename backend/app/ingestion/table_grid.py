"""Locate caption-anchored tables and derive an explicit extraction grid."""

from bisect import bisect_right
from dataclasses import dataclass

from .layout import Box, Line, PageLayout

COLUMN_GAP = 7.0  # Wider than justified word spacing, narrower than the table gutters.


@dataclass(frozen=True)
class CellSpan:
    row: int
    column: int
    row_span: int = 1
    column_span: int = 1

    def positions(self):
        for row in range(self.row, self.row + self.row_span):
            for column in range(self.column, self.column + self.column_span):
                yield row, column


@dataclass(frozen=True)
class TableGrid:
    column_edges: tuple[float, ...]
    row_edges: tuple[float, ...]
    header_row_count: int = 1
    merged_cells: tuple[CellSpan, ...] = ()
    correction: str | None = None

    @property
    def bbox(self) -> Box:
        return self.column_edges[0], self.row_edges[0], self.column_edges[-1], self.row_edges[-1]

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.row_edges) - 1, len(self.column_edges) - 1

    def cell_bbox(self, span: CellSpan) -> Box:
        return (
            self.column_edges[span.column], self.row_edges[span.row],
            self.column_edges[span.column + span.column_span],
            self.row_edges[span.row + span.row_span],
        )


def lines_in_box(page: PageLayout, box: Box) -> list[Line]:
    left, top, right, bottom = box
    return [
        line for block in page.blocks for line in block.lines
        if line.id not in page.marginalia
        and left <= (line.bbox[0] + line.bbox[2]) / 2 < right
        and top <= (line.bbox[1] + line.bbox[3]) / 2 < bottom
    ]


def ordinary_rules(page: PageLayout, caption: Box) -> tuple[Box, Box, Box]:
    caption_center = (caption[0] + caption[2]) / 2
    rules = sorted(
        (
            path.bbox for path in page.vector_paths
            if path.is_line and path.bbox[3] - path.bbox[1] < 0.2
            and path.bbox[2] - path.bbox[0] >= 120
            and caption[3] < path.bbox[1] < caption[3] + 220
            and path.bbox[0] < caption_center < path.bbox[2]
        ),
        key=lambda box: box[1],
    )
    if not rules or rules[0][1] - caption[3] > 24:
        raise ValueError("no top rule found near the caption")
    top = rules[0]
    matching = [
        rule for rule in rules
        if abs(rule[0] - top[0]) < 1 and abs(rule[2] - top[2]) < 1
    ]
    if len(matching) != 3:
        raise ValueError(f"expected top, header and bottom rules; found {len(matching)}")
    return matching[0], matching[1], matching[2]


def column_edges(lines: list[Line], left: float, right: float) -> tuple[float, ...]:
    intervals: list[tuple[float, float]] = []
    for x0, _, x1, _ in sorted(line.bbox for line in lines):
        if intervals and x0 <= intervals[-1][1] + COLUMN_GAP:
            previous_left, previous_right = intervals[-1]
            intervals[-1] = previous_left, max(previous_right, x1)
        else:
            intervals.append((x0, x1))
    if len(intervals) < 2:
        raise ValueError("table gutters could not be separated")
    return (
        left,
        *((a[1] + b[0]) / 2 for a, b in zip(intervals, intervals[1:])),
        right,
    )


def baseline_groups(lines: list[Line]) -> list[list[Line]]:
    bands: list[list[Line]] = []
    for line in sorted(lines, key=lambda item: item.first_span.origin[1]):
        if bands and abs(line.first_span.origin[1] - bands[-1][0].first_span.origin[1]) <= 1:
            bands[-1].append(line)
        else:
            bands.append([line])
    return bands


def ordinary_grid(page: PageLayout, caption: Box) -> TableGrid:
    top_rule, header_rule, bottom_rule = ordinary_rules(page, caption)
    left, top, right, bottom = top_rule[0] - 3, top_rule[1], top_rule[2] + 3, bottom_rule[1]
    header = header_rule[1]
    lines = lines_in_box(page, (left, top, right, bottom))
    columns = column_edges(lines, left, right)
    column_count = len(columns) - 1
    row_separators = [top, header]
    previous_band: list[Line] = []
    for band in baseline_groups([line for line in lines if line.first_span.origin[1] > header]):
        occupied = {
            bisect_right(columns, (line.bbox[0] + line.bbox[2]) / 2) - 1
            for line in band
        }
        # A new logical row in this edition begins in the stub and a majority
        # of columns. The appendix can wrap the stub and last column together.
        row_start = 0 in occupied and len(occupied) > column_count / 2
        if not previous_band and not row_start:
            raise ValueError("the first body row could not be identified")
        if previous_band and row_start:
            gap_start = max(line.bbox[3] for line in previous_band)
            gap_end = min(line.bbox[1] for line in band)
            if gap_end < gap_start:
                raise ValueError("adjacent body rows overlap")
            row_separators.append((gap_start + gap_end) / 2)
        previous_band = band
    if not previous_band:
        raise ValueError("no body rows found below the header")
    return TableGrid(columns, (*row_separators, bottom))


def locate_grid(page: PageLayout, caption: Box, correction: dict | None) -> TableGrid:
    if correction is None:
        return ordinary_grid(page, caption)
    if page.number != correction["pdf_page"]:
        raise ValueError("reviewed layout correction does not match the caption page")
    grid = TableGrid(
        tuple(correction["column_edges"]),
        tuple(correction["row_edges"]),
        correction["header_row_count"],
        tuple(CellSpan(**span) for span in correction["merged_cells"]),
        correction["reason"],
    )
    if not 0 < grid.row_edges[0] - caption[3] <= 24:
        raise ValueError("reviewed grid no longer adjoins its caption")
    return grid
