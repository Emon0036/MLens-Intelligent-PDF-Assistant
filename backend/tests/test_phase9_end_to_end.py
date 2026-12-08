"""Exercise the ASGI API and real local retrieval, with a mocked Gemini boundary."""

import pytest
from fastapi.testclient import TestClient

from app.answering.models import AnswerDraft, ClaimReview
from app.answering.service import ABSTENTION
from app.config import PROJECT_ROOT, Settings
from app.main import create_app
from app.retrieval.embeddings import DEFAULT_MODEL_DIR
from app.retrieval.index import DEFAULT_INDEX_DIR


def claim(text, identifier, quote):
    return {"text": text, "evidence": [{"evidence_id": identifier, "quote": quote}]}


# Representative local cases. The company's original four were not supplied.
CASES = {
    "What does k-NN predict for a classification task?": (
        AnswerDraft(status="answer", claims=[
            claim("k-NN returns the most common class among the neighbours.", "chunk-text-064",
                  "For classification it returns the most common class among those neighbours"),
        ]),
        {("text", 29, "")},
    ),
    "In Table 3.5.1, how do ridge and lasso differ on the penalty on weights?": (
        AnswerDraft(status="answer", claims=[
            claim("Ridge uses a sum of squares; lasso uses a sum of absolute values.", "chunk-table-3.5.1",
                  "| Penalty on weights | none | sum of squares | sum of absolute values |"),
        ]),
        {("table", 18, "Table 3.5.1")},
    ),
    "What threshold appears at the root of the loan decision tree in Figure 7.1.1?": (
        AnswerDraft(status="answer", claims=[
            claim("The root asks whether income is above 40k.", "chunk-figure-7.1.1", "Income above 40k?"),
        ]),
        {("figure", 33, "Figure 7.1.1")},
    ),
    "Using the textbook house-price model, calculate for area 83 m² and age 7 years.": (
        AnswerDraft(status="answer", calculation={
            "formula_id": "house-price-model", "evidence_id": "chunk-formula-house-price-model",
            "inputs": {"area": 83, "age": 7}, "input_units": {"area": "m²", "age": "years"},
            "input_provenance": {"area": [], "age": []},
        }),
        {("formula", 15, ""), ("formula", 16, "")},
    ),
    "Does Table 3.5.1 say that ridge typically sets weights exactly to zero?": (
        AnswerDraft(status="correction", claims=[
            claim("No. The table marks no for ridge and yes for lasso.", "chunk-table-3.5.1",
                  "| Sets weights exactly to zero | no | no | yes |"),
        ]),
        {("table", 18, "Table 3.5.1")},
    ),
    "What does Table 5.3.1 show, and what does Figure 5.3.1 show?": (
        AnswerDraft(status="answer", claims=[
            claim("The table shows the binary confusion matrix.", "chunk-table-5.3.1", "The binary confusion matrix."),
            claim("The figure shows ROC curves for two classifiers.", "chunk-figure-5.3.1", "ROC curves for two classifiers"),
        ]),
        {("table", 25, "Table 5.3.1"), ("figure", 27, "Figure 5.3.1")},
    ),
    "What was the score of the 2022 football World Cup final?": (
        AnswerDraft(status="insufficient_evidence"),
        set(),
    ),
}


class ScriptedGemini:
    def __init__(self, *_args):
        pass

    def draft(self, question, evidence):
        draft, _ = CASES[question]
        by_id = {record["id"]: record["content"] for record in evidence}
        for item in draft.claims:
            assert all(quote.quote in by_id[quote.evidence_id] for quote in item.evidence)
        if draft.calculation:
            assert draft.calculation.evidence_id in by_id
        return draft

    def review(self, question, claims, evidence):
        assert CASES[question][0].calculation is None
        return ClaimReview(supported=[True] * len(claims))

    def close(self):
        pass


@pytest.fixture(scope="module")
def live_retrieval_client(textbook_path):
    if not all((PROJECT_ROOT / path).is_file() for path in (
        DEFAULT_MODEL_DIR / "model.safetensors", DEFAULT_INDEX_DIR / "index_manifest.json",
        "backend/data/processed/chunks.json", "backend/data/extracted/formulas.json",
        "backend/data/extracted/document_manifest.json",
    )):
        pytest.skip("Build the textbook and index artifacts to run the real-retriever API tests.")
    settings = Settings(_env_file=None, GEMINI_API_KEY="offline-test-placeholder", pdf_path=textbook_path)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.answering.service.GeminiAnswerProvider", ScriptedGemini)
        with TestClient(create_app(settings)) as client:
            health = client.get("/health").json()
            assert health["ready"] and health["retrieval_ready"] and health["document_ready"]
            yield client


@pytest.mark.parametrize("question", CASES)
def test_live_local_retrieval_and_public_ask_contract(live_retrieval_client, question):
    result = live_retrieval_client.post("/ask", json={"question": question})
    assert result.status_code == 200, result.text
    data = result.json()
    assert set(data) == {"answer", "sources"} and data["answer"]
    assert all(set(source) == {"section", "page", "type", "label"} for source in data["sources"])
    assert all(type(source["page"]) is int and 1 <= source["page"] <= 48 for source in data["sources"])
    expected = CASES[question][1]
    assert {(source["type"], source["page"], source["label"]) for source in data["sources"]} == expected
    if not expected:
        assert data == {"answer": ABSTENTION, "sources": []}
    if CASES[question][0].calculation:
        assert "Result: 203.8 thousand dollars." in data["answer"]
    if CASES[question][0].status == "correction":
        assert data["answer"].startswith("No.")
