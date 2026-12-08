"""Extract, reconcile and publish complete tables from the approved textbook."""

import json
import re
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unicodedata import normalize

import pdfplumber
import pymupdf

from .layout import Line, PageLayout, bounds, coordinates
from .normalize import TextNormalizer, display_spans
from .table_grid import CellSpan, TableGrid, baseline_groups, lines_in_box, locate_grid

TABLE_PAGES = {
    "1.2.1": 6, "1.3.1": 7, "2.3.1": 13, "3.5.1": 18, "4.4.1": 22,
    "5.3.1": 25, "5.3.2": 26, "5.5.1": 28, "6.1.1": 30, "6.2.1": 31,
    "7.2.1": 35, "7.3.1": 36, "8.2.1": 40, "9.3.1": 46, "A.1.1": 47,
}
RULES_PATH = Path(__file__).with_name("table_rules.json")


def find_captions(records: list[dict]) -> dict[str, dict]:
    candidates = [record for record in records if record["content_type"] == "table_caption"]
    captions = {record["label"].removeprefix("Table "): record for record in candidates}
    if len(candidates) != len(captions) or {
        number: record["pdf_page"] for number, record in captions.items()
    } != TABLE_PAGES:
        raise ValueError("numbered table captions did not match the expected textbook inventory")
    return captions


def read_engine_grids(
    mupdf_page: pymupdf.Page, plumber_page: pdfplumber.page.Page, grid: TableGrid
) -> tuple[list[list], list[list]]:
    x0, y0, x1, y1 = grid.bbox
    clip = (x0 - 1, y0 - 1, x1 + 1, y1 + 1)
    settings = {
        "vertical_strategy": "explicit", "horizontal_strategy": "explicit",
        "snap_tolerance": 1, "join_tolerance": 1, "intersection_tolerance": 1,
        "text_x_tolerance": 2, "text_y_tolerance": 2,
    }
    plumber = plumber_page.crop(clip).extract_table({
        **settings,
        "explicit_vertical_lines": list(grid.column_edges),
        "explicit_horizontal_lines": list(grid.row_edges),
    })
    mupdf = mupdf_page.find_tables(
        clip=clip, vertical_lines=list(grid.column_edges), horizontal_lines=list(grid.row_edges),
        **settings,
    ).tables
    if len(mupdf) != 1 or plumber is None:
        raise ValueError("the explicit table grid was not recovered by both parsers")
    recovered = mupdf[0].extract()
    rows, columns = grid.shape
    if any(len(matrix) != rows or any(len(line) != columns for line in matrix)
           for matrix in (plumber, recovered)):
        raise ValueError("the parsers returned different dimensions from the explicit grid")
    return plumber, recovered


def positioned_text(lines: list[Line]) -> list[str]:
    return [
        " ".join(display_spans(line.spans) for line in sorted(row, key=lambda item: item.bbox[0]))
        for row in baseline_groups(lines)
    ]


def comparable(text: str | None) -> str:
    # Only used for comparison: allow missing PDF word spaces and flattened
    # superscript digits. Output is taken from the positioned source spans.
    return re.sub(r"\s+", "", normalize("NFKC", text or ""))


def assemble_cells(
    page: PageLayout, grid: TableGrid, engine_grids: tuple[list[list], list[list]],
    normalizer: TextNormalizer,
) -> tuple[list[list], list[list], list[dict], list[dict], list[str]]:
    row_count, column_count = grid.shape
    plumber, mupdf = engine_grids
    merged = {(span.row, span.column): span for span in grid.merged_cells}
    covered = {position for span in grid.merged_cells for position in span.positions()} - merged.keys()
    values = [[None for _ in range(column_count)] for _ in range(row_count)]
    originals = [[None for _ in range(column_count)] for _ in range(row_count)]
    merged_records = []
    disagreements = []
    assigned = set()
    for row in range(row_count):
        for column in range(column_count):
            position = row, column
            if position in covered:
                continue
            span = merged.get(position, CellSpan(*position))
            box = grid.cell_bbox(span)
            lines = lines_in_box(page, box)
            ids = {line.id for line in lines}
            if assigned & ids:
                raise ValueError("source text was assigned to more than one cell")
            assigned.update(ids)
            raw = positioned_text(lines)
            source = "\n".join(raw)
            value = normalizer.reflow(((line, False) for line in raw), join_wrapped_en_dash=True)
            values[row][column] = value
            originals[row][column] = raw
            if position in merged:
                if not value:
                    raise ValueError("the reviewed merged cell has no visible source text")
                merged_records.append({
                    "row": row, "column": column,
                    "row_span": span.row_span, "column_span": span.column_span,
                    "text": value, "bbox": coordinates(bounds(line.bbox for line in lines)),
                })
                continue
            observed = plumber[row][column], mupdf[row][column]
            if comparable(source) not in {comparable(text) for text in observed}:
                raise ValueError(f"neither parser matched the positioned source text at row {row + 1}, column {column + 1}")
            if (observed[0] or "").strip() != (observed[1] or "").strip():
                disagreements.append({"row": row, "column": column, "resolution": "positioned PDF spans"})
    if assigned != {line.id for line in lines_in_box(page, grid.bbox)}:
        raise ValueError("the table grid left some visible source text unassigned")
    return values, originals, merged_records, disagreements, sorted(assigned)


def build_views(
    values: list[list], originals: list[list], grid: TableGrid, row_header_columns: tuple[int, ...],
) -> tuple[list, list, list, list]:
    headers = values[:grid.header_row_count]
    _, columns = grid.shape
    expanded = [row.copy() for row in values]
    for span in grid.merged_cells:
        for row, column in span.positions():
            expanded[row][column] = values[span.row][span.column]
    paths = [
        list(dict.fromkeys(row[column] for row in expanded[:grid.header_row_count] if row[column]))
        for column in range(columns)
    ]
    rows = []
    for position, cells in enumerate(values[grid.header_row_count:], start=grid.header_row_count):
        row_path = []
        for column in row_header_columns:
            value = expanded[position][column]
            if value:
                heading = " / ".join(paths[column])
                row_path.append(f"{heading}: {value}" if heading else value)
        rows.append({
            "row_number": position - grid.header_row_count + 1,
            "label": " / ".join(row_path),
            "row_header_path": row_path,
            "cells": cells,
            "source_lines": originals[position],
        })
    return headers, paths, rows, expanded[grid.header_row_count:]


def pipe_row(cells: list) -> str:
    escaped = [(cell or "").replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>") for cell in cells]
    return "| " + " | ".join(escaped) + " |"


def render_representations(
    caption: str, paths: list[list[str]], rows: list[dict], expanded_rows: list[list],
) -> tuple[str, str]:
    headings = [" / ".join(path) for path in paths]
    markdown = [caption, "", pipe_row(headings), pipe_row(["---"] * len(headings))]
    searchable = [caption]
    for row, expanded in zip(rows, expanded_rows, strict=True):
        markdown.append(pipe_row(expanded))
        context = row["label"] or f"Row {row['row_number']}"
        for index, (heading, value) in enumerate(zip(headings, row["cells"]), start=1):
            if value is not None:
                column = heading or f"Column {index} (unlabeled in PDF)"
                searchable.append(f"{context} | {column}: {value if value else '[blank in PDF]'}")
    return "\n".join(markdown), "\n".join(searchable)


def review_digest(table: dict) -> str:
    content = {
        "number": table["number"],
        "caption": table["caption"],
        "pdf_page": table["pdf_page"],
        "section": table["section"],
        "bbox": table["bbox"],
        "header_rows": table["header_rows"],
        "column_header_paths": table["column_header_paths"],
        "merged_cells": table["merged_cells"],
        "rows": [row["cells"] for row in table["rows"]],
    }
    encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256(encoded).hexdigest()


def build_table(
    number: str, caption: dict, layout: PageLayout, mupdf_page: pymupdf.Page,
    plumber_page: pdfplumber.page.Page, normalizer: TextNormalizer, rules: dict,
) -> tuple[dict, bytes]:
    grid = locate_grid(layout, tuple(caption["bbox"]), rules["layout_corrections"].get(number))
    matrices = read_engine_grids(mupdf_page, plumber_page, grid)
    values, originals, merged, disagreements, line_ids = assemble_cells(layout, grid, matrices, normalizer)
    row_header_columns = (0, 1) if number in {"5.3.1", "5.5.1"} else (0,)
    headers, paths, rows, expanded = build_views(values, originals, grid, row_header_columns)
    markdown, searchable = render_representations(caption["content"], paths, rows, expanded)
    x0, _, x1, y1 = grid.bbox
    cap_x0, cap_y0, cap_x1, _ = caption["bbox"]
    crop_box = (min(x0, cap_x0) - 5, cap_y0 - 5, max(x1, cap_x1) + 5, y1 + 5)
    png = mupdf_page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5), clip=crop_box, alpha=False).tobytes("png")
    table_id = f"table-{number}"
    record = {
        "id": table_id,
        "type": "table",
        "number": number,
        "label": caption["label"],
        "caption": caption["content"],
        "pdf_page": layout.number,
        "printed_page": layout.printed_page,
        "section": caption["section"],
        "bbox": coordinates(grid.bbox),
        "caption_bbox": caption["bbox"],
        "caption_record_id": caption["id"],
        "column_headings": [path[-1] if path else "" for path in paths],
        "column_header_paths": paths,
        "header_rows": headers,
        "header_source_lines": originals[:grid.header_row_count],
        "row_header_columns": row_header_columns,
        "merged_cells": merged,
        "rows": rows,
        "markdown": markdown,
        "searchable_content": searchable,
        "region_image": f"table_images/{table_id}.png",
        "source_line_ids": line_ids,
        "extraction_method": {
            "layout": "reviewed_geometry" if grid.correction else "caption_anchored_rules_and_text",
            "engines": ["pdfplumber", "PyMuPDF"],
            "layout_correction": grid.correction,
            "engine_disagreements": disagreements,
        },
    }
    digest = review_digest(record)
    record["verification_status"] = (
        "verified_against_pdf" if digest == rules["visual_review_digests"].get(number) else "needs_visual_review"
    )
    record["review_digest"] = digest
    return record, png


def extract_tables(
    pdf_bytes: bytes, pages: list[PageLayout], records: list[dict],
) -> tuple[list[dict], dict[str, bytes]]:
    captions = find_captions(records)
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    normalizer = TextNormalizer(
        line for page in pages for block in page.blocks for line in block.lines
        if line.id not in page.marginalia
    )
    tables = []
    images = {}
    with (
        pymupdf.open(stream=pdf_bytes, filetype="pdf") as mupdf_doc,
        pdfplumber.open(BytesIO(pdf_bytes)) as plumber_doc,
    ):
        for number, page_number in TABLE_PAGES.items():
            index = page_number - 1
            try:
                record, png = build_table(
                    number, captions[number], pages[index], mupdf_doc[index],
                    plumber_doc.pages[index], normalizer, rules,
                )
            except ValueError as exc:
                raise ValueError(f"Table {number} (PDF page {page_number}): {exc}") from exc
            tables.append(record)
            images[record["region_image"]] = png
    return tables, images


def mark_table_text(records: list[dict], tables: list[dict]) -> None:
    line_tables = {}
    caption_tables = {}
    for table in tables:
        caption_tables[table["caption_record_id"]] = table
        table["duplicate_text_record_ids"] = []
        table["partially_overlapping_text_record_ids"] = []
        for line_id in table["source_line_ids"]:
            line_tables[line_id] = table
    for record in records:
        if table := caption_tables.get(record["id"]):
            record["table_overlaps"] = [{"table_id": table["id"], "role": "caption"}]
            record["exclude_from_general_text"] = True
            continue
        line_ids = [line_id for location in record["locations"] for line_id in location["line_ids"]]
        shared = defaultdict(list)
        for line_id in line_ids:
            if table := line_tables.get(line_id):
                shared[table["id"]].append(line_id)
        if not shared:
            continue
        fully_covered = sum(map(len, shared.values())) == len(line_ids)
        record["exclude_from_general_text"] = fully_covered
        record["table_overlaps"] = []
        for table_id, overlapping in shared.items():
            table = line_tables[overlapping[0]]
            key = "duplicate_text_record_ids" if fully_covered else "partially_overlapping_text_record_ids"
            table[key].append(record["id"])
            record["table_overlaps"].append({
                "table_id": table_id, "role": "duplicate" if fully_covered else "partial",
                "line_ids": overlapping,
            })
