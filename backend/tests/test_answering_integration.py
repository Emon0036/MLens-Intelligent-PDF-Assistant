import pytest

from app.answering.models import AnswerDraft
from app.answering.service import AnswerService, FormulaCatalog
from app.config import PROJECT_ROOT
from app.retrieval.corpus import load_corpus
from app.retrieval.embeddings import DEFAULT_MODEL_DIR
from app.retrieval.index import DEFAULT_INDEX_DIR
from app.retrieval.search import RetrievalOptions, Retriever


class HousePriceProvider:
    def __init__(self, formula):
        self.formula = formula

    def draft(self, _question, evidence):
        formula_id = self.formula["id"].removeprefix("formula-")
        evidence_id = f"chunk-{self.formula['id']}"
        if not any(record["id"] == evidence_id for record in evidence):
            raise AssertionError("The live retriever did not supply the complete formula evidence.")
        return AnswerDraft(
            status="answer",
            calculation={
                "formula_id": formula_id,
                "evidence_id": evidence_id,
                "inputs": {"area": 100, "age": 10},
                "input_units": {
                    name: variable["unit"]
                    for name, variable in self.formula["variables"].items()
                },
                "input_provenance": {"area": [], "age": []},
            },
        )

    def review(self, _question, _claims, _evidence):
        raise AssertionError("Deterministic calculations do not use model claim review.")


def test_real_retrieval_and_local_calculator_use_the_persisted_evidence(textbook_path):
    processed_dir = PROJECT_ROOT / "backend" / "data" / "processed"
    extracted_dir = PROJECT_ROOT / "backend" / "data" / "extracted"
    index_dir = PROJECT_ROOT / DEFAULT_INDEX_DIR
    model_dir = PROJECT_ROOT / DEFAULT_MODEL_DIR
    if not all(
        path.is_file()
        for path in (
            processed_dir / "chunks.json",
            processed_dir / "chunking_report.json",
            extracted_dir / "formulas.json",
            index_dir / "index_manifest.json",
            model_dir / "model.safetensors",
        )
    ):
        pytest.skip("Build the Phase 5/6 artifacts before running the live-retriever integration test.")

    corpus = load_corpus(processed_dir, textbook_path)
    formulas = FormulaCatalog.load(extracted_dir, processed_dir)
    formula = formulas.records["formula-house-price-model"]
    retriever = Retriever.open(corpus, index_dir, model_dir, RetrievalOptions())
    provider = HousePriceProvider(formula)
    service = AnswerService(retriever, provider, formulas)

    result = service.answer(
        "Use the textbook house-price model for area 100 m² and age 10 years."
    )

    assert "Result: 235 thousand dollars." in result["answer"]
    assert "- Formula: 40 + 2.1 × area - 1.5 × age\n" in result["answer"]
    assert any(source["type"] == "formula" and source["page"] == 16 for source in result["sources"])
