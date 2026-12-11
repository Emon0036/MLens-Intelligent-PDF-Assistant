"""Ground retrieved evidence, verify claims, and construct API-safe citations."""

import json
import logging
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from ..calculation.dispatcher import (
    OPERATIONS,
    MissingCalculationInputs,
    execute,
    validate_inputs,
)
from ..calculation.operations import CalculationError, number
from ..calculation.evidence import (
    COMPANIONS, EXTRA_VARIABLES, SUPPLEMENTAL, supplement_records, supports, variable_details,
)
from ..calculation.provenance import verified_units
from ..config import PROJECT_ROOT, Settings
from ..retrieval.corpus import load_corpus
from ..retrieval.embeddings import DEFAULT_MODEL_DIR
from ..retrieval.index import DEFAULT_INDEX_DIR, IndexStateError
from ..retrieval.search import RetrievalOptions, Retriever
from .groq_provider import GroqAnswerProvider
from .models import AnswerDraft, CalculationPlan, Claim
from .provider import (
    GeminiAnswerProvider,
    ProviderFailure,
    requires_calculation,
)

logger = logging.getLogger(__name__)
ABSTENTION = "The textbook does not contain enough information to answer this question."
EXAMPLE_REQUEST = re.compile(r"\b(?:examples?|(?:table|figure)\s+(?:[a-z]|\d+)\.\d+\.\d+)\b", re.I)
SUPPORTED_TYPES = {"text", "table", "figure", "formula"}
YES_NO_QUESTION = re.compile(r"^\s*(?:does|do|did|is|are|can|will)\b", re.I)


class AnswerServiceUnavailable(Exception):
    """Local model, corpus, or index is not ready to serve a request."""


class UnsupportedCalculation(CalculationError):
    """A requested formula has no implemented deterministic operation."""


class AnswerProvider(Protocol):
    def draft(self, question: str, evidence: list[dict]) -> AnswerDraft: ...

    def review(self, question: str, claims: list[dict], evidence: list[dict]): ...


@dataclass(frozen=True)
class FormulaCatalog:
    records: dict[str, dict]

    @classmethod
    def load(cls, extracted_dir: Path, processed_dir: Path) -> "FormulaCatalog":
        try:
            report = json.loads((processed_dir / "chunking_report.json").read_bytes())
            formula_bytes = (extracted_dir / "formulas.json").read_bytes()
            formulas = json.loads(formula_bytes)
        except (OSError, json.JSONDecodeError) as error:
            raise AnswerServiceUnavailable("Formula artifacts are missing or unreadable.") from error
        expected = report.get("output_sha256", {}).get("formulas")
        if (
            report.get("schema_version") != 1
            or report.get("validation", {}).get("status") != "passed"
            or not isinstance(expected, str)
            or sha256(formula_bytes).hexdigest() != expected
            or not isinstance(formulas, list)
        ):
            raise AnswerServiceUnavailable("Formula artifacts are stale or incompatible.")
        records: dict[str, dict] = {}
        for formula in formulas:
            if (
                not isinstance(formula, dict)
                or not isinstance(formula.get("id"), str)
                or not formula["id"].startswith("formula-")
                or not isinstance(formula.get("title"), str)
                or not isinstance(formula.get("variables"), dict)
                or not isinstance(formula.get("output_unit"), str)
                or not isinstance(formula.get("source_refs"), list)
                or formula["id"] in records
                or any(
                    not isinstance(name, str)
                    or not isinstance(variable, dict)
                    or not isinstance(variable.get("description"), str)
                    or not isinstance(variable.get("unit"), str)
                    for name, variable in formula.get("variables", {}).items()
                )
            ):
                raise AnswerServiceUnavailable("Formula metadata is invalid.")
            records[formula["id"]] = formula
        return cls(records)


def _citation_records(record: dict) -> list[dict]:
    identifier = record.get("id")
    kind = record.get("type")
    section = record.get("section")
    page = record.get("pdf_page")
    label = record.get("label")
    refs = record.get("source_refs")
    content = record.get("content")
    if (
        not isinstance(identifier, str) or not identifier
        or not isinstance(kind, str) or kind not in SUPPORTED_TYPES
        or not isinstance(section, str) or not section.strip()
        or type(page) is not int or not 1 <= page <= 48
        or not isinstance(label, str)
        or not isinstance(content, str) or not content.strip()
        or not isinstance(refs, list) or not refs
    ):
        raise ProviderFailure("invalid_evidence_metadata")
    if kind in {"table", "figure"} and label and not label.startswith(f"{kind.title()} "):
        raise ProviderFailure("invalid_evidence_label")
    if kind in {"text", "formula"} and label:
        raise ProviderFailure("invalid_evidence_label")

    citations = []
    for ref in refs:
        if (
            not isinstance(ref, dict)
            or not isinstance(ref.get("record_id"), str)
            or not ref["record_id"]
            or type(ref.get("pdf_page")) is not int
            or not 1 <= ref["pdf_page"] <= 48
            or not isinstance(ref.get("section"), str)
            or not ref["section"].strip()
            or not isinstance(ref.get("type"), str) or ref["type"] not in SUPPORTED_TYPES
        ):
            raise ProviderFailure("invalid_evidence_locator")
        reference_kind = kind
        reference_label = label
        if kind == "formula" and ref["type"] in {"table", "figure"}:
            reference_kind = ref["type"]
            reference_label = ref.get("label", "")
            if not isinstance(reference_label, str) or (
                reference_label and not reference_label.startswith(f"{reference_kind.title()} ")
            ):
                raise ProviderFailure("invalid_evidence_label")
        citations.append({
            "section": ref["section"],
            "page": ref["pdf_page"],
            "type": reference_kind,
            "label": reference_label if reference_kind in {"table", "figure"} else "",
        })
    return citations


def _public_sources(records: list[dict]) -> list[dict]:
    sources: list[dict] = []
    seen: set[tuple[str, int, str, str]] = set()
    for record in records:
        for source in _citation_records(record):
            key = (source["section"], source["page"], source["type"], source["label"])
            if key not in seen:
                sources.append(source)
                seen.add(key)
    return sorted(
        sources,
        key=lambda source: (source["page"], source["section"], source["type"], source["label"]),
    )


def _table_contrast(question: str, claims: list[Claim], supplied: dict[str, dict]) -> str:
    """Show the other side of a verified yes/no comparison using actual table cells."""
    if not YES_NO_QUESTION.search(question):
        return ""
    answer = " ".join(claim.text for claim in claims).casefold()
    for claim in claims:
        for citation in claim.evidence:
            record = supplied[citation.evidence_id]
            if record["type"] != "table" or not citation.quote.startswith("|"):
                continue
            table = [line for line in record["content"].splitlines() if line.startswith("|")]
            if not table or citation.quote not in table[2:]:
                continue
            headings, row = ([part.strip() for part in line.strip("|").split("|")]
                             for line in (table[0], citation.quote))
            if len(headings) != len(row) or set(row[1:]) != {"yes", "no"}:
                continue
            columns = list(zip(headings[1:], row[1:], strict=True))
            subjects = [(label, value) for label, value in columns if label and
                        re.search(rf"\b{re.escape(label)}\b", question, flags=re.I)]
            if len(subjects) != 1 or subjects[0][1] != "no":
                continue
            alternatives = [label for label, value in columns if label and value == "yes"]
            unseen = [label for label in alternatives if label.casefold() not in answer]
            if unseen:
                details = f"The same table marks {', '.join(unseen)} as yes for “{row[0]}”."
                for line in table[2:]:
                    benefit = [part.strip() for part in line.strip("|").split("|")]
                    if len(unseen) == 1 and len(benefit) == len(headings) and benefit[0].casefold() == "main benefit":
                        details += f" Its listed main benefit is {benefit[headings.index(unseen[0])]}."
                        break
                return details
    return ""


def _formula_display(formula: dict) -> str:
    """Show the verified formula: its printed textbook form, else its checked expression."""
    printed = formula.get("printed_form")
    if isinstance(printed, str) and printed.strip():
        return printed.strip().rstrip(".")
    expression = formula.get("expression")
    if not isinstance(expression, str) or not expression.strip():
        return ""
    return expression.strip().replace("**", "^").replace(" * ", " × ")


class AnswerService:
    def __init__(
        self,
        retriever: Retriever,
        provider: AnswerProvider | None,
        formulas: FormulaCatalog,
    ):
        self.retriever = retriever
        self.provider = provider
        self.formulas = formulas

    @property
    def provider_configured(self) -> bool:
        return self.provider is not None

    def close(self) -> None:
        close = getattr(self.provider, "close", None)
        if callable(close):
            close()

    def answer(self, question: str) -> dict:
        if self.provider is None:
            raise AnswerServiceUnavailable("Answer-provider credentials are not configured.")
        try:
            result = self.retriever.search(question)
        except (IndexStateError, OSError, ValueError, KeyError, RuntimeError) as error:
            logger.warning("Retrieval is unavailable: %s", type(error).__name__)
            raise AnswerServiceUnavailable("Retrieval is unavailable.") from None

        evidence = result.get("evidence")
        if not isinstance(evidence, list):
            raise AnswerServiceUnavailable("Retrieval returned invalid evidence.")
        supplied = {}
        for record in evidence:
            if (
                not isinstance(record, dict)
                or record.get("parent_id") is not None
                or not isinstance(record.get("id"), str)
                or record["id"] in supplied
            ):
                raise AnswerServiceUnavailable("Retrieval returned invalid canonical evidence.")
            supplied[record["id"]] = record
        if not supplied:
            return {"answer": ABSTENTION, "sources": []}

        # Include only verified companions of a retrieved supplemental method.
        # The server, not the model, decides which extra IDs may be used.
        initial = tuple(supplied.values())
        corpus = getattr(self.retriever, "corpus", None)
        if corpus is not None:
            for record in initial:
                for identifier in COMPANIONS.get(record["id"], ()):
                    if identifier in corpus.chunks:
                        supplied.setdefault(identifier, corpus.chunks[identifier])
            for slug, method in SUPPLEMENTAL.items():
                if any(supports(slug, record) for record in initial):
                    for identifier in method.anchors:
                        record = corpus.chunks[identifier]
                        if supports(slug, record):
                            supplied.setdefault(identifier, record)
        try:
            return self._generate(question, supplied, self.provider)
        except ProviderFailure as error:
            # Only unusable model output is regenerated. Access, rate-limit and
            # timeout failures have already been handled by the provider.
            alternate = getattr(self.provider, "alternate", None)
            retry = alternate() if type(error) is ProviderFailure and callable(alternate) else None
            if retry is None:
                raise
            logger.warning("Regenerating with an alternate model after: %s", error.diagnostic)
            return self._generate(question, supplied, retry)

    def _generate(self, question: str, supplied: dict[str, dict], provider: AnswerProvider) -> dict:
        draft = provider.draft(question, list(supplied.values()))
        if not isinstance(draft, AnswerDraft):
            raise ProviderFailure("invalid_model_response")
        if draft.status == "insufficient_evidence":
            if draft.claims or draft.calculation or draft.calculations:
                raise ProviderFailure("invalid_model_response")
            return {"answer": ABSTENTION, "sources": []}
        if draft.calculation is not None or draft.calculations:
            if draft.status != "answer" or draft.claims or (draft.calculation and draft.calculations):
                raise ProviderFailure("invalid_model_response")
            plans = [draft.calculation] if draft.calculation is not None else draft.calculations
            answers = [self._calculate(question, plan, supplied) for plan in plans]
            distinct = {
                (source["page"], source["section"], source["type"], source["label"]): source
                for result in answers for source in result["sources"]
            }
            return {"answer": "\n\n".join(result["answer"] for result in answers),
                    "sources": [distinct[key] for key in sorted(distinct)]}
        if not draft.claims:
            raise ProviderFailure("invalid_model_response")
        if requires_calculation(question):
            raise ProviderFailure("missing_deterministic_calculation_plan")
        return self._ground_claims(question, draft.claims, supplied, provider)

    def _ground_claims(
        self,
        question: str,
        claims: list[Claim],
        supplied: dict[str, dict],
        provider: AnswerProvider | None = None,
    ) -> dict:
        provider = provider or self.provider
        used_ids: set[str] = set()
        review_claims = []
        for claim in claims:
            quote_ids = set()
            for citation in claim.evidence:
                record = supplied.get(citation.evidence_id)
                if record is None or citation.quote not in record["content"]:
                    raise ProviderFailure("invalid_model_evidence")
                quote_ids.add(citation.evidence_id)
                used_ids.add(citation.evidence_id)
            if not quote_ids:
                raise ProviderFailure("invalid_model_evidence")
            review_claims.append({
                "claim": claim.text,
                "evidence": [
                    {
                        "evidence_id": citation.evidence_id,
                        "quote": citation.quote,
                    }
                    for citation in claim.evidence
                ],
            })

        review_records = [
            self._review_record(supplied[identifier]) for identifier in sorted(used_ids)
        ]
        review = provider.review(question, review_claims, review_records)
        supported = getattr(review, "supported", None)
        if (
            not isinstance(supported, list)
            or len(supported) != len(claims)
            or any(type(value) is not bool for value in supported)
        ):
            raise ProviderFailure("invalid_support_review")
        if not all(supported):
            return {"answer": ABSTENTION, "sources": []}

        used = [supplied[identifier] for identifier in used_ids]
        sources = _public_sources(used)
        if not sources:
            raise ProviderFailure("invalid_evidence_metadata")
        paragraphs = [claim.text for claim in claims]
        if contrast := _table_contrast(question, claims, supplied):
            paragraphs.append(contrast)
        return {
            "answer": "\n\n".join(paragraphs),
            "sources": sources,
        }

    def _calculate(
        self,
        question: str,
        plan: CalculationPlan,
        supplied: dict[str, dict],
    ) -> dict:
        formula_id = f"formula-{plan.formula_id}"
        formula = self.formulas.records.get(formula_id)
        method_evidence = supplied.get(plan.evidence_id)
        if plan.formula_id not in OPERATIONS:
            raise UnsupportedCalculation("The requested textbook calculation is not supported.")
        if formula is None:
            raise ProviderFailure("invalid_calculation_formula")
        if method_evidence is None or not supports(plan.formula_id, method_evidence):
            raise ProviderFailure("invalid_calculation_evidence")
        formula = {**formula, "variables": {
            **formula["variables"], **variable_details(EXTRA_VARIABLES.get(plan.formula_id, {})),
        }}
        # Units are fixed by the verified formula, not negotiated with the model.
        # Still reject any explicit conflicting annotation and check the actual
        # text occurrence of each operand, including the user's written unit.
        units = {name: formula["variables"][name]["unit"] for name in plan.inputs
                 if name in formula["variables"]} | plan.input_units
        method_ids = {plan.evidence_id}
        if plan.formula_id in SUPPLEMENTAL:
            method_ids.update(identifier for identifier, record in supplied.items() if supports(plan.formula_id, record))

        try:
            inputs = validate_inputs(plan.formula_id, plan.inputs)
        except MissingCalculationInputs as missing:
            used_ids = self._validate_input_provenance(
                question, plan.inputs, units, plan.input_provenance, formula, supplied,
            )
            variables = formula["variables"]
            names = [
                f"{name} ({variables[name]['description']}; {variables[name]['unit']})"
                for name in missing.names if name in variables
            ]
            if len(names) != len(missing.names):
                raise ProviderFailure("invalid_calculation_plan") from None
            sources = _public_sources([
                supplied[identifier] for identifier in sorted(used_ids | method_ids)
            ])
            return {
                "answer": f"Please provide the following input(s) to calculate {formula['title']}: "
                + ", ".join(names) + ".",
                "sources": sources,
            }
        except CalculationError as error:
            if str(error) == "That textbook calculation is not available.":
                raise UnsupportedCalculation(str(error)) from None
            raise

        input_values = inputs.model_dump(exclude_unset=True)
        if set(input_values) != set(plan.inputs):
            raise ProviderFailure("invalid_calculation_plan")
        used_ids = self._validate_input_provenance(
            question, input_values, units, plan.input_provenance, formula, supplied,
        )
        used_ids.update(method_ids)

        result = execute(plan.formula_id, inputs)
        rendered_value = number(result.value)
        steps = "\n".join(f"- {step}" for step in result.steps)
        basis = SUPPLEMENTAL.get(plan.formula_id)
        source_note = f"\nTextbook basis: {basis.basis}" if basis else ""
        shown = _formula_display(formula)
        answer = (
            f"Using {formula['title']}:\n"
            + (f"- Formula: {shown}\n" if shown else "")
            + f"{steps}\n\n"
            f"Result: {rendered_value} {formula['output_unit']}.{source_note}"
        )
        sources = _public_sources([supplied[identifier] for identifier in sorted(used_ids)])
        if not sources:
            raise ProviderFailure("invalid_evidence_metadata")
        return {"answer": answer, "sources": sources}

    @staticmethod
    def _validate_input_provenance(
        question: str,
        values: dict,
        units: dict[str, str],
        provenance_by_name: dict[str, list[str]],
        formula: dict,
        supplied: dict[str, dict],
    ) -> set[str]:
        variables = formula["variables"]
        if (
            set(units) != set(values)
            or set(provenance_by_name) != set(values)
            or any(name not in variables for name in values)
            or any(units[name] != variables[name]["unit"] for name in values)
        ):
            raise ProviderFailure("invalid_calculation_units")

        used_ids: set[str] = set()
        seen_units: dict[str, set[str]] = {}
        for name, value in values.items():
            provenance = provenance_by_name[name]
            if not isinstance(provenance, list) or len(provenance) != len(set(provenance)):
                raise ProviderFailure("invalid_calculation_provenance")
            require_user_input = bool(provenance) and not EXAMPLE_REQUEST.search(question)
            if not provenance or require_user_input:
                text = question
            else:
                records = []
                for identifier in provenance:
                    record = supplied.get(identifier)
                    if record is None or record.get("type") == "formula":
                        raise ProviderFailure("invalid_calculation_provenance")
                    records.append(record)
                    used_ids.add(identifier)
                text = "\n".join(record["content"] for record in records)
            observed = verified_units(name, value, variables[name]["unit"], text)
            if not observed:
                if require_user_input:
                    raise ProviderFailure("unrequested_calculation_example_inputs")
                raise ProviderFailure("unverified_calculation_input")
            dimension = variables[name]["unit"]
            if dimension in {"target units", "impurity units"}:
                seen_units.setdefault(dimension, set()).update(observed)
        if any(len(found) > 1 for found in seen_units.values()):
            raise CalculationError("Use consistent units for inputs to the same calculation.")
        return used_ids

    @staticmethod
    def _review_record(record: dict) -> dict:
        _citation_records(record)
        return {
            "evidence_id": record["id"],
            "type": record["type"],
            "section": record["section"],
            "label": record["label"],
            "pdf_page": record["pdf_page"],
            "content": record["content"],
        }


def create_answer_service(settings: Settings) -> AnswerService:
    credential = settings.active_answer_key
    key = credential.get_secret_value().strip() if credential else ""
    pdf_path = PROJECT_ROOT / settings.pdf_path
    processed_dir = PROJECT_ROOT / settings.processed_dir
    extracted_dir = PROJECT_ROOT / settings.extracted_dir
    try:
        corpus = load_corpus(processed_dir, pdf_path)
        formulas = FormulaCatalog.load(extracted_dir, processed_dir)
        formulas = FormulaCatalog({**formulas.records, **supplement_records(corpus.chunks)})
        options = RetrievalOptions(
            semantic_candidates=settings.retrieval_semantic_candidates,
            keyword_candidates=settings.retrieval_keyword_candidates,
            top_k=settings.retrieval_top_k,
            rrf_constant=settings.retrieval_rrf_constant,
        )
        retriever = Retriever.open(
            corpus,
            processed_dir / DEFAULT_INDEX_DIR.name,
            PROJECT_ROOT / DEFAULT_MODEL_DIR,
            options,
        )
    except (OSError, ValueError, KeyError, ImportError, RuntimeError) as error:
        logger.warning("Answer service initialization failed: %s", type(error).__name__)
        raise AnswerServiceUnavailable("Local textbook artifacts are unavailable.") from None
    if not key:
        provider = None
    elif settings.llm_provider == "groq":
        provider = GroqAnswerProvider(key, settings.active_answer_models)
    else:
        provider = GeminiAnswerProvider(key, settings.active_answer_model)
    return AnswerService(retriever, provider, formulas)
