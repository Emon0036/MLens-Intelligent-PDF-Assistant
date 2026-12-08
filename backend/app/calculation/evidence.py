"""Book-specific evidence links and operand metadata for the calculation allowlist."""

from dataclasses import dataclass

from .dispatcher import OPERATIONS


@dataclass(frozen=True)
class SupplementalMethod:
    title: str
    unit: str
    variables: dict[str, tuple[str, str]]
    # Each anchor is verified against the immutable, hash-checked corpus.
    anchors: dict[str, str]
    basis: str


PROBABILITY = "probability (0–1)"
SUPPLEMENTAL = {
    "medical-test-positive": SupplementalMethod(
        "Disease probability given a positive test", "posterior probability",
        {
            "prevalence": ("Probability of having the condition", PROBABILITY),
            "sensitivity": ("Probability of a positive result for an affected person", PROBABILITY),
            "false_positive_rate": ("Probability of a positive result for an unaffected person", PROBABILITY),
        },
        {
            "chunk-content-p11-b009-l01": "A disease affects 1% of a population.",
            "chunk-formula-bayes-theorem": "Bayes’ theorem",
        },
        "Bayes’ theorem and the worked medical-test example on physical PDF page 11.",
    ),
    "softmax": SupplementalMethod(
        "Softmax probabilities", "probabilities",
        {"scores": ("Unnormalized class scores in class order", "score units")},
        {
            "chunk-text-046": "The softmax function turns a list of scores",
            "chunk-content-p22-b003-l01": "Softmax converts these to probabilities of about 66%, 24% and 10%.",
        },
        "Named softmax operation and corroborating worked example; the general equation is not printed.",
    ),
    "network-parameters": SupplementalMethod(
        "Fully connected network parameter count", "parameters",
        {"layers": ("Unit counts, from input layer to output layer", "units per layer")},
        {
            "chunk-figure-8.1.1": "46 parameters in all, including biases.",
            "chunk-text-086": "adds a bias",
        },
        "Figure 8.1.1 and Definition 8.1.1: weights between successive layers and biases on non-input units.",
    ),
}


EXTRA_VARIABLES = {
    "mean-squared-error": {
        "actual": ("Actual target values", "target units"), "predicted": ("Predicted target values", "target units"),
    },
    "accuracy": {
        "correct": ("Correct predictions", "examples"),
        "fp": ("False positives", "examples"), "fn": ("False negatives", "examples"),
    },
    "precision": {"predicted_positive": ("Total predicted positives", "examples")},
    "recall": {"actual_positive": ("Total actual positives", "examples")},
    "specificity": {"actual_negative": ("Total actual negatives", "examples")},
    "f1-score": {
        "tp": ("True positives", "examples"), "fp": ("False positives", "examples"),
        "fn": ("False negatives", "examples"), "predicted_positive": ("Total predicted positives", "examples"),
        "actual_positive": ("Total actual positives", "examples"),
    },
}
EXTRA_VARIABLES["mean-absolute-error"] = EXTRA_VARIABLES["mean-squared-error"]
EXTRA_VARIABLES["root-mean-squared-error"] = {
    **EXTRA_VARIABLES["mean-squared-error"], "residuals": ("Actual-minus-predicted differences", "target units"),
}

# Follow specific reviewed records, not general matches on an entire chapter.
COMPANIONS = {
    "chunk-content-p16-b011-l01": ("chunk-formula-house-price-model",),
    "chunk-table-5.3.2": tuple(
        f"chunk-formula-{name}" for name in ("accuracy", "precision", "recall", "specificity", "f1-score")
    ),
}
COMPANIONS["chunk-content-p26-b008-l01"] = COMPANIONS["chunk-table-5.3.2"]


def supports(formula_id: str, record: dict) -> bool:
    supplement = SUPPLEMENTAL.get(formula_id)
    if supplement:
        quote = supplement.anchors.get(record.get("id"))
        return quote is not None and quote in record.get("content", "")
    return record.get("id") == f"chunk-formula-{formula_id}" and record.get("type") == "formula"


def variable_details(items: dict[str, tuple[str, str]]) -> dict:
    return {name: {"description": description, "unit": unit} for name, (description, unit) in items.items()}


def tool_descriptions(evidence: list[dict]) -> list[dict]:
    result = []
    for formula_id, operation in OPERATIONS.items():
        matches = [record["id"] for record in evidence if supports(formula_id, record)]
        if matches:
            supplement = SUPPLEMENTAL.get(formula_id)
            details = supplement.variables if supplement else EXTRA_VARIABLES.get(formula_id, {})
            result.append({
                "formula_id": formula_id, "evidence_ids": matches,
                "input_schema": operation.inputs.model_json_schema(),
                "valid_combinations": operation.alternatives,
                "supplemental_input_units": {name: unit for name, (_, unit) in details.items()},
                **({"basis": supplement.basis} if supplement else {}),
            })
    return result


def supplement_records(corpus: dict[str, dict]) -> dict[str, dict]:
    result = {}
    for slug, method in SUPPLEMENTAL.items():
        if not all(supports(slug, corpus.get(key, {})) for key in method.anchors):
            raise ValueError(f"Missing verified calculation source for {slug}.")
        identifier = f"formula-{slug}"
        result[identifier] = {
            "id": identifier, "title": method.title, "output_unit": method.unit,
            "variables": variable_details(method.variables),
            "source_refs": [ref for key in method.anchors for ref in corpus[key]["source_refs"]],
        }
    return result
