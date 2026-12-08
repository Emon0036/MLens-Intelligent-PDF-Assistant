import math

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.answering.models import AnswerDraft
from app.answering.provider import ProviderFailure
from app.answering.service import AnswerService, FormulaCatalog, UnsupportedCalculation
from app.calculation.dispatcher import OPERATIONS, MissingCalculationInputs, execute, validate_inputs
from app.calculation.evidence import supplement_records
from app.calculation.operations import CalculationError
from app.calculation.provenance import verified_units
from app.config import PROJECT_ROOT, Settings
from app.main import create_app
from app.retrieval.corpus import load_corpus
from app.retrieval.embeddings import DEFAULT_MODEL_DIR
from app.retrieval.index import DEFAULT_INDEX_DIR
from app.retrieval.search import RetrievalOptions, Retriever


CASES = {
    "house-price-model": ({"area": 42, "age": 3}, 123.7),
    "linear-single-feature": ({"intercept": 2, "weight": 3, "feature": 4}, 14),
    "linear-multiple-features": ({"intercept": 1.5, "weights": [2, -0.5], "features": [3, 4]}, 5.5),
    "regression-residual": ({"actual": 5, "predicted": 9}, -4),
    "bayes-theorem": ({"likelihood": 0.6, "prior": 0.2, "evidence_probability": 0.25}, 0.48),
    "medical-test-positive": ({"prevalence": 0.08, "sensitivity": 0.9, "false_positive_rate": 0.03}, 0.72289156626506),
    "gradient-descent-step": ({"old_weights": [3, -2], "learning_rate": 0.2, "gradient": [4, -1]}, [2.2, -1.8]),
    "sigmoid": ({"score": 0.7}, 0.6681877721681662),
    "odds": ({"probability": 0.8}, 4.0),
    "logistic-odds-multiplier": ({"weight": 0.8, "feature_change": 2}, 4.953032424395115),
    "softmax": ({"scores": [1001, 1000, 999]}, [0.66524095577482, 0.244728471054798, 0.09003057317038]),
    "mean-squared-error": ({"actual": [4, 8], "predicted": [5, 5]}, 5),
    "root-mean-squared-error": ({"residuals": [3, 4]}, math.sqrt(12.5)),
    "mean-absolute-error": ({"residuals": [-2, 5, 2]}, 3),
    "accuracy": ({"tp": 12, "tn": 48, "fp": 4, "fn": 6}, 6 / 7),
    "precision": ({"tp": 8, "fp": 4}, 2 / 3),
    "recall": ({"tp": 18, "actual_positive": 20}, 0.9),
    "specificity": ({"tn": 18, "fp": 2}, 0.9),
    "f1-score": ({"tp": 27, "predicted_positive": 45, "actual_positive": 30}, 0.72),
    "information-gain": ({"parent_impurity": 0.8, "child_sizes": [30, 10], "child_impurities": [0.5, 0.2]}, 0.375),
    "cluster-centroid": ({"points": [[1, 2], [5, 8], [0, -4]]}, [2, 2]),
    "network-parameters": ({"layers": [2, 3, 1]}, 13),
}

INVALID = {
    "house-price-model": {"area": 0, "age": -1},
    "linear-single-feature": {"intercept": 1, "weight": 2, "feature": True},
    "linear-multiple-features": {"intercept": 1, "weights": [2], "features": [1, 2]},
    "regression-residual": {"actual": float("inf"), "predicted": 9},
    "bayes-theorem": {"likelihood": 0.9, "prior": 0.8, "evidence_probability": 0.12},
    "medical-test-positive": {"prevalence": 0, "sensitivity": 0.95, "false_positive_rate": 0},
    "gradient-descent-step": {"old_weights": [3, -2], "learning_rate": 0.2, "gradient": 1},
    "sigmoid": {"score": float("nan")},
    "odds": {"probability": 1},
    "logistic-odds-multiplier": {"weight": 1000, "feature_change": 2},
    "softmax": {"scores": []},
    "mean-squared-error": {"residuals": [1e200]},
    "root-mean-squared-error": {"mse": -1},
    "mean-absolute-error": {"actual": [1], "predicted": [2, 3]},
    "accuracy": {"correct": 4, "total": 3},
    "precision": {"tp": 0, "fp": 0},
    "recall": {"tp": 0, "actual_positive": 0},
    "specificity": {"tn": -1, "fp": 2},
    "f1-score": {"precision": 0, "recall": 0},
    "information-gain": {"parent_impurity": 0.8, "child_sizes": [0, 0], "child_impurities": [0.5, 0.2]},
    "cluster-centroid": {"points": [[1, 2], [5]]},
    "network-parameters": {"layers": [2, 0, 1]},
}


def run(slug, values):
    return execute(slug, validate_inputs(slug, values))


def test_every_registered_operation_has_valid_and_invalid_cases():
    assert CASES.keys() == INVALID.keys() == OPERATIONS.keys()


@pytest.mark.parametrize("slug", CASES)
def test_each_operation_calculates_new_values_and_intermediate_steps(slug):
    values, expected = CASES[slug]
    result = run(slug, values)
    assert result.value == pytest.approx(expected)
    assert all(step.strip() for step in result.steps) and result.steps


@pytest.mark.parametrize("slug", INVALID)
def test_each_operation_rejects_invalid_inputs_or_domains(slug):
    with pytest.raises(CalculationError):
        run(slug, INVALID[slug])


def test_source_examples_confirm_softmax_and_network_math():
    # Independent checks of the book's approximate Softmax output and its
    # explicit total for the fully connected diagram.
    result = run("softmax", {"scores": [2, 1, 0.1]})
    assert [round(p * 100) for p in result.value] == [66, 24, 10]
    assert run("network-parameters", {"layers": [3, 4, 4, 2]}).value == 46
    assert run("medical-test-positive", {"prevalence": 0.01, "sensitivity": 0.95, "false_positive_rate": 0.05}).value == pytest.approx(95 / 590)


def test_boundaries_preserve_numerical_stability():
    assert run("sigmoid", {"score": 1000}).value == 1
    assert run("sigmoid", {"score": -1000}).value == 0
    assert run("gradient-descent-step", {"old_weights": 2, "learning_rate": 0, "gradient": 6}).value == 2
    assert run("root-mean-squared-error", {"residuals": [1.5e308, 1.5e308]}).value == pytest.approx(1.5e308)
    assert run("odds", {"probability": 0}).value == 0
    assert run("f1-score", {"precision": 1e-250, "recall": 1e-250}).value == pytest.approx(1e-250, abs=0)
    with pytest.raises(CalculationError, match="denominator is zero"):
        run("bayes-theorem", {"likelihood": 0, "prior": 0.2, "evidence_probability": 0})


def test_partial_and_incompatible_input_combinations_stay_distinct():
    with pytest.raises(MissingCalculationInputs) as error:
        validate_inputs("mean-squared-error", {"actual": [3, 4]})
    assert error.value.names == ("predicted",)
    with pytest.raises(CalculationError, match="mix incompatible"):
        validate_inputs("precision", {"tp": 10, "fp": 4, "predicted_positive": 14})


@pytest.fixture(scope="module")
def persisted(textbook_path):
    processed = PROJECT_ROOT / "backend/data/processed"
    extracted = PROJECT_ROOT / "backend/data/extracted"
    index = PROJECT_ROOT / DEFAULT_INDEX_DIR
    model = PROJECT_ROOT / DEFAULT_MODEL_DIR
    if not all(path.exists() for path in (processed / "chunks.json", extracted / "formulas.json", index / "index_manifest.json", model / "model.safetensors")):
        pytest.skip("Build the textbook artifacts and retrieval index first.")
    corpus = load_corpus(processed, textbook_path)
    catalog = FormulaCatalog.load(extracted, processed)
    catalog = FormulaCatalog({**catalog.records, **supplement_records(corpus.chunks)})
    return catalog, Retriever.open(corpus, index, model, RetrievalOptions())


def test_all_registered_calculations_link_to_real_textbook_sources(persisted):
    catalog, retriever = persisted
    corpus = retriever.corpus.chunks
    source_ids = {ref["record_id"] for record in corpus.values() for ref in record["source_refs"]}
    for slug in OPERATIONS:
        entry = catalog.records[f"formula-{slug}"]
        assert entry["source_refs"]
        assert all(ref["record_id"] in source_ids and 1 <= ref["pdf_page"] <= 48 for ref in entry["source_refs"])


def plan(slug, evidence_id, values, units):
    return {
        "formula_id": slug, "evidence_id": evidence_id, "inputs": values,
        "input_units": units, "input_provenance": {key: [] for key in values},
    }


class Proposes:
    def __init__(self, *proposals):
        self.proposals = proposals

    def draft(self, question, evidence):
        assert all(item["evidence_id"] in {record["id"] for record in evidence} for item in self.proposals)
        return AnswerDraft(status="answer", calculations=self.proposals)

    def review(self, *args):
        pytest.fail("A model must not rewrite or review a validated Python calculation.")


@pytest.mark.parametrize("question,proposal,expected,page,kind", [
    ("Calculate the probability of disease given a positive medical test with prevalence 8%, sensitivity 90%, and false positive rate 3%.",
     plan("medical-test-positive", "chunk-content-p11-b009-l01", CASES["medical-test-positive"][0],
          {key: "probability (0–1)" for key in CASES["medical-test-positive"][0]}),
     "0.722891566265", 11, "text"),
    ("Compute softmax probabilities for scores [1001, 1000, 999].",
     plan("softmax", "chunk-content-p22-b003-l01", CASES["softmax"][0], {"scores": "score units"}),
     "[0.665240955775, 0.244728471055, 0.0900305731704]", 22, "text"),
    ("How many parameters does a fully connected network like Figure 8.1.1 have with layers [2, 3, 1]?",
     plan("network-parameters", "chunk-figure-8.1.1", CASES["network-parameters"][0], {"layers": "units per layer"}),
     "13 parameters", 39, "figure"),
])
def test_real_retrieval_and_mock_planner_select_grounded_new_calculations(persisted, question, proposal, expected, page, kind):
    catalog, retriever = persisted
    result = AnswerService(retriever, Proposes(proposal), catalog).answer(question)
    assert f"Result: {expected}" in result["answer"]
    assert any(source["page"] == page and source["type"] == kind for source in result["sources"])


def test_multiple_metrics_use_raw_counts_and_cite_the_printed_table(persisted):
    catalog, retriever = persisted
    question = "Use Table 5.3.2 to calculate precision and recall given TP 18, FP 6 and FN 2."
    precision = plan("precision", "chunk-formula-precision", {"tp": 18, "fp": 6}, {"tp": "examples", "fp": "examples"})
    recall = plan("recall", "chunk-formula-recall", {"tp": 18, "fn": 2}, {"tp": "examples", "fn": "examples"})
    service = AnswerService(retriever, Proposes(precision, recall), catalog)
    with TestClient(create_app(Settings(_env_file=None, GEMINI_API_KEY=None), answer_service=service)) as client:
        response = client.post("/ask", json={"question": question})
    assert response.status_code == 200
    result = response.json()
    assert "Result: 0.75" in result["answer"] and "Result: 0.9" in result["answer"]
    assert any(source["label"] == "Table 5.3.2" and source["page"] == 26 for source in result["sources"])


def test_planner_cannot_supply_code_or_computed_result():
    proposal = plan("sigmoid", "chunk-formula-sigmoid", {"score": "do something"}, {"score": "dimensionless"})
    with pytest.raises(ValidationError):
        AnswerDraft(status="answer", calculation=proposal)
    proposal["inputs"]["score"] = 1.5
    proposal["result"] = 9999
    with pytest.raises(ValidationError):
        AnswerDraft(status="answer", calculation=proposal)


def test_operand_provenance_preserves_order_multiplicity_and_percentage_units():
    assert verified_units("scores", [9, 3], "score units", "scores [9, 3]") == {""}
    assert not verified_units("scores", [3, 9], "score units", "scores [9, 3]")
    assert not verified_units("scores", [3, 3], "score units", "scores [9, 3]")
    assert verified_units("prior", 0.25, "probability (0–1)", "prior 25%.") == {"percent"}
    assert not verified_units("prior", 0.25, "probability (0–1)", "prior 0.25%.")
    with pytest.raises(CalculationError, match="stated unit"):
        verified_units("tp", 25, "examples", "percentage of positives was 25%.")
