import re
from collections import Counter
from hashlib import sha256

import pymupdf
import pytest

from app.ingestion.extract import ExtractionError, extract_textbook
from app.ingestion.layout import read_page


def test_manifest_checksums_and_inventory(extracted, textbook_path):
    directory, outputs = extracted
    manifest = outputs["document_manifest"]
    source = manifest["source"]
    assert source["sha256"] == sha256(textbook_path.read_bytes()).hexdigest()
    assert source["pdf_page_count"] == 48
    assert [page["pdf_page"] for page in outputs["pages"]] == list(range(1, 49))
    assert outputs["pages"][0]["printed_page"] is None
    assert outputs["pages"][0]["pdf_page_label"] == "i"
    assert outputs["pages"][1]["printed_page"] == "ii"
    assert {"pages.json", "text.json", "inspection_report.json", "tables.json"} <= manifest["output_sha256"].keys()
    for name, checksum in manifest["output_sha256"].items():
        assert sha256((directory / name).read_bytes()).hexdigest() == checksum


def test_all_body_lines_are_accounted_for_once(extracted):
    _, outputs = extracted
    pages = {page["pdf_page"]: page for page in outputs["pages"]}
    records = outputs["text"]
    assert len({record["id"] for record in records}) == len(records)
    assert [record["reading_order"] for record in records] == list(range(1, len(records) + 1))
    raw_lines = Counter()
    for page in pages.values():
        assert page["raw_text"]
        assert [block["reading_order"] for block in page["blocks"]] == list(
            range(1, len(page["blocks"]) + 1)
        )
        assert len(set(page["content_ids"])) == len(page["content_ids"])
        raw_lines.update(
            line["id"] for block in page["blocks"] for line in block["lines"]
            if line["role"] == "content"
        )

    extracted_lines = Counter()
    for record in records:
        assert record["content"] and record["section"]
        locations = record["locations"]
        assert record["pdf_page"] == locations[0]["pdf_page"]
        assert record["bbox"] == locations[0]["bbox"]
        assert [item["pdf_page"] for item in locations] == sorted(
            {item["pdf_page"] for item in locations}
        )
        for location in locations:
            page = pages[location["pdf_page"]]
            x0, y0, x1, y1 = location["bbox"]
            assert 0 <= x0 <= x1 <= page["width"]
            assert 0 <= y0 <= y1 <= page["height"]
            assert record["id"] in page["content_ids"]
            assert page["printed_page"] == location["printed_page"]
            extracted_lines.update(location["line_ids"])
    assert extracted_lines == raw_lines
    assert set(extracted_lines.values()) == {1}


@pytest.mark.parametrize(
    ("pdf_page", "printed_page", "kind", "label", "section"),
    [
        (5, "1", "definition", "Definition 1.1.1", "1.1 Defining Machine Learning"),
        (11, "7", "formula", "2.2.1", "2.2 Probability and Uncertainty"),
        (16, "12", "worked_example", "Reading a fitted model", "3.2 Fitting by Least Squares"),
        (18, "14", "table_caption", "Table 3.5.1", "3.5 Regularisation"),
        (18, "14", "figure_caption", "Figure 3.4.1", "3.4 The Bias–Variance Trade-off"),
        (29, "25", "section_heading", "6.1", "6.1 k-Nearest Neighbours"),
        (33, "29", "figure_caption", "Figure 7.1.1", "7.1 Decision Trees"),
        (39, "35", "figure_caption", "Figure 8.1.1", "8.1 From Neurons to Networks"),
        (39, "35", "figure_caption", "Figure 8.2.1", "8.2 Activation Functions"),
        (47, "43", "table_caption", "Table A.1.1", "A.1 Algorithm Selection Guide"),
    ],
)
def test_textbook_record_anchors(extracted, pdf_page, printed_page, kind, label, section):
    _, outputs = extracted
    record, = [
        r for r in outputs["text"]
        if r["content_type"] == kind and r["label"] == label and r["pdf_page"] == pdf_page
    ]
    assert record["printed_page"] == printed_page
    assert record["section"] == section


def test_structure_inventory_and_marginalia(extracted):
    _, outputs = extracted
    records = outputs["text"]
    counts = outputs["inspection_report"]["counts"]
    kinds = counts["content_types"]
    assert (kinds["chapter_heading"], kinds["section_heading"]) == (10, 50)
    assert (kinds["definition"], kinds["worked_example"], kinds["exercise"]) == (49, 10, 35)
    assert (kinds["chapter_summary"], kinds["table_caption"], kinds["figure_caption"]) == (9, 15, 18)
    assert kinds["formula"] == 4
    assert counts["raster_images"] == 0
    assert counts["vector_paths"] > 0
    captions = [r["label"] for r in records if r["content_type"].endswith("_caption")]
    assert len(set(captions)) == 33
    page = outputs["pages"][10]
    running_header = page["blocks"][0]["lines"][0]
    assert running_header["role"] == "running_header"
    assert "2.2 PROBABILITY AND UNCERTAINTY" in page["raw_text"]
    assert all("2.2 PROBABILITY AND UNCERTAINTY" not in record["content"] for record in records)
    assert any(header["recurring"] for header in outputs["inspection_report"]["running_headers"])


def test_cleanup_preserves_math_and_punctuation(extracted):
    _, outputs = extracted
    records = outputs["text"]
    formulas = {record["label"]: record for record in records if record["content_type"] == "formula"}
    assert set(formulas) == {"2.2.1", "2.3.1", "3.1.1", "4.1.1"}
    assert "×" in formulas["2.2.1"]["content"]
    assert "/ (P(evidence))" in formulas["2.2.1"]["content"]
    assert formulas["2.2.1"]["fraction_path_id"]
    assert formulas["2.2.1"]["context_record_ids"]
    assert "−" in formulas["2.3.1"]["content"]
    assert "e^(−z)" in formulas["4.1.1"]["content"]
    example = next(r["content"] for r in records if r["label"] == "Reading a fitted model")
    assert "−1.5" in example and "100 m²" in example
    assert "dollars" in example and "residual is +15." in example
    exercise = next(r["content"] for r in records if r["content_type"] == "exercise" and r["label"] == "1.1")
    assert "reinforcement learning" in exercise
    assert "reinforce-\nment" in outputs["pages"][8]["raw_text"]
    assert any("seventy-five" in r["content"] for r in records if r["label"] == "Figure 6.1.1")


def test_page_breaks_keep_one_logical_record_with_two_locations(extracted):
    _, outputs = extracted
    cross_page = {
        tuple(location["pdf_page"] for location in r["locations"]): r
        for r in outputs["text"] if len(r["locations"]) > 1
    }
    assert len(cross_page) == 9
    assert "most problems only a few" in cross_page[26, 27]["content"]
    summary = cross_page[31, 32]
    assert summary["content_type"] == "chapter_summary"
    assert "independence assumption." in summary["content"]
    assert summary["content"].count("•") == 4
    assert "group split evenly" in cross_page[33, 34]["content"]
    forest = cross_page[34, 35]
    assert forest["label"] == "Definition 7.2.1"
    assert "the ensemble more accurate" in forest["content"]
    assert "price of violations" in cross_page[35, 36]["content"]
    assert "curse of dimensionality" in cross_page[44, 45]["content"]
    checklist = cross_page[47, 48]
    assert re.findall(r"(?m)^(\d+)\. ", checklist["content"]) == [str(i) for i in range(1, 11)]


def test_missing_and_corrupt_input_leave_no_output(tmp_path):
    output = tmp_path / "extracted"
    source = tmp_path / "missing.pdf"
    with pytest.raises(ExtractionError, match="Cannot read"):
        extract_textbook(source, output)
    source.write_bytes(b"not a PDF")
    with pytest.raises(ExtractionError, match="Could not open a valid PDF"):
        extract_textbook(source, output)
    assert not output.exists()


@pytest.mark.parametrize(
    ("count", "error"),
    [(1, "Expected 48 physical PDF pages; found 1"), (48, "does not match the supplied")],
)
def test_other_pdfs_are_not_extracted(tmp_path, count, error):
    source = tmp_path / "unrelated.pdf"
    with pymupdf.open() as document:
        for _ in range(count):
            document.new_page()
        document.save(source)
    output = tmp_path / "extracted"
    with pytest.raises(ExtractionError, match=error):
        extract_textbook(source, output)
    assert not output.exists()


def test_layout_detects_raster_and_vector_independently():
    with pymupdf.open() as document:
        page = document.new_page()
        pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False)
        pixels.clear_with(127)
        page.insert_image(pymupdf.Rect(10, 20, 50, 60), pixmap=pixels)
        page.draw_line(pymupdf.Point(100, 100), pymupdf.Point(140, 100))
        observed = read_page(page)
    raster, = observed.raster_images
    vector, = observed.vector_paths
    assert (raster["width"], raster["height"], raster["bbox"]) == (8, 8, (10, 20, 50, 60))
    assert vector.bbox == (100, 100, 140, 100) and vector.is_line
