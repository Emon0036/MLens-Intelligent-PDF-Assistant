"""Build and publish the local text and table extraction artifacts."""

import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from .layout import PageLayout, read_page
from .normalize import TextNormalizer
from .structure import extract_structure
from .tables import extract_tables, mark_table_text

TEXTBOOK_PAGES = 48
TEXTBOOK_SHA256 = "0ad5b52fa4b2788ce6e1d288882eab3b000ba5b307be7e7d0881de3834ab954e"
SCHEMA_VERSION = 1


class ExtractionError(Exception):
    """The offline extractor could not build a valid set of artifacts."""


def read_textbook(pdf_path: Path) -> tuple[list[PageLayout], list[dict], str, bytes]:
    try:
        data = pdf_path.read_bytes()
    except OSError as exc:
        raise ExtractionError(f"Cannot read the reference PDF: {pdf_path}. {exc.strerror}") from exc
    checksum = sha256(data).hexdigest()
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise ExtractionError(f"Could not open a valid PDF: {pdf_path}.") from exc

    with document:
        if document.needs_pass:
            raise ExtractionError("The reference PDF is password protected.")
        if document.page_count != TEXTBOOK_PAGES:
            raise ExtractionError(
                f"Expected {TEXTBOOK_PAGES} physical PDF pages; found {document.page_count}."
            )
        if checksum != TEXTBOOK_SHA256:
            raise ExtractionError("The PDF does not match the supplied Machine Learning Essentials textbook.")
        pages = [read_page(page) for page in document]
        return pages, document.get_page_labels(), checksum, data


def inspect_output(pages: list[PageLayout], records: list[dict], normalizer: TextNormalizer) -> dict:
    running = defaultdict(list)
    page_stats = []
    for page in pages:
        for block in page.blocks:
            for line in block.lines:
                if page.marginalia.get(line.id) == "running_header":
                    running[line.text].append(page.number)
        page_stats.append(
            {
                "pdf_page": page.number,
                "printed_page": page.printed_page,
                "text_blocks": len(page.blocks),
                "raster_images": len(page.raster_images),
                "vector_paths": len(page.vector_paths),
            }
        )
    types = Counter(record["content_type"] for record in records)
    return {
        "schema_version": SCHEMA_VERSION,
        "counts": {
            "pdf_pages": len(pages),
            "printed_page_numbers": sum(page.printed_page is not None for page in pages),
            "raw_text_blocks": sum(item["text_blocks"] for item in page_stats),
            "raw_text_lines": sum(len(block.lines) for page in pages for block in page.blocks),
            "content_records": len(records),
            "content_types": dict(sorted(types.items())),
            "raster_images": sum(item["raster_images"] for item in page_stats),
            "vector_paths": sum(item["vector_paths"] for item in page_stats),
            "running_headers": sum(map(len, running.values())),
            "joined_hyphenated_wraps": normalizer.joined_wraps,
            "preserved_hyphenated_wraps": normalizer.preserved_wraps,
        },
        "pages": page_stats,
        "running_headers": [
            {"text": text, "pdf_pages": occurrences, "recurring": len(occurrences) > 1}
            for text, occurrences in sorted(running.items())
        ],
        "captions": [
            {"id": r["id"], "type": r["content_type"], "label": r["label"], "pdf_page": r["pdf_page"]}
            for r in records if r["content_type"] in {"table_caption", "figure_caption"}
        ],
        "numbered_formulas": [
            {"id": r["id"], "label": r["label"], "pdf_page": r["pdf_page"]}
            for r in records if r["content_type"] == "formula"
        ],
        "cross_page_records": [
            {"id": r["id"], "type": r["content_type"], "section": r["section"],
             "pdf_pages": [location["pdf_page"] for location in r["locations"]]}
            for r in records if len(r["locations"]) > 1
        ],
        "limitations": [
            "Table captions link to structured table records. Figure captions do not describe figure internals.",
            "Vector paths include plot marks, table rules, boxes and decorative elements; a path is not a figure.",
            "Numbered equations retain line and span locators. Unnumbered mathematics is not independently inventoried.",
            "Text joins are specific to this edition's layout; uncertain line-end hyphens are retained.",
        ],
    }


def serialize_output(
    directory: Path, outputs: dict[str, object], manifest: dict, images: dict[str, bytes]
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".extraction-", dir=directory) as temp_directory:
        staged = Path(temp_directory)
        files = {
            filename: (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
            for filename, payload in outputs.items()
        }
        files.update(images)
        for filename, data in files.items():
            path = staged / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        manifest["output_sha256"] = {name: sha256(data).hexdigest() for name, data in files.items()}
        manifest_path = staged / "document_manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        # The manifest is the last file published. Its checksums let a reader
        # detect an interrupted write, rather than consuming a mixed generation.
        for filename in [*files, manifest_path.name]:
            target = directory / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            (staged / filename).replace(target)


def extract_textbook(pdf_path: Path, output_directory: Path) -> dict:
    pages, page_labels, checksum, pdf_bytes = read_textbook(pdf_path)
    normalizer = TextNormalizer(
        line for page in pages for block in page.blocks for line in block.lines
        if line.id not in page.marginalia
    )
    try:
        records = [record.to_record(normalizer) for record in extract_structure(pages)]
        tables, images = extract_tables(pdf_bytes, pages, records)
        mark_table_text(records, tables)
    except ValueError as exc:
        raise ExtractionError(f"Unexpected textbook layout: {exc}") from exc

    by_page = defaultdict(list)
    assigned_lines: Counter[str] = Counter()
    for order, record in enumerate(records, start=1):
        record["reading_order"] = order
        for location in record["locations"]:
            assigned_lines.update(location["line_ids"])
            bbox = location["bbox"]
            by_page[location["pdf_page"]].append((bbox[1], bbox[0], record["id"]))
    content_lines = {
        line.id for page in pages for block in page.blocks for line in block.lines
        if line.id not in page.marginalia
    }
    if assigned_lines.keys() != content_lines or any(count != 1 for count in assigned_lines.values()):
        raise ExtractionError("The structured output does not account for each non-margin text line exactly once.")

    report = inspect_output(pages, records, normalizer)
    report["counts"]["structured_tables"] = len(tables)
    report["counts"]["verified_tables"] = sum(
        table["verification_status"] == "verified_against_pdf" for table in tables
    )
    report["counts"]["flattened_table_records"] = sum(
        len(table["duplicate_text_record_ids"]) for table in tables
    )
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "document_id": "machine-learning-essentials",
        "source": {
            "filename": pdf_path.name,
            "sha256": checksum,
            "pdf_page_count": len(pages),
            "pdf_page_labels": page_labels,
        },
        "extractor": {"name": "PyMuPDF", "version": pymupdf.VersionBind},
        "coordinates": "PDF points [x0, y0, x1, y1], measured from the top-left",
        "scope": "Offline structured text, tables, and PDF layout inspection",
    }
    outputs = {
        "pages.json": [
            page.to_record([record_id for _, _, record_id in sorted(by_page[page.number])])
            for page in pages
        ],
        "text.json": records,
        "tables.json": tables,
        "inspection_report.json": report,
    }
    serialize_output(output_directory, outputs, manifest, images)
    return report
