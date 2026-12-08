import pytest

# Physical page, printed page, number of body rows, number of physical columns.
EXPECTED = {
    "1.2.1": (6, "2", 5, 6),
    "1.3.1": (7, "3", 4, 4),
    "2.3.1": (13, "9", 5, 4),
    "3.5.1": (18, "14", 5, 4),
    "4.4.1": (22, "18", 6, 3),
    "5.3.1": (25, "21", 2, 4),
    "5.3.2": (26, "22", 5, 3),
    "5.5.1": (28, "24", 3, 4),
    "6.1.1": (30, "26", 4, 3),
    "6.2.1": (31, "27", 6, 3),
    "7.2.1": (35, "31", 5, 3),
    "7.3.1": (36, "32", 3, 3),
    "8.2.1": (40, "36", 5, 3),
    "9.3.1": (46, "42", 5, 4),
    "A.1.1": (47, "43", 8, 5),
}


@pytest.fixture
def tables(extracted):
    return {table["number"]: table for table in extracted[1]["tables"]}


def test_table_inventory_and_region_images(extracted, tables):
    directory, outputs = extracted
    records = outputs["tables"]
    assert len(records) == len(tables) == len({table["id"] for table in records}) == 15
    assert set(tables) == set(EXPECTED)
    assert {table["label"] for table in records} == {f"Table {number}" for number in EXPECTED}
    text = {record["id"]: record for record in outputs["text"]}
    for number, table in tables.items():
        physical, printed, _, _ = EXPECTED[number]
        assert table["type"] == "table"
        assert (table["pdf_page"], table["printed_page"]) == (physical, printed)
        assert table["caption"].startswith(f"Table {number}. ")
        caption = text[table["caption_record_id"]]
        assert table["section"] == caption["section"]
        assert table["bbox"][1] > table["caption_bbox"][3]
        assert table["verification_status"] == "verified_against_pdf"
        assert table["extraction_method"]["engines"] == ["pdfplumber", "PyMuPDF"]
        assert table["region_image"] in outputs["document_manifest"]["output_sha256"]
        assert (directory / table["region_image"]).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert len(list((directory / "table_images").glob("*.png"))) == 15


@pytest.mark.parametrize("number", EXPECTED)
def test_table_rows_columns_and_representations(tables, number):
    table = tables[number]
    _, _, row_count, column_count = EXPECTED[number]
    assert len(table["column_headings"]) == column_count
    assert len(table["column_header_paths"]) == column_count
    assert all(len(row) == column_count for row in table["header_rows"])
    assert len(table["rows"]) == row_count
    for index, row in enumerate(table["rows"], start=1):
        assert row["row_number"] == index and row["label"]
        assert len(row["cells"]) == len(row["source_lines"]) == column_count
        for column_index, value in enumerate(row["cells"], start=1):
            if value is not None:
                assert value in table["searchable_content"]
                heading = " / ".join(table["column_header_paths"][column_index - 1])
                if not heading:
                    heading = f"Column {column_index} (unlabeled in PDF)"
                assert f"{row['label']} | {heading}: {value or '[blank in PDF]'}" in table["searchable_content"]
    assert len(table["markdown"].splitlines()) == row_count + 4


def test_regression_comparison_preserves_empty_header_and_values(tables):
    table = tables["3.5.1"]
    assert table["column_headings"] == ["", "Ordinary least squares", "Ridge", "Lasso"]
    assert table["header_rows"][0][0] == ""
    assert table["rows"][2]["cells"] == ["Sets weights exactly to zero", "no", "no", "yes"]
    assert "Penalty on weights | Ridge: sum of squares" in table["searchable_content"]
    assert "Main benefit | Lasso: feature selection" in table["searchable_content"]


def test_confusion_matrix_preserves_both_spans_and_all_outcomes(tables):
    table = tables["5.3.1"]
    assert table["header_rows"] == [["", "", "Predicted", None], ["", "", "Positive", "Negative"]]
    assert table["column_header_paths"][2:] == [["Predicted", "Positive"], ["Predicted", "Negative"]]
    assert [(cell["text"], cell["row_span"], cell["column_span"]) for cell in table["merged_cells"]] == [
        ("Predicted", 1, 2), ("Actual", 2, 1),
    ]
    assert [row["cells"] for row in table["rows"]] == [
        ["Actual", "Positive", "True positive (TP)", "False negative (FN)"],
        [None, "Negative", "False positive (FP)", "True negative (TN)"],
    ]
    assert "Actual / Negative | Predicted / Positive: False positive (FP)" in table["searchable_content"]
    assert "| Actual | Negative | False positive (FP) | True negative (TN) |" in table["markdown"]


def test_appendix_multiline_labels_kept_in_five_columns(tables):
    table = tables["A.1.1"]
    assert table["column_headings"] == [
        "Algorithm", "Interpretability", "Needs scaling", "Scales to big data", "Best suited for",
    ]
    assert table["header_source_lines"][0][3] == ["Scales to", "big data"]
    assert table["rows"][0]["cells"][0] == "Linear / logistic regression"
    assert table["rows"][1]["cells"][0] == "k-nearest neighbours"
    assert table["rows"][1]["source_lines"][0] == ["k-nearest neigh-", "bours"]
    assert table["rows"][5]["cells"] == ["Gradient boosting", "low", "no", "yes", "highest accuracy on tables"]


def test_units_math_signs_and_wrapped_rows_survive(tables):
    assert tables["1.2.1"]["column_headings"][1:2] == ["Area (m²)"]
    assert tables["1.2.1"]["column_headings"][-2:] == ["Distance to centre (km)", "Price ($1000)"]
    assert tables["1.2.1"]["rows"][1]["cells"] == ["2", "120", "3", "4", "9.0", "345"]
    assert tables["8.2.1"]["rows"][1]["cells"][1] == "−1 to 1"
    assert tables["5.3.2"]["rows"][1]["cells"][1] == "TP / (TP + FP)"
    assert tables["1.3.1"]["rows"][2]["cells"][1:3] == ["Rewards from actions", "Maximise long-term reward"]


def test_flattened_table_text_is_identified_without_hiding_prose(extracted, tables):
    _, outputs = extracted
    by_id = {record["id"]: record for record in outputs["text"]}
    for table in tables.values():
        assert table["duplicate_text_record_ids"]
        assert not table["partially_overlapping_text_record_ids"]
        seen = set()
        for record_id in table["duplicate_text_record_ids"]:
            record = by_id[record_id]
            assert record["exclude_from_general_text"] is True
            overlap, = record["table_overlaps"]
            assert overlap["table_id"] == table["id"] and overlap["role"] == "duplicate"
            seen.update(overlap["line_ids"])
        assert seen == set(table["source_line_ids"])
        assert by_id[table["caption_record_id"]]["exclude_from_general_text"] is True
    neighbouring_prose = next(
        record for record in outputs["text"]
        if record["pdf_page"] == 18 and record["content"].startswith("Standardisation.")
    )
    assert not neighbouring_prose.get("exclude_from_general_text", False)
