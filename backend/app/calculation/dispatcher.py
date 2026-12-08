"""Allowlisted adapters from reviewed formula IDs to deterministic operations."""

from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ValidationError

from .operations import (
    AccuracyInputs,
    BayesInputs,
    Calculation,
    CalculationError,
    CentroidInputs,
    ErrorInputs,
    F1Inputs,
    GradientInputs,
    HouseInputs,
    InformationGainInputs,
    Inputs,
    LinearInputs,
    MedicalInputs,
    NetworkInputs,
    OddsInputs,
    OddsMultiplierInputs,
    PrecisionInputs,
    Real,
    RecallInputs,
    ResidualInputs,
    RMSEInputs,
    ScoreInputs,
    SoftmaxInputs,
    SpecificityInputs,
    accuracy,
    bayes_theorem,
    centroid,
    f1_score,
    gradient_step,
    house_price,
    information_gain,
    linear_prediction,
    logistic_odds,
    logistic_odds_multiplier,
    mean_absolute_error,
    mean_squared_error,
    medical_test,
    network_parameters,
    number,
    precision,
    recall,
    residual,
    root_mean_squared_error,
    sigmoid,
    softmax,
    specificity,
)


class LinearSingleInputs(Inputs):
    intercept: Real
    weight: Real
    feature: Real


@dataclass(frozen=True)
class Operation:
    inputs: type[BaseModel]
    calculate: Callable[[BaseModel], Calculation]
    # Alternative complete input sets for operations whose fields are optional.
    alternatives: tuple[tuple[str, ...], ...] = ()


def _house(inputs: BaseModel) -> Calculation:
    return house_price(HouseInputs.model_validate(inputs.model_dump()))


def _linear_single(inputs: BaseModel) -> Calculation:
    values = LinearSingleInputs.model_validate(inputs.model_dump())
    return linear_prediction(LinearInputs(
        intercept=values.intercept,
        weights=values.weight,
        features=values.feature,
    ))


def _linear_multiple(inputs: BaseModel) -> Calculation:
    return linear_prediction(LinearInputs.model_validate(inputs.model_dump()))


def _residual(inputs: BaseModel) -> Calculation:
    return residual(ResidualInputs.model_validate(inputs.model_dump()))


def _bayes(inputs: BaseModel) -> Calculation:
    return bayes_theorem(BayesInputs.model_validate(inputs.model_dump()))


def _gradient(inputs: BaseModel) -> Calculation:
    return gradient_step(GradientInputs.model_validate(inputs.model_dump()))


def _score(inputs: BaseModel) -> Calculation:
    return sigmoid(ScoreInputs.model_validate(inputs.model_dump()))


def _odds(inputs: BaseModel) -> Calculation:
    return logistic_odds(OddsInputs.model_validate(inputs.model_dump()))


def _odds_multiplier(inputs: BaseModel) -> Calculation:
    return logistic_odds_multiplier(OddsMultiplierInputs.model_validate(inputs.model_dump()))


def _mse(inputs: BaseModel) -> Calculation:
    return mean_squared_error(ErrorInputs.model_validate(inputs.model_dump()))


def _rmse(inputs: BaseModel) -> Calculation:
    return root_mean_squared_error(RMSEInputs.model_validate(inputs.model_dump()))


def _mae(inputs: BaseModel) -> Calculation:
    return mean_absolute_error(ErrorInputs.model_validate(inputs.model_dump()))


def _accuracy(inputs: BaseModel) -> Calculation:
    values = inputs.model_dump(exclude_none=True)
    if set(values) == {"tp", "tn", "total"}:
        correct = values["tp"] + values["tn"]
        if correct > values["total"]:
            raise CalculationError("A correct count cannot exceed its total.")
        return accuracy(AccuracyInputs(correct=correct, total=values["total"]))
    return accuracy(AccuracyInputs.model_validate(values))


def _precision(inputs: BaseModel) -> Calculation:
    return precision(PrecisionInputs.model_validate(inputs.model_dump()))


def _recall(inputs: BaseModel) -> Calculation:
    return recall(RecallInputs.model_validate(inputs.model_dump()))


def _specificity(inputs: BaseModel) -> Calculation:
    return specificity(SpecificityInputs.model_validate(inputs.model_dump()))


def _f1(inputs: BaseModel) -> Calculation:
    return f1_score(F1Inputs.model_validate(inputs.model_dump()))


def _information_gain(inputs: BaseModel) -> Calculation:
    return information_gain(InformationGainInputs.model_validate(inputs.model_dump()))


def _centroid(inputs: BaseModel) -> Calculation:
    return centroid(CentroidInputs.model_validate(inputs.model_dump()))


ERROR_INPUTS = (("residuals",), ("actual", "predicted"))

OPERATIONS: dict[str, Operation] = {
    "house-price-model": Operation(HouseInputs, _house),
    "linear-single-feature": Operation(LinearSingleInputs, _linear_single),
    "linear-multiple-features": Operation(LinearInputs, _linear_multiple),
    "regression-residual": Operation(ResidualInputs, _residual),
    "bayes-theorem": Operation(BayesInputs, _bayes),
    "medical-test-positive": Operation(MedicalInputs, medical_test),
    "gradient-descent-step": Operation(GradientInputs, _gradient),
    "sigmoid": Operation(ScoreInputs, _score),
    "odds": Operation(OddsInputs, _odds),
    "logistic-odds-multiplier": Operation(OddsMultiplierInputs, _odds_multiplier),
    "softmax": Operation(SoftmaxInputs, softmax),
    "mean-squared-error": Operation(ErrorInputs, _mse, ERROR_INPUTS),
    "root-mean-squared-error": Operation(RMSEInputs, _rmse, (*ERROR_INPUTS, ("mse",))),
    "mean-absolute-error": Operation(ErrorInputs, _mae, ERROR_INPUTS),
    "accuracy": Operation(AccuracyInputs, _accuracy, (("tp", "tn", "total"), ("correct", "total"), ("tp", "tn", "fp", "fn"))),
    "precision": Operation(PrecisionInputs, _precision, (("tp", "fp"), ("tp", "predicted_positive"))),
    "recall": Operation(RecallInputs, _recall, (("tp", "fn"), ("tp", "actual_positive"))),
    "specificity": Operation(SpecificityInputs, _specificity, (("tn", "fp"), ("tn", "actual_negative"))),
    "f1-score": Operation(F1Inputs, _f1, (
        ("precision", "recall"),
        ("tp", "fp", "fn"), ("tp", "predicted_positive", "actual_positive"),
        ("tp", "fp", "actual_positive"), ("tp", "predicted_positive", "fn"),
    )),
    "information-gain": Operation(InformationGainInputs, _information_gain),
    "cluster-centroid": Operation(CentroidInputs, _centroid),
    "network-parameters": Operation(NetworkInputs, network_parameters),
}


class MissingCalculationInputs(CalculationError):
    def __init__(self, names: tuple[str, ...]):
        self.names = names
        super().__init__("The calculation needs additional inputs.")


def validate_inputs(formula_id: str, values: dict[str, object]) -> BaseModel:
    operation = OPERATIONS.get(formula_id)
    if operation is None:
        raise CalculationError("That textbook calculation is not available.")
    try:
        validated = operation.inputs.model_validate(values)
    except ValidationError as error:
        details = error.errors(include_url=False)
        if details and all(item["type"] == "missing" for item in details):
            raise MissingCalculationInputs(tuple(item["loc"][0] for item in details)) from None
        raise CalculationError("The calculation inputs are invalid or outside the supported domain.") from None
    if any(value is None for value in values.values()):
        raise CalculationError("Omit missing calculation inputs rather than using null.")
    if operation.alternatives:
        fields = set(values)
        if not any(fields == set(option) for option in operation.alternatives):
            compatible = [option for option in operation.alternatives if fields < set(option)]
            if compatible:
                best = min(compatible, key=len)
                raise MissingCalculationInputs(tuple(name for name in best if name not in fields))
            raise CalculationError("The supplied variables mix incompatible ways to perform this calculation.")
    return validated


def execute(formula_id: str, inputs: BaseModel) -> Calculation:
    operation = OPERATIONS.get(formula_id)
    if operation is None or not isinstance(inputs, operation.inputs):
        raise CalculationError("The calculation operation or its inputs are invalid.")
    try:
        validated = validate_inputs(formula_id, inputs.model_dump(exclude_unset=True))
        result = operation.calculate(validated)
        number(result.value)
        return result
    except (OverflowError, ZeroDivisionError):
        raise CalculationError("The calculation result is outside the supported numeric range.") from None
