"""Read physical PDF geometry without editing or interpreting the source text."""

import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass

import pymupdf

Box = tuple[float, float, float, float]
RUNNING_HEADER = re.compile(r"(?:CHAPTER [1-9A] .+|(?:[1-9]|A)\.\d+ .+|CONTENTS)")


def bounds(boxes: Iterable[Box]) -> Box:
    items = list(boxes)
    return (
        min(box[0] for box in items),
        min(box[1] for box in items),
        max(box[2] for box in items),
        max(box[3] for box in items),
    )


def coordinates(values: Iterable[float]) -> tuple:
    return tuple(round(value, 3) for value in values)


@dataclass(frozen=True)
class Span:
    text: str
    bbox: Box
    origin: tuple[float, float]
    font: str
    size: float
    flags: int


@dataclass(frozen=True)
class Line:
    id: str
    block_id: str
    bbox: Box
    direction: tuple[float, float]
    spans: tuple[Span, ...]

    @property
    def text(self) -> str:
        return "".join(span.text for span in self.spans).strip()

    @property
    def first_span(self) -> Span:
        return next(span for span in self.spans if span.text.strip())

    @property
    def is_bold(self) -> bool:
        return bool(self.first_span.flags & pymupdf.TEXT_FONT_BOLD)


@dataclass(frozen=True)
class Block:
    id: str
    bbox: Box
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Drawing:
    id: str
    bbox: Box
    type: str
    fill: tuple[float, ...] | None
    is_line: bool


@dataclass
class PageLayout:
    number: int
    pdf_label: str
    width: float
    height: float
    raw_text: str
    blocks: list[Block]
    raster_images: list[dict]
    vector_paths: list[Drawing]
    marginalia: dict[str, str]
    printed_page: str | None

    def to_record(self, content_ids: list[str]) -> dict:
        return {
            "id": f"p{self.number:02}",
            "pdf_page": self.number,
            "printed_page": self.printed_page,
            "pdf_page_label": self.pdf_label,
            "width": self.width,
            "height": self.height,
            "raw_text": self.raw_text,
            "blocks": [
                {
                    "id": block.id,
                    "reading_order": order,
                    "bbox": block.bbox,
                    "raw_text": "\n".join(
                        "".join(span.text for span in line.spans) for line in block.lines
                    ),
                    "lines": [
                        {
                            **asdict(line),
                            "role": self.marginalia.get(line.id, "content"),
                        }
                        for line in block.lines
                    ],
                }
                for order, block in enumerate(self.blocks, start=1)
            ],
            "raster_images": self.raster_images,
            "vector_paths": [asdict(path) for path in self.vector_paths],
            "content_ids": content_ids,
        }


def read_blocks(page: pymupdf.Page) -> list[Block]:
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    blocks = []
    for extracted in page.get_text("dict", flags=flags)["blocks"]:
        block_id = f"p{page.number + 1:02}-b{extracted['number']:03}"
        lines = []
        for index, line in enumerate(extracted["lines"], start=1):
            spans = tuple(
                Span(
                    span["text"], coordinates(span["bbox"]), coordinates(span["origin"]),
                    span["font"], round(span["size"], 3), span["flags"],
                )
                for span in line["spans"]
            )
            if any(span.text.strip() for span in spans):
                lines.append(
                    Line(
                        f"{block_id}-l{index:02}", block_id, coordinates(line["bbox"]),
                        coordinates(line["dir"]), spans,
                    )
                )
        if lines:
            blocks.append(Block(block_id, coordinates(extracted["bbox"]), tuple(lines)))
    # Book prose is single-column. Preserve the native lines/spans inside each
    # block so multi-column layout and rotated labels remain inspectable.
    return sorted(blocks, key=lambda block: (block.bbox[1], block.bbox[0], block.id))


def identify_marginalia(
    blocks: list[Block], pdf_label: str, page_height: float
) -> tuple[dict[str, str], str | None]:
    lines = [line for block in blocks for line in block.lines]
    # On this 720 pt layout the running head ends above y=40 and the
    # body starts near y=54. Chapter numerals are large, not page labels.
    top = [line for line in lines if line.bbox[3] < page_height * 0.06]
    bottom = [line for line in lines if line.bbox[1] > page_height * 0.94]
    page_numbers = [
        line for line in top + bottom
        if line.text == pdf_label and line.first_span.size < 10 and not line.is_bold
    ]
    roles = {line.id: "printed_page_number" for line in page_numbers}
    for line in top:
        if (
            line.first_span.size < 10 and line.text.isupper()
            and RUNNING_HEADER.fullmatch(line.text)
            and any(abs(line.bbox[1] - number.bbox[1]) < 2 for number in page_numbers)
        ):
            roles[line.id] = "running_header"
    return roles, pdf_label if page_numbers else None


def read_page(page: pymupdf.Page) -> PageLayout:
    number = page.number + 1
    pdf_label = page.get_label()
    blocks = read_blocks(page)
    roles, printed_page = identify_marginalia(blocks, pdf_label, page.rect.height)
    return PageLayout(
        number=number,
        pdf_label=pdf_label,
        width=page.rect.width,
        height=page.rect.height,
        raw_text=page.get_text("text", sort=False),
        blocks=blocks,
        raster_images=[
            {
                "id": f"p{number:02}-raster{index:03}",
                "bbox": coordinates(info["bbox"]),
                "width": info["width"],
                "height": info["height"],
                "xref": info.get("xref", 0),
            }
            for index, info in enumerate(page.get_image_info(xrefs=True), start=1)
        ],
        vector_paths=[
            Drawing(
                id=f"p{number:02}-vector{index:04}",
                bbox=coordinates(path["rect"]),
                type=path["type"],
                fill=coordinates(path["fill"]) if path.get("fill") else None,
                is_line=len(path["items"]) == 1 and path["items"][0][0] == "l",
            )
            for index, path in enumerate(page.get_drawings(), start=1)
        ],
        marginalia=roles,
        printed_page=printed_page,
    )
