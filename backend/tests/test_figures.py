import json
from hashlib import sha256
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.answering.models import AnswerDraft, Claim, ClaimReview, EvidenceQuote
from app.answering.service import AnswerService, FormulaCatalog
from app.config import PROJECT_ROOT, Settings
from app.ingestion.chunking import figure_content
from app.ingestion.extract import ExtractionError
from app.ingestion.figure_layout import FigureCrop
from app.ingestion.figure_reviews import FigureReviewLedger, initialize_figure_review_ledger
from app.ingestion.figure_vision import GeminiVision, VisionDescription, VisionFailure, ground_description
from app.ingestion.figures import build_figures, cache_key, describe_crop, read_caption_source
from app.ingestion.knowledge_sources import source_references
from app.main import create_app

EXPECTED = {
    "1.5.1": 8, "2.2.1": 12, "2.3.1": 13, "3.2.1": 16, "3.3.1": 17,
    "3.4.1": 18, "4.1.1": 21, "5.2.1": 25, "5.3.1": 27, "5.5.1": 27,
    "6.1.1": 29, "7.1.1": 33, "7.1.2": 34, "7.3.1": 36, "8.1.1": 39,
    "8.2.1": 39, "9.1.1": 43, "9.3.1": 45,
}


@pytest.fixture(scope="module")
def figure_outputs(extracted, textbook_path, tmp_path_factory):
    extracted_dir, _ = extracted
    image_dir = tmp_path_factory.mktemp("figure-images")

    def forbidden_client(*args):
        pytest.fail("The no-key run must not initialize the Gemini client.")

    report = build_figures(
        textbook_path, extracted_dir, image_dir, Settings(_env_file=None, GEMINI_API_KEY=None),
        describe=True, client_factory=forbidden_client,
    )
    figures = json.loads((extracted_dir / "figures.json").read_text(encoding="utf-8"))
    return figures, image_dir, report


def test_complete_figure_inventory_and_pngs(figure_outputs):
    figures, directory, report = figure_outputs
    assert len(figures) == len({figure["id"] for figure in figures}) == len(EXPECTED)
    assert {figure["number"]: figure["pdf_page"] for figure in figures} == EXPECTED
    assert report["crops_manually_checked"] == 18
    for figure in figures:
        assert figure["label"] == f"Figure {figure['number']}"
        assert figure["type"] == "figure" and figure["section"] and figure["caption_record_id"]
        assert figure["render_dpi"] == 240
        assert figure["vector_path_count"] > 0
        assert figure["bbox"][3] <= figure["caption_bbox"][1]
        data = (directory / figure["image"]).read_bytes()
        assert sha256(data).hexdigest() == figure["image_sha256"]
        raster = pymupdf.Pixmap(data)
        assert [raster.width, raster.height] == figure["image_size"]


@pytest.mark.parametrize("page", [27, 39])
def test_figures_on_same_page_have_separate_bounds(figure_outputs, page):
    figures, _, _ = figure_outputs
    first, second = [figure for figure in figures if figure["pdf_page"] == page]
    assert first["bbox"][3] < second["bbox"][1]
    assert first["image_sha256"] != second["image_sha256"]


def test_no_key_reports_blocked_without_placeholder_text(figure_outputs):
    figures, _, report = figure_outputs
    assert report["generation_counts"]["blocked"] == 18
    assert report["description_review_counts"]["pending"] == 0
    for figure in figures:
        assert figure["generation"]["reason"] == "missing_backend_gemini_key"
        assert figure["description_source"] == "manual_pdf_review"
        assert figure["review_status"] == "manually_checked" and figure["description"] is not None


def test_missing_ledger_extracts_all_figures_as_caption_only(extracted, textbook_path, tmp_path):
    extracted_dir, _ = extracted
    ledger_path = tmp_path / "private-reviews.json"
    figure_dir = tmp_path / "crops"
    report = build_figures(
        textbook_path, extracted_dir, figure_dir,
        Settings(_env_file=None, GEMINI_API_KEY=None, figure_reviews_path=ledger_path),
    )
    figures = json.loads((extracted_dir / "figures.json").read_text(encoding="utf-8"))
    assert report["figure_count"] == 18
    assert report["crops_manually_checked"] == 0
    assert report["description_review_counts"]["pending"] == 18
    assert len(list(figure_dir.glob("figure-*.png"))) == 18
    assert all(figure["description"] is None and figure["review_status"] == "pending" for figure in figures)
    assert not ledger_path.exists()


def test_initialize_review_ledger_is_empty_and_never_overwrites(extracted, textbook_path, tmp_path):
    extracted_dir, _ = extracted
    ledger_path = tmp_path / "figure_reviews.json"
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, figure_reviews_path=ledger_path)
    report = build_figures(
        textbook_path, extracted_dir, tmp_path / "crops", settings, initialize_reviews=True,
    )
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert report["figure_count"] == 18
    assert ledger == {"crop_sha256": {}, "descriptions": {number: {} for number in EXPECTED}}
    with pytest.raises(FileExistsError, match="not overwritten"):
        initialize_figure_review_ledger(ledger_path, list(EXPECTED))


def test_public_ledger_template_is_synthetic_and_not_a_runtime_ledger():
    template_path = PROJECT_ROOT / "backend/app/ingestion/figure_reviews.template.json"
    template_text = template_path.read_text(encoding="utf-8")
    template = json.loads(template_text)
    assert set(template) == {"crop_sha256", "descriptions"}
    assert set(template["descriptions"]) == {"synthetic-figure-1"}
    assert "Synthetic" in template_text and "Machine Learning Essentials" not in template_text
    VisionDescription.model_validate(template["descriptions"]["synthetic-figure-1"]["replacement"])
    with pytest.raises(ValueError):
        FigureReviewLedger.model_validate(template)


def test_loan_tree_preserves_original_thresholds_and_every_branch(figure_outputs):
    figures, _, _ = figure_outputs
    tree = next(figure for figure in figures if figure["number"] == "7.1.1")
    assert tree["pdf_page"] == 33 and tree["printed_page"] == "29"
    assert tree["description_source"] == "manual_pdf_review"
    description = VisionDescription.model_validate(tree["description"])
    assert {item.value for item in description.explicit_values} == {"40k", "0.45"}
    assert {node.id: node.label for node in description.nodes if node.kind == "leaf"} == {
        "guarantor_yes": "Approve", "guarantor_no": "Reject",
        "debt_ratio_yes": "Reject", "debt_ratio_no": "Approve",
    }
    assert {(edge.source, edge.condition): edge.target for edge in description.relationships} == {
        ("income", "no"): "guarantor", ("income", "yes"): "debt_ratio",
        ("guarantor", "yes"): "guarantor_yes", ("guarantor", "no"): "guarantor_no",
        ("debt_ratio", "yes"): "debt_ratio_yes", ("debt_ratio", "no"): "debt_ratio_no",
    }


@pytest.mark.parametrize("case_id", ["dev-figure-roc-legend", "dev-figure-gaussian-legend", "dev-figure-activation-lines"])
def test_grounding_rejects_caption_only_visual_claim_then_accepts_reviewed_record(figure_outputs, extracted, textbook_path, case_id):
    """Same controlled model draft; only the verifiable content delivered to the API changes."""
    cases = json.loads((PROJECT_ROOT / "backend/evaluation/phase11_retrieval_dev.json").read_bytes())
    case = next(item for item in cases if item["id"] == case_id)
    identifier = case["expected_evidence_ids"][0]
    figures, figure_dir, _ = figure_outputs
    figure = next(item for item in figures if f"chunk-{item['id']}" == identifier)
    assert figure["description_source"] == "manual_pdf_review"
    complete_record = {**figure, "id": identifier, "parent_id": None,
                       "source_refs": source_references(figure)}
    settings = Settings(_env_file=None, GEMINI_API_KEY=None, pdf_path=textbook_path,
                        extracted_dir=extracted[0], figure_dir=figure_dir)
    claim = Claim(text=case["expected_answer"], evidence=[
        EvidenceQuote(evidence_id=identifier, quote=fragment) for fragment in case["expected_fragments"]
    ])
    reviews = []

    class ControlledProvider:
        def draft(self, question, evidence):
            return AnswerDraft(status="answer", claims=[claim])

        def review(self, question, claims, evidence):
            reviews.append(claims)
            return ClaimReview(supported=[True])

    def post(content):
        record = {**complete_record, "content": content}
        retrieval = SimpleNamespace(search=lambda _: {"evidence": [record]})
        service = AnswerService(retrieval, ControlledProvider(), FormulaCatalog({}))
        with TestClient(create_app(settings, answer_service=service)) as client:
            return client.post("/ask", json={"question": case["question"]})

    # Caption-only prose is exactly what figure_content emitted before the review.
    before = post(figure["caption"])
    assert before.status_code == 502 and not reviews
    assert before.json() == {"detail": "The answer provider could not produce a verified response."}
    after = post(figure_content(figure)[0])
    assert after.status_code == 200 and len(reviews) == 1
    assert after.json() == {"answer": case["expected_answer"], "sources": [{
        "section": figure["section"], "page": figure["pdf_page"], "type": "figure", "label": figure["label"],
    }]}


def test_caption_manifest_detects_stale_text(extracted, tmp_path):
    _, parts = extracted
    manifest = parts["document_manifest"]
    (tmp_path / "document_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "text.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ExtractionError, match="does not match"):
        read_caption_source(tmp_path, manifest["source"]["sha256"])


def test_grounding_rejects_guessed_numeric_values_and_keeps_verified_ones():
    crop = FigureCrop({"caption": "Source caption", "source_text": ["Fit 0.86", "Accuracy"]}, b"")
    observed = VisionDescription(
        title=None, caption="untrusted model caption", diagram_type="test plot", visible_labels=[],
        axes=[], legends=[], explicit_values=[
            {"label": "Fit", "value": "0.86", "source": "figure_text"},
            {"label": "Point", "value": "0.862", "source": "figure_text"},
        ],
        nodes=[], relationships=[], branch_conditions=[],
        trends_and_comparisons=["The curve rises.", "The first point is 0.862."], uncertain_information=[],
    )
    grounded = ground_description(observed, crop)
    assert grounded.caption == "Source caption"
    assert [value.value for value in grounded.explicit_values] == ["0.86"]
    assert grounded.trends_and_comparisons == ["The curve rises."]


def test_cache_reuses_valid_output_and_preserves_it_on_failed_rebuild(tmp_path):
    crop = FigureCrop({"caption": "Figure 0", "image_sha256": "abc"}, b"")
    key = cache_key(crop, "pdf", "model")
    assert key != cache_key(crop, "pdf", "different-model")
    path = tmp_path / f"{key}.json"
    original = VisionDescription(
        title=None, caption="Figure 0", diagram_type="diagram", visible_labels=[], axes=[], legends=[],
        explicit_values=[], nodes=[], relationships=[], branch_conditions=[],
        trends_and_comparisons=[], uncertain_information=[],
    )

    class Provider:
        def describe(self, _):
            return original

    assert describe_crop(crop, path, key, "model", Provider(), False, None)[0] == original
    assert describe_crop(crop, path, key, "model", None, False, None)[0] == original

    class FailedProvider:
        def describe(self, _):
            raise VisionFailure("gemini_http_503")

    kept, generation, _ = describe_crop(crop, path, key, "model", FailedProvider(), True, None)
    assert kept == original
    assert generation["rebuild_error"] == "gemini_http_503"


def test_sdk_uses_stateless_interactions_with_only_the_crop_and_caption(monkeypatch):
    calls = []
    description = VisionDescription(
        title=None, caption="Figure X", diagram_type="diagram", visible_labels=[], axes=[], legends=[],
        explicit_values=[], nodes=[], relationships=[], branch_conditions=[],
        trends_and_comparisons=[], uncertain_information=[],
    )

    def create(**request):
        calls.append(request)
        return SimpleNamespace(output_text=description.model_dump_json())

    monkeypatch.setattr("app.ingestion.figure_vision.genai.Client", lambda **options: SimpleNamespace(
        interactions=SimpleNamespace(create=create),
    ))
    client = GeminiVision("test-only-key", "gemini-4-hydrogen")
    assert client.describe(FigureCrop({"caption": "Figure X", "source_text": []}, b"png")) == description
    request, = calls
    assert request["model"] == "gemini-4-hydrogen" and request["store"] is False
    assert request["input"] == [
        {"type": "text", "text": "Source caption:\nFigure X"},
        {"type": "image", "data": "cG5n", "mime_type": "image/png"},
    ]
    assert request["response_format"]["mime_type"] == "application/json"
