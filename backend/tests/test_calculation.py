import pytest

from app.answering.models import AnswerDraft
from app.answering.provider import ProviderFailure
from app.answering.service import AnswerService, FormulaCatalog, UnsupportedCalculation
from app.calculation.dispatcher import (
    MissingCalculationInputs,
    execute,
    validate_inputs,
)
from app.calculation.operations import CalculationError


class FakeRetriever:
    def __init__(self, evidence):
        self.evidence = evidence

    def search(self, _question):
        return {"evidence": self.evidence}


class FakeProvider:
    def __init__(self, draft):
        self.answer_draft = draft

    def draft(self, _question, _evidence):
        return self.answer_draft

    def review(self, _question, _claims, _evidence):
        raise AssertionError("Calculation answers do not use model-generated claims.")


def formula_evidence():
    return {
        "id": "chunk-formula-house-price-model",
        "parent_id": None,
        "type": "formula",
        "content": "Textbook house-price model: 40 + 2.1 × area − 1.5 × age.",
        "section": "3.2 Fitting by Least Squares",
        "label": "",
        "pdf_page": 16,
        "source_refs": [
            {
                "record_id": "content-p16-b011-l01",
                "type": "text",
                "pdf_page": 16,
                "section": "3.2 Fitting by Least Squares",
                "label": "",
            },
        ],
    }


def house_formula():
    return {
        "formula-house-price-model": {
            "id": "formula-house-price-model",
            "title": "Textbook house-price model",
            "variables": {
                "area": {"description": "Floor area", "unit": "m²"},
                "age": {"description": "Age of the house", "unit": "years"},
            },
            "output_unit": "thousand dollars",
            "source_refs": formula_evidence()["source_refs"],
        },
    }


def house_plan(inputs, provenance=None):
    return {
        "formula_id": "house-price-model",
        "evidence_id": "chunk-formula-house-price-model",
        "inputs": inputs,
        "input_units": {
            name: {"area": "m²", "age": "years"}[name]
            for name in inputs
        },
        "input_provenance": {
            name: (provenance or {}).get(name, [])
            for name in inputs
        },
    }


def test_calculation_is_deterministic_and_cites_the_method():
    plan = house_plan({"area": 100, "age": 10})
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    result = service.answer("Use an area of 100 m² and age 10 years.")

    assert "Result: 235 thousand dollars." in result["answer"]
    assert result["sources"] == [{
        "section": "3.2 Fitting by Least Squares",
        "page": 16,
        "type": "formula",
        "label": "",
    }]


def test_textbook_sourced_operands_are_cited_separately_from_the_method():
    area_record = {
        "id": "chunk-text-area",
        "parent_id": None,
        "type": "text",
        "content": "The example house has an area of 100 m².",
        "section": "3.2 Fitting by Least Squares",
        "label": "",
        "pdf_page": 15,
        "source_refs": [{
            "record_id": "content-p15-b009-l01",
            "type": "text",
            "pdf_page": 15,
            "section": "3.2 Fitting by Least Squares",
            "label": "",
        }],
    }
    plan = house_plan(
        {"area": 100, "age": 10},
        {"area": [area_record["id"]], "age": []},
    )
    service = AnswerService(
        FakeRetriever([formula_evidence(), area_record]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    result = service.answer("Use the example area and age 10 years.")

    assert "Result: 235 thousand dollars." in result["answer"]
    assert [source["page"] for source in result["sources"]] == [15, 16]


def test_calculation_rejects_an_operand_not_in_question_or_evidence():
    plan = house_plan({"area": 999, "age": 10})
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    with pytest.raises(ProviderFailure, match="unverified_calculation_input"):
        service.answer("Use an area of 100 m² and age 10 years.")


def test_calculation_asks_for_missing_user_inputs_and_cites_formula():
    plan = house_plan({"area": 100})
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    result = service.answer("Use an area of 100 m².")

    assert "age (Age of the house; years)" in result["answer"]
    assert result["sources"][0]["type"] == "formula"


def test_units_must_match_the_reviewed_formula_metadata():
    plan = house_plan({"area": 100, "age": 10})
    plan["input_units"]["area"] = "square feet"
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    with pytest.raises(ProviderFailure, match="invalid_calculation_units"):
        service.answer("Use an area of 100 m² and age 10 years.")


def test_physical_values_must_use_the_textbook_units_without_conversion():
    plan = house_plan({"area": 100, "age": 10})
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    with pytest.raises(CalculationError, match="stated unit"):
        service.answer("Use an area of 100 square feet and age 10 years.")


def test_operand_unit_must_be_attached_to_that_value_not_elsewhere_in_question():
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=house_plan({"area": 100, "age": 10}))),
        FormulaCatalog(house_formula()),
    )
    with pytest.raises(CalculationError, match="stated unit"):
        service.answer("Use 100 square feet and age 10 years, not the nearby 12 m² listing.")


def test_explicit_calculation_cannot_return_model_generated_arithmetic():
    evidence = formula_evidence()
    draft = AnswerDraft(status="answer", claims=[{
        "text": "The result is 9999.",
        "evidence": [{"evidence_id": evidence["id"], "quote": evidence["content"]}],
    }])
    service = AnswerService(FakeRetriever([evidence]), FakeProvider(draft), FormulaCatalog(house_formula()))
    with pytest.raises(ProviderFailure, match="missing_deterministic_calculation_plan"):
        service.answer("Calculate the house price with area 42 m² and age 3 years.")


def test_model_cannot_fill_a_missing_operand_from_an_unrequested_worked_example():
    evidence = formula_evidence()
    age_example = {
        **evidence, "id": "chunk-age-example", "type": "text", "content": "Age 10 years.",
    }
    plan = house_plan({"area": 100, "age": 10}, {"age": [age_example["id"]]})
    service = AnswerService(
        FakeRetriever([evidence, age_example]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )
    with pytest.raises(ProviderFailure, match="unrequested_calculation_example_inputs"):
        service.answer("Calculate the house price for area 100 m².")


def test_unsupported_registry_formula_is_not_executed():
    formula_id = "formula-euclidean-distance"
    formula = {
        formula_id: {
            "id": formula_id,
            "title": "Euclidean distance",
            "variables": {
                "left": {"description": "First point", "unit": "feature units"},
                "right": {"description": "Second point", "unit": "feature units"},
            },
            "output_unit": "distance units",
            "source_refs": formula_evidence()["source_refs"],
        },
    }
    evidence = {
        **formula_evidence(),
        "id": "chunk-formula-euclidean-distance",
        "content": "Euclidean distance between two points.",
    }
    plan = {
        "formula_id": "euclidean-distance",
        "evidence_id": evidence["id"],
        "inputs": {"left": [0, 0], "right": [3, 4]},
        "input_units": {"left": "feature units", "right": "feature units"},
        "input_provenance": {"left": [], "right": []},
    }
    service = AnswerService(
        FakeRetriever([evidence]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(formula),
    )

    with pytest.raises(UnsupportedCalculation):
        service.answer("Calculate the distance between (0, 0) and (3, 4).")


def test_calculation_cannot_use_formula_evidence_not_supplied_for_this_request():
    plan = house_plan({"area": 100, "age": 10})
    plan["evidence_id"] = "chunk-formula-from-another-request"
    service = AnswerService(
        FakeRetriever([formula_evidence()]),
        FakeProvider(AnswerDraft(status="answer", calculation=plan)),
        FormulaCatalog(house_formula()),
    )

    with pytest.raises(ProviderFailure, match="invalid_calculation_evidence"):
        service.answer("Use an area of 100 m² and age 10 years.")


def test_only_allowlisted_formula_operations_can_run():
    with pytest.raises(CalculationError, match="not available"):
        validate_inputs("unlisted-formula", {"x": 1})


def test_zero_probability_denominator_is_a_domain_error():
    inputs = validate_inputs(
        "odds",
        {"probability": 1.0},
    )
    with pytest.raises(CalculationError, match="denominator is zero"):
        execute("odds", inputs)


def test_required_calculator_inputs_are_reported_without_evaluating():
    with pytest.raises(MissingCalculationInputs) as error:
        validate_inputs("house-price-model", {"area": 100})
    assert error.value.names == ("age",)
