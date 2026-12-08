import json
from hashlib import sha256

import pytest

from app.config import PROJECT_ROOT, Settings
from app.ingestion.embedding_tokens import EMBEDDING_LIMIT, EmbeddingTokens
from app.ingestion.figures import build_figures
from app.ingestion.formula_registry import build_registry, compile_expression
from app.ingestion.knowledge_base import DEFAULT_TOKENIZER, build_knowledge_base
from app.ingestion.knowledge_sources import load_sources


@pytest.fixture(scope="module")
def knowledge(extracted, textbook_path, tmp_path_factory):
    extracted_dir, original = extracted
    figure_dir = tmp_path_factory.mktemp("knowledge-figures")
    processed_dir = tmp_path_factory.mktemp("knowledge-text")
    tokenizer_path = PROJECT_ROOT / DEFAULT_TOKENIZER
    build_figures(textbook_path, extracted_dir, figure_dir, Settings(_env_file=None, GEMINI_API_KEY=None))
    report = build_knowledge_base(textbook_path, extracted_dir, processed_dir, tokenizer_path, download=True)
    return {
        "formulas": json.loads((extracted_dir / "formulas.json").read_bytes()),
        "chunks": json.loads((processed_dir / "chunks.json").read_bytes()),
        "sources": original,
        "figures": json.loads((extracted_dir / "figures.json").read_bytes()),
        "report": report,
        "processed": processed_dir,
        "extracted": extracted_dir,
        "tokenizer": EmbeddingTokens(tokenizer_path),
    }


@pytest.mark.parametrize("expression", ["__import__('os')", "x[0]", "x.real", "sqrt(x, x)", "x > 0", "y + 1"])
def test_formula_grammar_does_not_allow_python_execution(expression):
    with pytest.raises(ValueError, match="Unsupported"):
        compile_expression(expression, {"x"})


def test_machine_readable_formulas_and_provenance(knowledge):
    registry = {formula["id"]: formula for formula in knowledge["formulas"]}
    bayes = registry["formula-bayes-theorem"]
    assert (bayes["pdf_page"], bayes["equation_number"], bayes["origin"]) == (11, "2.2.1", "printed_equation")
    assert bayes["machine_expression"] == {
        "op": "divide", "args": [
            {"op": "multiply", "args": [{"variable": "likelihood"}, {"variable": "prior"}]},
            {"variable": "evidence_probability"},
        ],
    }
    assert bayes["explanatory_text"][0]["content"].startswith("Definition 2.2.1")
    assert bayes["worked_example_ids"][0] == "content-p11-b009-l01"
    gradient = registry["formula-gradient-descent-step"]
    assert gradient["machine_expression"]["op"] == "subtract" and "−" in gradient["printed_form"]
    assert registry["formula-sigmoid"]["equation_number"] == "4.1.1"

    house = registry["formula-house-price-model"]
    assert house["origin"] == "derived_from_text" and house["printed_form"] is None
    assert (house["pdf_page"], house["output_unit"]) == (16, "thousand dollars")
    assert house["expression"] == "40 + 2.1 * area - 1.5 * age"
    assert house["variables"]["area"]["unit"] == "m²"
    assert house["variables"]["age"]["unit"] == "years"
    assert "−1.5" in house["source_excerpt"]
    assert registry["formula-least-squares-plot-fit"]["printed_form"] == "Fit: ŷ = 1.91x + 3.43"

    precision = registry["formula-precision"]
    assert precision["printed_form"] == "TP / (TP + FP)"
    assert (precision["source_refs"][0]["label"], precision["source_refs"][0]["table_row"]) == ("Table 5.3.2", 2)
    assert precision["source_refs"][0]["pdf_page"] == 26
    assert registry["formula-f1-score"]["origin"] == "derived_from_text"


def test_actual_tokenizer_counts_and_parent_links(knowledge):
    chunks = knowledge["chunks"]
    tokenizer = knowledge["tokenizer"]
    by_id = {chunk["id"]: chunk for chunk in chunks}
    assert len(by_id) == len(chunks)
    for chunk in chunks:
        assert chunk["searchable_tokens"] == tokenizer.count(chunk["searchable_text"])
        assert chunk["content_tokens"] == tokenizer.count(chunk["content"])
        if chunk["indexable"]:
            assert chunk["searchable_tokens"] <= EMBEDDING_LIMIT
        assert chunk["pdf_page"] == chunk["source_refs"][0]["pdf_page"]
        assert all(1 <= ref["pdf_page"] <= 48 and len(ref["bbox"]) == 4 for ref in chunk["source_refs"])
        if chunk["parent_id"]:
            parent = by_id[chunk["parent_id"]]
            assert chunk["indexable"] and not parent["indexable"]
            assert parent["parent_id"] is None and parent["source_refs"] == chunk["source_refs"]
        if chunk["record_kind"] == "general_text":
            assert {ref["section"] for ref in chunk["source_refs"]} == {chunk["section"]}
            assert chunk["overlap_tokens"] == 0 or 25 <= chunk["overlap_tokens"] <= 40
    # One appendix table and the reviewed loan tree both need linked aliases.
    for parent_id in ("chunk-table-A.1.1", "chunk-figure-7.1.1"):
        assert not by_id[parent_id]["indexable"]
        assert any(chunk["parent_id"] == parent_id for chunk in chunks)
    assert knowledge["report"]["token_lengths"]["indexable_searchable"]["buckets"]["over_256"] == 0


def test_all_tables_figures_and_worked_examples_remain_complete(knowledge):
    canonical = {chunk["id"]: chunk for chunk in knowledge["chunks"] if not chunk["parent_id"]}
    assert sum(chunk["type"] == "table" for chunk in canonical.values()) == 15
    assert sum(chunk["type"] == "figure" for chunk in canonical.values()) == 18
    for table in knowledge["sources"]["tables"]:
        chunk = canonical[f"chunk-{table['id']}"]
        assert chunk["content"] == table["markdown"]
        assert chunk["label"] == table["label"] and chunk["pdf_page"] == table["pdf_page"]
    for figure in knowledge["figures"]:
        chunk = canonical[f"chunk-{figure['id']}"]
        assert chunk["label"] == figure["label"] and chunk["pdf_page"] == figure["pdf_page"]
        if chunk["evidence_scope"] == "caption_only":
            assert chunk["content"] == figure["caption"]
        else:
            caption, payload = chunk["content"].split("\n\n", 1)
            assert caption == figure["caption"] and json.loads(payload) == figure["description"]
    examples = [record for record in knowledge["sources"]["text"] if record["content_type"] == "worked_example"]
    assert len(examples) == 10
    for example in examples:
        chunk = canonical[f"chunk-{example['id']}"]
        assert chunk["content"] == example["content"]
        assert chunk["label"] == "" and chunk["type"] == "text"


def test_cross_page_prose_and_definitions_survive_without_table_duplicates(knowledge):
    chunks = [chunk for chunk in knowledge["chunks"] if chunk["record_kind"] == "general_text"]
    originals = knowledge["sources"]["text"]
    duplicate_ids = {record["id"] for record in originals if record.get("exclude_from_general_text")}
    assert not duplicate_ids & {ref["record_id"] for chunk in chunks for ref in chunk["source_refs"]}
    for source in [record for record in originals if record["content_type"] == "definition"]:
        assert any(source["content"] in chunk["content"] for chunk in chunks)
    summary = next(
        chunk for chunk in chunks
        if {31, 32} <= {
            ref["pdf_page"] for ref in chunk["source_refs"]
            if ref["record_id"] == "content-p31-b011-l01"
        }
    )
    assert "Chapter Summary" in summary["content"]


def test_registry_rejects_a_drifted_source_anchor(knowledge, textbook_path):
    sources = load_sources(knowledge["extracted"], textbook_path)
    anchor = sources.by_id["content-p11-b007-l01"]
    anchor["content"] = "Deliberately changed source text for regression test."
    with pytest.raises(ValueError, match="bayes-theorem: expected wording not found"):
        build_registry(sources)


def test_report_hashes_and_protected_record_counts(knowledge):
    report = knowledge["report"]
    assert report["validation"]["status"] == "passed"
    assert report["validation"]["protected_records"] == {
        "tables": 15, "figures": 18, "worked_examples": 10,
        "definitions": 49, "formulas": len(knowledge["formulas"]),
    }
    assert report["output_sha256"]["chunks"] == sha256((knowledge["processed"] / "chunks.json").read_bytes()).hexdigest()
    assert report["output_sha256"]["formulas"] == sha256((knowledge["extracted"] / "formulas.json").read_bytes()).hexdigest()
