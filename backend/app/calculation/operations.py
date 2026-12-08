"""Validated MLens textbook calculations. No expressions are executed."""

import math
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Real = FiniteFloat
Nonnegative = Annotated[FiniteFloat, Field(ge=0)]
Probability = Annotated[FiniteFloat, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=0, le=2**53 - 1)]
PositiveCount = Annotated[Count, Field(gt=0)]
Vector = Annotated[list[Real], Field(min_length=1, max_length=256)]
Matrix = Annotated[list[Vector], Field(min_length=1, max_length=256)]
Value = float | int | list[float]


class Inputs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class CalculationError(ValueError):
    """A user-correctable input or mathematical-domain problem."""


@dataclass(frozen=True)
class Calculation:
    value: Value
    steps: tuple[str, ...]
    unit: str = ""


def number(value: Value) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(number(item) for item in value) + "]"
    if not math.isfinite(value):
        raise CalculationError("The calculation produced a non-finite value.")
    return str(value) if isinstance(value, int) else format(value, ".12g")


def safe_ratio(numerator: float, denominator: float, name: str) -> float:
    if denominator == 0:
        raise CalculationError(f"{name} is undefined because the denominator is zero.")
    return numerator / denominator


def paired(left: Real | Vector, right: Real | Vector) -> list[tuple[float, float]]:
    if isinstance(left, list) != isinstance(right, list):
        raise CalculationError("The two inputs must both be scalars or both be vectors.")
    if isinstance(left, list):
        if len(left) != len(right):
            raise CalculationError("The two vectors must have the same length.")
        return list(zip(left, right, strict=True))
    return [(left, right)]


class HouseInputs(Inputs):
    area: Nonnegative
    age: Nonnegative


def house_price(inputs: HouseInputs) -> Calculation:
    # Coefficients transcribed from the fitted model on physical PDF page 16.
    area_term, age_term = 2.1 * inputs.area, -1.5 * inputs.age
    return Calculation(
        math.fsum([40, area_term, age_term]),
        (
            f"Area contribution: 2.1 × {number(inputs.area)} = {number(area_term)}.",
            f"Age contribution: −1.5 × {number(inputs.age)} = {number(age_term)}.",
            f"Add the intercept: 40 + ({number(area_term)}) + ({number(age_term)}).",
        ),
        "thousand dollars",
    )


class LinearInputs(Inputs):
    intercept: Real
    weights: Real | Vector
    features: Real | Vector


def linear_prediction(inputs: LinearInputs) -> Calculation:
    products = [weight * feature for weight, feature in paired(inputs.weights, inputs.features)]
    return Calculation(
        math.fsum([inputs.intercept, *products]),
        (
            f"Multiply each weight by its feature: {number(products)}.",
            f"Add the intercept {number(inputs.intercept)} to the sum of those products.",
        ),
        "target units",
    )


class ResidualInputs(Inputs):
    actual: Real
    predicted: Real


def residual(inputs: ResidualInputs) -> Calculation:
    return Calculation(inputs.actual - inputs.predicted, (
        f"Actual minus predicted: {number(inputs.actual)} − ({number(inputs.predicted)}).",
    ), "target units")


class BayesInputs(Inputs):
    likelihood: Probability
    prior: Probability
    evidence_probability: Probability


def bayes_theorem(inputs: BayesInputs) -> Calculation:
    joint = inputs.likelihood * inputs.prior
    evidence = inputs.evidence_probability
    if joint > evidence and not math.isclose(joint, evidence, abs_tol=0, rel_tol=1e-12):
        raise CalculationError("The joint probability exceeds the probability of the evidence.")
    if evidence > joint + (1 - inputs.prior) + 1e-12:
        raise CalculationError("The evidence probability is inconsistent with the prior and likelihood.")
    value = safe_ratio(joint, evidence, "The posterior probability")
    return Calculation(min(value, 1.0), (
        f"Joint probability: {number(inputs.likelihood)} × {number(inputs.prior)} = {number(joint)}.",
        f"Divide by the evidence probability {number(evidence)}.",
    ), "probability")


class MedicalInputs(Inputs):
    prevalence: Probability
    sensitivity: Probability
    false_positive_rate: Probability


def medical_test(inputs: MedicalInputs) -> Calculation:
    true_positive = inputs.prevalence * inputs.sensitivity
    false_positive = (1 - inputs.prevalence) * inputs.false_positive_rate
    positive = math.fsum([true_positive, false_positive])
    return Calculation(safe_ratio(true_positive, positive, "Disease given a positive test"), (
        f"True-positive share: {number(inputs.prevalence)} × {number(inputs.sensitivity)} = {number(true_positive)}.",
        f"False-positive share: (1 − {number(inputs.prevalence)}) × {number(inputs.false_positive_rate)} = {number(false_positive)}.",
        f"Divide the true-positive share by the total positive share {number(positive)}.",
    ), "probability")


class GradientInputs(Inputs):
    old_weights: Real | Vector
    learning_rate: Nonnegative
    gradient: Real | Vector


def gradient_step(inputs: GradientInputs) -> Calculation:
    pairs = paired(inputs.old_weights, inputs.gradient)
    steps = [inputs.learning_rate * gradient for _, gradient in pairs]
    weights = [weight - step for (weight, _), step in zip(pairs, steps, strict=True)]
    return Calculation(weights if isinstance(inputs.old_weights, list) else weights[0], (
        f"Learning rate × gradient: {number(inputs.learning_rate)} × {number(inputs.gradient)}.",
        f"Subtract {number(steps)} component by component from the old weights {number(inputs.old_weights)}.",
    ))


class ScoreInputs(Inputs):
    score: Real


def sigmoid(inputs: ScoreInputs) -> Calculation:
    exp_term = math.exp(-abs(inputs.score))
    value = 1 / (1 + exp_term) if inputs.score >= 0 else exp_term / (1 + exp_term)
    steps = (
        f"Substitute score {number(inputs.score)} into sigmoid(z) = 1 / (1 + exp(−z)).",
        f"The stable exponential term exp(−|z|) is {number(exp_term)}.",
    )
    if value == 0 or value == 1:
        steps += ("An extreme score rounds this probability to an endpoint at floating-point precision.",)
    return Calculation(value, steps, "probability")


class OddsInputs(Inputs):
    probability: Probability


def logistic_odds(inputs: OddsInputs) -> Calculation:
    complement = 1 - inputs.probability
    return Calculation(safe_ratio(inputs.probability, complement, "Odds"), (
        f"Probability of the complement: 1 − {number(inputs.probability)} = {number(complement)}.",
        f"Divide the event probability by {number(complement)}.",
    ), "odds")


class OddsMultiplierInputs(Inputs):
    weight: Real
    feature_change: Real


def logistic_odds_multiplier(inputs: OddsMultiplierInputs) -> Calculation:
    change = inputs.weight * inputs.feature_change
    value = math.exp(change)
    if value == 0:
        raise CalculationError("The odds multiplier is too small to represent.")
    return Calculation(value, (
        f"Log-odds change: {number(inputs.weight)} × {number(inputs.feature_change)} = {number(change)}.",
        "Exponentiate the log-odds change to obtain the odds multiplier.",
    ), "× odds")


class SoftmaxInputs(Inputs):
    scores: Vector


def softmax(inputs: SoftmaxInputs) -> Calculation:
    maximum = max(inputs.scores)
    exponentials = [math.exp(score - maximum) for score in inputs.scores]
    total = math.fsum(exponentials)
    probabilities = [value / total for value in exponentials]
    steps = (
        f"Subtract the maximum score {number(maximum)} from every score, then exponentiate.",
        f"Divide each exponential by their sum {number(total)}.",
    )
    if 0 in probabilities:
        steps += ("Some very small probabilities round to zero at floating-point precision.",)
    return Calculation(probabilities, steps, "probabilities")


class ErrorInputs(Inputs):
    residuals: Vector | None = None
    actual: Vector | None = None
    predicted: Vector | None = None


class RMSEInputs(ErrorInputs):
    mse: Nonnegative | None = None


def error_values(inputs: ErrorInputs) -> tuple[list[float], str]:
    if inputs.residuals is not None:
        if inputs.actual is not None or inputs.predicted is not None:
            raise CalculationError("Provide residuals or actual and predicted values, not both.")
        return inputs.residuals, f"Use the supplied residuals {number(inputs.residuals)}."
    if inputs.actual is None or inputs.predicted is None:
        raise CalculationError("Provide residuals or both actual and predicted values.")
    values = [actual - predicted for actual, predicted in paired(inputs.actual, inputs.predicted)]
    return values, f"Actual minus predicted for each pair: {number(values)}."


def mean_squared_error(inputs: ErrorInputs) -> Calculation:
    errors, first = error_values(inputs)
    value = math.fsum((error / math.sqrt(len(errors))) ** 2 for error in errors)
    return Calculation(value, (first, f"Square the residuals and average the {len(errors)} squared values."), "target units²")


def root_mean_squared_error(inputs: RMSEInputs) -> Calculation:
    if inputs.mse is not None:
        if any(value is not None for value in (inputs.residuals, inputs.actual, inputs.predicted)):
            raise CalculationError("Provide MSE or the observations/residuals, not both.")
        return Calculation(math.sqrt(inputs.mse), (
            f"Take the square root of MSE {number(inputs.mse)}.",
        ), "target units")
    errors, first = error_values(inputs)
    # Scale before taking the norm: the mean and root can be representable
    # even where an individual squared residual is not.
    divisor = math.sqrt(len(errors))
    value = math.hypot(*(error / divisor for error in errors))
    return Calculation(value, (first, "Take the square root of the mean of the squared residuals."), "target units")


def mean_absolute_error(inputs: ErrorInputs) -> Calculation:
    errors, first = error_values(inputs)
    return Calculation(math.fsum(abs(error) / len(errors) for error in errors), (
        first, f"Average the absolute values across {len(errors)} residuals.",
    ), "target units")


class AccuracyInputs(Inputs):
    correct: Count | None = None
    total: Count | None = None
    tp: Count | None = None
    tn: Count | None = None
    fp: Count | None = None
    fn: Count | None = None


def accuracy(inputs: AccuracyInputs) -> Calculation:
    counts = (inputs.tp, inputs.tn, inputs.fp, inputs.fn)
    if inputs.correct is not None or inputs.total is not None:
        if any(value is not None for value in counts) or inputs.correct is None or inputs.total is None:
            raise CalculationError("Provide either correct and total counts, or all four confusion-matrix counts.")
        return fraction(inputs.correct, inputs.total, "Accuracy", "correct / total")
    if any(value is None for value in counts):
        raise CalculationError("Provide correct and total, or all four counts TP, TN, FP and FN.")
    return fraction(inputs.tp + inputs.tn, sum(counts), "Accuracy", "(TP + TN) / (TP + TN + FP + FN)")


def fraction(numerator: Count, denominator: Count, name: str, formula: str) -> Calculation:
    if numerator > denominator:
        raise CalculationError("A correct count cannot exceed its total.")
    return Calculation(safe_ratio(numerator, denominator, name), (
        f"{formula}: {numerator} / {denominator}.",
    ), "probability")


def count_total(correct: Count, incorrect: Count | None, total: Count | None, names: str) -> int:
    if (incorrect is None) == (total is None):
        raise CalculationError(f"Provide exactly one of {names}.")
    if total is not None:
        if correct > total:
            raise CalculationError("A correct count cannot exceed its total.")
        return total
    return correct + incorrect


class PrecisionInputs(Inputs):
    tp: Count
    fp: Count | None = None
    predicted_positive: Count | None = None


def precision(inputs: PrecisionInputs) -> Calculation:
    total = count_total(inputs.tp, inputs.fp, inputs.predicted_positive, "FP or the total predicted positives")
    return fraction(inputs.tp, total, "Precision", "TP / predicted positives")


class RecallInputs(Inputs):
    tp: Count
    fn: Count | None = None
    actual_positive: Count | None = None


def recall(inputs: RecallInputs) -> Calculation:
    total = count_total(inputs.tp, inputs.fn, inputs.actual_positive, "FN or the total actual positives")
    return fraction(inputs.tp, total, "Recall", "TP / actual positives")


class SpecificityInputs(Inputs):
    tn: Count
    fp: Count | None = None
    actual_negative: Count | None = None


def specificity(inputs: SpecificityInputs) -> Calculation:
    total = count_total(inputs.tn, inputs.fp, inputs.actual_negative, "FP or the total actual negatives")
    return fraction(inputs.tn, total, "Specificity", "TN / actual negatives")


class F1Inputs(Inputs):
    precision: Probability | None = None
    recall: Probability | None = None
    tp: Count | None = None
    fp: Count | None = None
    fn: Count | None = None
    predicted_positive: Count | None = None
    actual_positive: Count | None = None


def f1_score(inputs: F1Inputs) -> Calculation:
    p, r = inputs.precision, inputs.recall
    count_inputs = (inputs.tp, inputs.fp, inputs.fn, inputs.predicted_positive, inputs.actual_positive)
    if p is not None or r is not None:
        if p is None or r is None or any(value is not None for value in count_inputs):
            raise CalculationError("Provide either precision and recall or confusion counts, not a mixture.")
    else:
        if inputs.tp is None:
            raise CalculationError("Provide precision and recall, or TP with false counts or positive totals.")
        predicted = count_total(inputs.tp, inputs.fp, inputs.predicted_positive, "FP or the total predicted positives")
        actual = count_total(inputs.tp, inputs.fn, inputs.actual_positive, "FN or the total actual positives")
        p = safe_ratio(inputs.tp, predicted, "Precision")
        r = safe_ratio(inputs.tp, actual, "Recall")
    smaller, larger = sorted((p, r))
    if larger == 0:
        raise CalculationError("F1 is undefined because the denominator is zero.")
    value = smaller / (0.5 + 0.5 * (smaller / larger))
    return Calculation(value, (
        f"Precision = {number(p)} and recall = {number(r)}.",
        f"Harmonic mean: 2 × {number(p)} × {number(r)} / ({number(p)} + {number(r)}).",
    ), "probability")


class InformationGainInputs(Inputs):
    parent_impurity: Nonnegative
    child_sizes: Annotated[list[Count], Field(min_length=1, max_length=256)]
    child_impurities: Annotated[list[Nonnegative], Field(min_length=1, max_length=256)]


def information_gain(inputs: InformationGainInputs) -> Calculation:
    children = paired(inputs.child_sizes, inputs.child_impurities)
    total = sum(inputs.child_sizes)
    if not total:
        raise CalculationError("At least one child must contain examples.")
    weighted = math.fsum(size / total * impurity for size, impurity in children)
    return Calculation(inputs.parent_impurity - weighted, (
        f"Weight each child impurity by its share of the {total} examples.",
        f"Child weighted average = {number(weighted)}; subtract it from {number(inputs.parent_impurity)}.",
    ), "impurity units")


class CentroidInputs(Inputs):
    points: Matrix


def centroid(inputs: CentroidInputs) -> Calculation:
    if any(len(row) != len(inputs.points[0]) for row in inputs.points):
        raise CalculationError("All points must have the same number of coordinates.")
    count = len(inputs.points)
    coordinates = [math.fsum(value / count for value in column) for column in zip(*inputs.points, strict=True)]
    return Calculation(coordinates, (
        f"Average each coordinate across the {count} points.",
    ), "coordinate units")


class NetworkInputs(Inputs):
    layers: Annotated[list[PositiveCount], Field(min_length=2, max_length=256)]


def network_parameters(inputs: NetworkInputs) -> Calculation:
    contributions = [(left, right, left * right + right) for left, right in zip(inputs.layers, inputs.layers[1:])]
    return Calculation(sum(total for _, _, total in contributions), (
        "Each adjacent layer pair contributes one weight per connection and one bias per destination unit.",
        *(f"{left} → {right}: {left} × {right} weights + {right} biases = {total}."
          for left, right, total in contributions),
    ), "parameters")
