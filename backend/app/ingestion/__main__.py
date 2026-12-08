"""Run with python -m backend.app.ingestion from the repository root."""

import argparse
import sys
from pathlib import Path

from ..config import PROJECT_ROOT, Settings
from .extract import ExtractionError, extract_textbook


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and extract the MLens reference textbook.")
    parser.add_argument("--pdf", type=Path, help="Override MLENS_PDF_PATH.")
    parser.add_argument(
        "--output-dir", type=Path, default=Path("backend/data/extracted"),
        help="Directory for the JSON outputs and table images (relative to the project root by default).",
    )
    arguments = parser.parse_args()
    pdf_path = arguments.pdf or Settings().pdf_path
    try:
        report = extract_textbook(PROJECT_ROOT / pdf_path, PROJECT_ROOT / arguments.output_dir)
    except (ExtractionError, OSError) as exc:
        print(f"Extraction failed: {exc}", file=sys.stderr)
        return 1
    counts = report["counts"]
    types = counts["content_types"]
    print(
        f"Extracted {counts['content_records']} records from {counts['pdf_pages']} PDF pages "
        f"({types.get('table_caption', 0)} table captions, {types.get('figure_caption', 0)} figure captions)."
    )
    print(
        f"Extracted {counts['structured_tables']} structured tables; "
        f"{counts['verified_tables']} match the visual review."
    )
    print(f"JSON output: {PROJECT_ROOT / arguments.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
