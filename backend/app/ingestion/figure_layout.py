"""Find caption-anchored artwork on the approved textbook's vector pages."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

import pymupdf

from .layout import Box, PageLayout, bounds, coordinates
from .normalize import display_spans

FIGURE_PAGES = {
    "1.5.1": 8, "2.2.1": 12, "2.3.1": 13, "3.2.1": 16, "3.3.1": 17,
    "3.4.1": 18, "4.1.1": 21, "5.2.1": 25, "5.3.1": 27, "5.5.1": 27,
    "6.1.1": 29, "7.1.1": 33, "7.1.2": 34, "7.3.1": 36, "8.1.1": 39,
    "8.2.1": 39, "9.1.1": 43, "9.3.1": 45,
}
RENDER_DPI = 240


@dataclass
class FigureCrop:
    metadata: dict
    png: bytes


def find_captions(records: list[dict]) -> dict[str, dict]:
    candidates = [record for record in records if record["content_type"] == "figure_caption"]
    captions = {record["label"].removeprefix("Figure "): record for record in candidates}
    if len(candidates) != len(captions) or {
        number: record["pdf_page"] for number, record in captions.items()
    } != FIGURE_PAGES:
        raise ValueError("Figure labels and physical pages do not match the textbook inventory.")
    return captions


def figure_band(page: PageLayout, caption: dict, page_records: list[tuple[dict, Box]]) -> tuple[float, float]:
    bottom = caption["bbox"][1]
    top = max(
        (
            box[3] for record, box in page_records
            if record["id"] != caption["id"] and box[3] <= bottom
            and record["content_type"] != "layout_text"
            and (not record.get("exclude_from_general_text") or record["content_type"] == "table_caption")
        ),
        default=0,
    )
    # Page-top running heads and page numbers are not artwork.
    margin = max(
        (line.bbox[3] for block in page.blocks for line in block.lines
         if line.id in page.marginalia and line.bbox[3] < page.height * 0.06),
        default=0,
    )
    # The running header has a horizontal rule just below its text baseline.
    return max(top, margin + 6 if margin else 0), bottom


def render_figure(number: str, caption: dict, pdf_page: pymupdf.Page, layout: PageLayout,
                  page_records: list[tuple[dict, Box]]) -> FigureCrop:
    top, bottom = figure_band(layout, caption, page_records)
    vectors = [path for path in layout.vector_paths if top < path.bbox[1] and path.bbox[3] < bottom]
    rasters = [image for image in layout.raster_images if top < image["bbox"][1] and image["bbox"][3] < bottom]
    if not vectors and not rasters:
        raise ValueError(f"Figure {number}: no artwork between the preceding text and caption.")
    # Text can sit beyond the drawing bounds (axis labels, or layer headings above a network).
    lines = sorted(
        (line for block in layout.blocks for line in block.lines
         if line.id not in layout.marginalia and top <= line.bbox[1] and line.bbox[3] <= bottom),
        key=lambda line: (line.bbox[1], line.bbox[0]),
    )
    x0, y0, x1, y1 = bounds(
        [path.bbox for path in vectors] + [item["bbox"] for item in rasters] + [line.bbox for line in lines]
    )
    box = coordinates((max(0, x0 - 4), max(top, y0 - 4), min(layout.width, x1 + 4), min(bottom, y1 + 4)))
    if box[2] - box[0] < 20 or box[3] - box[1] < 20:
        raise ValueError(f"Figure {number}: artwork bounds are too small to be credible.")
    pixmap = pdf_page.get_pixmap(dpi=RENDER_DPI, clip=pymupdf.Rect(box), alpha=False)
    png = pixmap.tobytes("png")
    return FigureCrop({
        "id": f"figure-{number}",
        "type": "figure",
        "number": number,
        "label": caption["label"],
        "caption": caption["content"],
        "caption_record_id": caption["id"],
        "caption_bbox": caption["bbox"],
        "section": caption["section"],
        "pdf_page": layout.number,
        "printed_page": layout.printed_page,
        "bbox": box,
        "image": f"figure-{number}.png",
        "image_sha256": sha256(png).hexdigest(),
        "render_dpi": RENDER_DPI,
        "image_size": [pixmap.width, pixmap.height],
        "vector_path_count": len(vectors),
        "raster_image_count": len(rasters),
        "source_text": [display_spans(line.spans) for line in lines],
    }, png)


def crop_figures(pdf_bytes: bytes, layouts: list[PageLayout], records: list[dict]) -> list[FigureCrop]:
    captions = find_captions(records)
    by_page = defaultdict(list)
    for record in records:
        for location in record["locations"]:
            by_page[location["pdf_page"]].append((record, tuple(location["bbox"])))
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        return [
            render_figure(number, captions[number], document[page - 1], layouts[page - 1], by_page[page])
            for number, page in FIGURE_PAGES.items()
        ]
