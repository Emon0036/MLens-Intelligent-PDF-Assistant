"""Serve startup-verified textbook assets, without request-selected file paths."""

import json
import logging
from hashlib import sha256
from pathlib import Path
from threading import Lock

import pymupdf

from .config import PROJECT_ROOT, Settings
from .ingestion.extract import TEXTBOOK_PAGES, TEXTBOOK_SHA256
from .ingestion.figure_layout import FIGURE_PAGES
from .ingestion.figure_reviews import load_figure_review_ledger
from .ingestion.tables import TABLE_PAGES

PDF_FILENAME = "Machine_Learning_Essentials.pdf"
DOCUMENT_ID = "machine-learning-essentials"
PDF_RENDER_DPI = 144
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_pdf_lock = Lock()  # PyMuPDF must not be called concurrently by ASGI worker threads.
logger = logging.getLogger(__name__)


class DocumentUnavailable(ValueError):
    """A required document artifact could not be verified."""


def verified_bytes(path: Path, expected_sha256: str) -> bytes:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected_sha256:
        raise DocumentUnavailable("A textbook artifact checksum does not match.")
    return data


def _verified_inventory(raw: object, kind: str, expected: dict[str, int]) -> dict[str, dict]:
    if not isinstance(raw, list) or len(raw) != len(expected):
        raise DocumentUnavailable("The textbook asset inventory is incomplete.")
    assets = {}
    for item in raw:
        if not isinstance(item, dict):
            raise DocumentUnavailable("Invalid textbook asset record.")
        number = item.get("number")
        identifier = f"{kind}-{number}"
        if (
            not isinstance(number, str) or number not in expected or identifier in assets
            or item.get("type") != kind or item.get("id") != identifier
            or item.get("label") != f"{kind.title()} {number}"
            or type(item.get("pdf_page")) is not int or item["pdf_page"] != expected[number]
            or not isinstance(item.get("section"), str) or not item["section"].strip()
            or not isinstance(item.get("caption"), str) or not item["caption"].strip()
        ):
            raise DocumentUnavailable("Invalid textbook asset metadata.")
        assets[identifier] = item
    return assets


def _load_tables(extracted: Path, manifest: dict) -> dict[str, dict]:
    data = verified_bytes(extracted / "tables.json", manifest["output_sha256"]["tables.json"])
    tables = _verified_inventory(json.loads(data), "table", TABLE_PAGES)
    if any(table.get("verification_status") != "verified_against_pdf" for table in tables.values()):
        raise DocumentUnavailable("Table artifacts have not been verified.")
    return tables


def _load_figures(
    extracted: Path, directory: Path, manifest: dict, review_ledger_path: Path,
) -> tuple[dict[str, dict], dict[str, bytes]]:
    figures = _verified_inventory(json.loads((extracted / "figures.json").read_bytes()), "figure", FIGURE_PAGES)
    report = json.loads((extracted / "figure_verification_report.json").read_bytes())
    if report["source_sha256"] != TEXTBOOK_SHA256:
        raise DocumentUnavailable("The figures belong to another document.")
    reviewed = load_figure_review_ledger(review_ledger_path)["crop_sha256"]
    reported = {item["label"]: item for item in report["figures"]}
    text = verified_bytes(extracted / "text.json", manifest["output_sha256"]["text.json"])
    captions = {item["id"]: item for item in json.loads(text) if item["content_type"] == "figure_caption"}
    images = {}
    verified_figures = {}
    root = directory.resolve()
    for identifier, figure in figures.items():
        # Derive names from the verified inventory, not from a request or
        # an unchecked path in generated metadata.
        name = f"{identifier}.png"
        path = (root / name).resolve()
        caption = captions.get(figure["caption_record_id"])
        report_item = reported.get(figure["label"])
        if (
            path.parent != root or figure["image"] != name
            or caption is None or report_item is None
            or any(report_item[key] != figure[key]
                   for key in ("image", "pdf_page", "crop_review", "review_status"))
            or caption["content"] != figure["caption"]
            or any(caption[key] != figure[key] for key in ("label", "section", "pdf_page"))
        ):
            raise DocumentUnavailable("The figure inventory or report does not match.")
        if (
            figure["crop_review"] != "manually_checked"
            or figure["image_sha256"] != reviewed.get(figure["number"])
        ):
            continue
        image = verified_bytes(path, figure["image_sha256"])
        if not image.startswith(PNG_SIGNATURE):
            raise DocumentUnavailable("The verified crop is not a PNG.")
        verified_figures[identifier] = figure
        images[identifier] = image
    return verified_figures, images


class DocumentStore:
    """In-memory snapshot of the small reference PDF and its verified artifacts."""

    def __init__(self, pdf: bytes, page_labels: list[str]):
        self.pdf = pdf
        self.page_labels = page_labels
        self.tables: dict[str, dict] | None = None
        self.figures: dict[str, dict] | None = None
        self.figure_images: dict[str, bytes] | None = None
        self._rendered_pages: dict[int, bytes] = {}

    def render_page(self, page: int) -> bytes:
        if type(page) is not int or not 1 <= page <= TEXTBOOK_PAGES:
            raise ValueError("PDF page is out of range.")
        with _pdf_lock:
            if page not in self._rendered_pages:
                with pymupdf.open(stream=self.pdf, filetype="pdf") as document:
                    self._rendered_pages[page] = document[page - 1].get_pixmap(
                        dpi=PDF_RENDER_DPI, alpha=False,
                    ).tobytes("png")
            return self._rendered_pages[page]

    def metadata(self) -> dict:
        def summarize(assets: dict[str, dict] | None) -> list[dict]:
            return [
                {key: item[key] for key in ("id", "label", "section", "pdf_page", "caption")}
                for item in (assets or {}).values()
            ]
        return {
            "id": DOCUMENT_ID,
            "title": "Machine Learning Essentials",
            "filename": PDF_FILENAME,
            "sha256": TEXTBOOK_SHA256,
            "pdf_page_count": TEXTBOOK_PAGES,
            "page_labels": self.page_labels,
            "figures": summarize(self.figures),
            "tables": summarize(self.tables),
            "figures_ready": len(self.figures or {}) == len(FIGURE_PAGES),
            "tables_ready": self.tables is not None,
        }


def load_document(settings: Settings) -> DocumentStore:
    extracted = PROJECT_ROOT / settings.extracted_dir
    try:
        pdf = verified_bytes(PROJECT_ROOT / settings.pdf_path, TEXTBOOK_SHA256)
        manifest = json.loads((extracted / "document_manifest.json").read_bytes())
        if (
            manifest["schema_version"] != 1 or manifest["document_id"] != DOCUMENT_ID
            or manifest["source"]["sha256"] != TEXTBOOK_SHA256
            or manifest["source"]["pdf_page_count"] != TEXTBOOK_PAGES
        ):
            raise DocumentUnavailable("The original PDF and its manifest do not match.")
        with _pdf_lock, pymupdf.open(stream=pdf, filetype="pdf") as document:
            if document.page_count != TEXTBOOK_PAGES:
                raise DocumentUnavailable("The original PDF has an unexpected page count.")
            store = DocumentStore(pdf, [page.get_label() for page in document])
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        raise DocumentUnavailable("The reference document is unavailable.") from error
    try:
        store.tables = _load_tables(extracted, manifest)
    except (OSError, ValueError, KeyError, TypeError) as error:
        logger.warning("Verified tables unavailable: %s", type(error).__name__)
    try:
        store.figures, store.figure_images = _load_figures(
            extracted, PROJECT_ROOT / settings.figure_dir, manifest, settings.figure_reviews_path,
        )
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        logger.warning("Verified figure images unavailable: %s", type(error).__name__)
    return store
