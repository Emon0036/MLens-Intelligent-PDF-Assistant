"""Resolve reviewed textbook formulas into a declarative, non-executing registry."""

import ast
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .knowledge_sources import Sources, load_json, source_references

REGISTRY_PATH = Path(__file__).with_name("formula_specs.json")
BINARY = {ast.Add: "add", ast.Sub: "subtract", ast.Mult: "multiply", ast.Div: "divide", ast.Pow: "power"}
FUNCTION_ARITY = {
    "mean": 1, "sum": 1, "sqrt": 1, "abs": 1, "exp": 1, "log": 1,
    "max": 2, "dot": 2, "count_different": 2, "greater_than": 2,
    "mean_coordinates": 1,
}


class Variable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["scalar", "probability", "count", "vector", "matrix", "categories"]
    description: str = Field(min_length=1)
    unit: str = Field(min_length=1)


class FormulaSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1)
    origin: Literal["printed_equation", "derived_from_text"]
    source_id: str
    anchor: str = Field(min_length=1)
    expression: str = Field(min_length=1, max_length=350)
    variables: dict[str, Variable]
    output_unit: str = Field(min_length=1)
    printed_display: str | None = None
    table_row: int | None = None
    context_ids: list[str] = Field(default_factory=list)
    worked_example_ids: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


def compile_expression(expression: str, variables: set[str]) -> dict:
    """Translate a small arithmetic grammar to JSON; never evaluate source text."""
    if any(not name.isidentifier() or name in FUNCTION_ARITY or name.startswith("_") for name in variables):
        raise ValueError("Invalid formula variable name.")
    used: set[str] = set()

    def visit(node: ast.AST) -> dict:
        if isinstance(node, ast.Constant) and type(node.value) in {int, float} and math.isfinite(node.value):
            return {"constant": node.value}
        if isinstance(node, ast.Name) and node.id in variables:
            used.add(node.id)
            return {"variable": node.id}
        if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
            return {"op": BINARY[type(node.op)], "args": [visit(node.left), visit(node.right)]}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return {"op": "negate", "args": [visit(node.operand)]}
        if (
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and FUNCTION_ARITY.get(node.func.id) == len(node.args) and not node.keywords
        ):
            return {"op": node.func.id, "args": [visit(arg) for arg in node.args]}
        raise ValueError(f"Unsupported formula expression element: {type(node).__name__}.")

    try:
        root = ast.parse(expression, mode="eval")
    except SyntaxError as error:
        raise ValueError("Invalid formula expression syntax.") from error
    tree = visit(root.body)
    if used != variables:
        raise ValueError("Formula variables do not match the machine expression.")
    return tree


def locate_anchor(spec: FormulaSpec, source: dict) -> str:
    if source.get("type") == "table":
        row, = [item for item in source["rows"] if item["row_number"] == spec.table_row]
        text = "\n".join(cell for cell in row["cells"] if cell is not None)
    elif source.get("type") == "figure":
        if source["crop_review"] != "manually_checked":
            raise ValueError(f"{spec.id}: figure equation has no crop review.")
        text = "\n".join(source["source_text"])
    else:
        text = source["content"]
    if spec.anchor not in text:
        raise ValueError(f"{spec.id}: expected wording not found in {spec.source_id}.")
    if spec.origin == "printed_equation" and not (
        source.get("content_type") == "formula"
        or source.get("type") in {"figure", "table"}
    ):
        raise ValueError(f"{spec.id}: printed equation must come from a formula, table or reviewed figure.")
    return spec.anchor


def build_registry(sources: Sources) -> list[dict]:
    specs = [FormulaSpec.model_validate(item) for item in load_json(REGISTRY_PATH)]
    by_id = sources.by_id
    rows = []
    printed_ids: list[str] = []
    for spec in specs:
        source = by_id[spec.source_id]
        anchor = locate_anchor(spec, source)
        context_ids = list(dict.fromkeys([*source.get("context_record_ids", []), *spec.context_ids]))
        context = [by_id[record_id] for record_id in context_ids]
        examples = [by_id[record_id] for record_id in spec.worked_example_ids]
        if any(record["content_type"] != "worked_example" for record in examples):
            raise ValueError(f"{spec.id}: worked-example link does not name a worked example.")
        references = source_references(source)
        if spec.table_row is not None:
            references[0]["table_row"] = spec.table_row
        references.extend(ref for record in context for ref in source_references(record))
        if source.get("content_type") == "formula" and spec.origin == "printed_equation":
            printed_ids.append(source["id"])
        if spec.printed_display and not (source.get("type") == "figure" and spec.origin == "printed_equation"):
            raise ValueError(f"{spec.id}: a display transcription is only permitted for a reviewed figure.")
        rows.append({
            "id": f"formula-{spec.id}",
            "type": "formula",
            "title": spec.title,
            "origin": spec.origin,
            "printed_form": (spec.printed_display or anchor) if spec.origin == "printed_equation" else None,
            "equation_number": source.get("label") if source.get("content_type") == "formula" else None,
            "source_excerpt": anchor,
            "section": source["section"],
            "pdf_page": source["pdf_page"],
            "expression": spec.expression,
            "machine_expression": compile_expression(spec.expression, set(spec.variables)),
            "variables": {name: variable.model_dump() for name, variable in spec.variables.items()},
            "output_unit": spec.output_unit,
            "constraints": spec.constraints,
            "explanatory_text": [{"record_id": record["id"], "content": record["content"]} for record in context],
            "worked_example_ids": spec.worked_example_ids,
            "source_refs": references,
        })
    numbered = {record["id"] for record in sources.text if record["content_type"] == "formula"}
    if len(printed_ids) != len(numbered) or set(printed_ids) != numbered:
        raise ValueError("The registry must include each extracted numbered equation once.")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate formula registry IDs.")
    return rows


def render_formula(formula: dict) -> str:
    origin = "Printed in the textbook" if formula["printed_form"] else "Derived from the textbook wording"
    header = f"{formula['title']} — {origin}"
    if formula["equation_number"]:
        header += f" ({formula['equation_number']})"
    paragraphs = [header, f"Source: {formula['source_excerpt']}"]
    if formula["printed_form"] and formula["printed_form"] != formula["source_excerpt"]:
        paragraphs.append(f"Rendered notation: {formula['printed_form']}")
    paragraphs.append(f"Machine expression: {formula['expression']}")
    paragraphs.extend(
        f"{name}: {variable['description']} ({variable['unit']})"
        for name, variable in formula["variables"].items()
    )
    paragraphs.append(f"Output unit: {formula['output_unit']}")
    paragraphs.extend(formula["constraints"])
    paragraphs.extend(item["content"] for item in formula["explanatory_text"])
    return "\n".join(paragraphs)
