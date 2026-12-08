"""Load only the verified textbook artifacts and keep their physical locators."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .extract import TEXTBOOK_PAGES, TEXTBOOK_SHA256
from .figure_layout import FIGURE_PAGES
from .tables import TABLE_PAGES

REVIEWED_DESCRIPTIONS = {"manually_checked", "corrected"}


def load_json(path: Path):
    return json.loads(path.read_bytes())


@dataclass
class Sources:
    text: list[dict]
    tables: list[dict]
    figures: list[dict]
    pdf_sha256: str
    input_sha256: dict[str, str]

    @property
    def by_id(self) -> dict[str, dict]:
        return {record["id"]: record for record in [*self.text, *self.tables, *self.figures]}


def source_references(record: dict) -> list[dict]:
    kind = record.get("type", "formula" if record.get("content_type") == "formula" else "text")
    return [
        {
            "record_id": record["id"],
            "type": kind,
            "pdf_page": location["pdf_page"],
            "printed_page": location.get("printed_page"),
            "section": record["section"],
            "label": record.get("label", "") if kind in {"table", "figure"} else "",
            "bbox": location.get("bbox"),
            **({"caption_bbox": record["caption_bbox"]} if "caption_bbox" in record else {}),
        }
        for location in record.get("locations") or [
            {key: record.get(key) for key in ("pdf_page", "printed_page", "bbox")}
        ]
    ]


def load_sources(extracted_dir: Path, pdf: Path) -> Sources:
    manifest = load_json(extracted_dir / "document_manifest.json")
    pdf_hash = sha256(pdf.read_bytes()).hexdigest()
    if not pdf_hash == TEXTBOOK_SHA256 == manifest["source"]["sha256"]:
        raise ValueError("The extraction manifest and the supplied textbook do not match.")
    if manifest["source"]["pdf_page_count"] != TEXTBOOK_PAGES:
        raise ValueError("Unexpected physical page count in the extraction manifest.")
    actual_hashes = {}
    for name in ("text.json", "tables.json", "figures.json", "figure_verification_report.json"):
        actual_hashes[name] = sha256((extracted_dir / name).read_bytes()).hexdigest()
    for name in ("text.json", "tables.json"):
        if actual_hashes[name] != manifest["output_sha256"][name]:
            raise ValueError(f"Stale or damaged {name}; regenerate the extraction artifacts.")
    figure_report = load_json(extracted_dir / "figure_verification_report.json")
    if figure_report["source_sha256"] != pdf_hash:
        raise ValueError("The figure verification report belongs to a different PDF.")
    sources = Sources(
        load_json(extracted_dir / "text.json"),
        load_json(extracted_dir / "tables.json"),
        load_json(extracted_dir / "figures.json"),
        pdf_hash,
        actual_hashes,
    )
    by_id = sources.by_id
    if len(by_id) != len(sources.text) + len(sources.tables) + len(sources.figures):
        raise ValueError("Duplicate source record IDs.")
    for rows, expected, kind in (
        (sources.tables, TABLE_PAGES, "table"), (sources.figures, FIGURE_PAGES, "figure")
    ):
        if len(rows) != len(expected) or {row["number"]: row["pdf_page"] for row in rows} != expected:
            raise ValueError(f"The {kind} inventory does not match the textbook.")
        for row in rows:
            caption = by_id[row["caption_record_id"]]
            if (
                row["type"] != kind or row["label"] != f"{kind.title()} {row['number']}"
                or caption["content_type"] != f"{kind}_caption" or caption["label"] != row["label"]
                or caption["content"] != row["caption"] or caption["section"] != row["section"]
                or caption["pdf_page"] != row["pdf_page"] or caption["bbox"] != row["caption_bbox"]
            ):
                raise ValueError(f"{row['label']} does not match its caption record.")
    if any(table["verification_status"] != "verified_against_pdf" for table in sources.tables):
        raise ValueError("The table extraction includes an unverified grid.")
    reported = {item["label"]: item for item in figure_report["figures"]}
    for figure in sources.figures:
        item = reported[figure["label"]]
        if any(item[key] != figure[key] for key in ("pdf_page", "review_status", "crop_review", "image")):
            raise ValueError(f"{figure['label']} disagrees with its verification report.")
        if figure["review_status"] in REVIEWED_DESCRIPTIONS and not figure["description"]:
            raise ValueError(f"{figure['label']} has a missing reviewed description.")
    return sources
