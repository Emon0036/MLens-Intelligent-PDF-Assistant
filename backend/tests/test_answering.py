import pytest

from app.answering.models import AnswerDraft, ClaimReview
from app.answering.provider import GeminiAnswerProvider, ProviderFailure
from app.answering.service import ABSTENTION, AnswerService, FormulaCatalog


def source_ref(page=33, section="7.1 Decision Trees", kind="text", label=""):
    return {
        "record_id": f"content-p{page:02d}-b001-l01",
        "type": kind,
        "pdf_page": page,
        "section": section,
        "label": label,
    }


def prose_record():
    return {
        "id": "chunk-text-001",
        "parent_id": None,
        "type": "text",
        "content": "A decision tree follows decisions from a root to a leaf.",
        "section": "7.1 Decision Trees",
        "label": "",
        "pdf_page": 33,
        "source_refs": [source_ref()],
    }


class FakeRetriever:
    def __init__(self, evidence):
        self.evidence = evidence

    def search(self, _question):
        return {"evidence": self.evidence}


class FakeProvider:
    def __init__(self, draft, supported=None):
        self.answer_draft = draft
        self.supported = supported
        self.review_calls = 0

    def draft(self, _question, _evidence):
        return self.answer_draft

    def review(self, _question, _claims, _evidence):
        self.review_calls += 1
        return ClaimReview(supported=self.supported or [True] * len(_claims))


def test_supported_claim_returns_only_server_resolved_citation():
    evidence = prose_record()
    claim = {
        "text": "A decision tree follows decisions from a root to a leaf.",
        "evidence": [{
            "evidence_id": evidence["id"],
            "quote": "A decision tree follows decisions from a root to a leaf.",
        }],
    }
    service = AnswerService(
        FakeRetriever([evidence]),
        FakeProvider(AnswerDraft(status="answer", claims=[claim])),
        FormulaCatalog({}),
    )

    assert service.answer("What is a decision tree?") == {
        "answer": claim["text"],
        "sources": [{
            "section": "7.1 Decision Trees",
            "page": 33,
            "type": "text",
            "label": "",
        }],
    }


def test_model_quote_must_be_an_exact_substring_of_current_evidence():
    evidence = prose_record()
    claim = {
        "text": "Trees use neural networks.",
        "evidence": [{
            "evidence_id": evidence["id"],
            "quote": "Trees use neural networks.",
        }],
    }
    service = AnswerService(
        FakeRetriever([evidence]),
        FakeProvider(AnswerDraft(status="answer", claims=[claim])),
        FormulaCatalog({}),
    )

    with pytest.raises(ProviderFailure, match="invalid_model_evidence"):
        service.answer("What is a decision tree?")


def test_unusable_draft_is_regenerated_once_by_alternate_model_with_same_checks():
    from app.answering.provider import ProviderRateLimited

    evidence = prose_record()
    text = "A decision tree follows decisions from a root to a leaf."
    good = {"text": text, "evidence": [{"evidence_id": evidence["id"], "quote": text}]}
    bad = {"text": "Trees use neural networks.",
           "evidence": [{"evidence_id": evidence["id"], "quote": "Trees use neural networks."}]}

    class AlternatingProvider(FakeProvider):
        def __init__(self, draft, alternate_provider=None):
            super().__init__(draft)
            self.alternate_provider = alternate_provider

        def alternate(self):
            return self.alternate_provider

    second = AlternatingProvider(AnswerDraft(status="answer", claims=[good]))
    first = AlternatingProvider(AnswerDraft(status="answer", claims=[bad]), second)
    service = AnswerService(FakeRetriever([evidence]), first, FormulaCatalog({}))
    assert service.answer("What is a decision tree?")["answer"] == text
    assert first.review_calls == 0 and second.review_calls == 1

    # The alternate's output is validated too; a second failure is not retried again.
    third = AlternatingProvider(AnswerDraft(status="answer", claims=[bad]))
    service = AnswerService(FakeRetriever([evidence]),
                            AlternatingProvider(AnswerDraft(status="answer", claims=[bad]), third),
                            FormulaCatalog({}))
    with pytest.raises(ProviderFailure, match="invalid_model_evidence"):
        service.answer("What is a decision tree?")

    class Limited(AlternatingProvider):
        def draft(self, _question, _evidence):
            raise ProviderRateLimited("provider_rate_or_quota_limit")

    limited = Limited(None, second)
    with pytest.raises(ProviderRateLimited):
        AnswerService(FakeRetriever([evidence]), limited, FormulaCatalog({})).answer("What is a decision tree?")


def test_semantically_unsupported_claim_abstains_without_sources():
    evidence = prose_record()
    claim = {
        "text": "A decision tree always outperforms other models.",
        "evidence": [{
            "evidence_id": evidence["id"],
            "quote": "A decision tree follows decisions from a root to a leaf.",
        }],
    }
    provider = FakeProvider(
        AnswerDraft(status="answer", claims=[claim]),
        supported=[False],
    )
    service = AnswerService(FakeRetriever([evidence]), provider, FormulaCatalog({}))

    assert service.answer("Do decision trees always win?") == {
        "answer": ABSTENTION,
        "sources": [],
    }
    assert provider.review_calls == 1


def test_insufficient_evidence_is_a_successful_abstention():
    provider = FakeProvider(AnswerDraft(status="insufficient_evidence"))
    service = AnswerService(FakeRetriever([prose_record()]), provider, FormulaCatalog({}))

    assert service.answer("What is the textbook's publication history?") == {
        "answer": ABSTENTION,
        "sources": [],
    }
    assert provider.review_calls == 0


def test_false_premise_correction_is_returned_only_with_verified_evidence():
    evidence = prose_record()
    claim = {
        "text": "The textbook describes the path from a root to a leaf, not a guarantee of accuracy.",
        "evidence": [{
            "evidence_id": evidence["id"],
            "quote": "A decision tree follows decisions from a root to a leaf.",
        }],
    }
    service = AnswerService(
        FakeRetriever([evidence]),
        FakeProvider(AnswerDraft(status="correction", claims=[claim])),
        FormulaCatalog({}),
    )

    result = service.answer("A decision tree always guarantees accuracy, right?")

    assert result["answer"] == claim["text"]
    assert result["sources"][0]["page"] == 33


def test_empty_retrieval_abstains_without_calling_the_provider():
    provider = FakeProvider(AnswerDraft(status="answer"))
    service = AnswerService(FakeRetriever([]), provider, FormulaCatalog({}))

    assert service.answer("Question absent from the local corpus.") == {
        "answer": ABSTENTION,
        "sources": [],
    }
    assert provider.review_calls == 0


def test_claim_cannot_cite_an_id_not_supplied_for_this_request():
    claim = {
        "text": "A decision tree follows decisions from a root to a leaf.",
        "evidence": [{
            "evidence_id": "chunk-from-another-request",
            "quote": "A decision tree follows decisions from a root to a leaf.",
        }],
    }
    service = AnswerService(
        FakeRetriever([prose_record()]),
        FakeProvider(AnswerDraft(status="answer", claims=[claim])),
        FormulaCatalog({}),
    )

    with pytest.raises(ProviderFailure, match="invalid_model_evidence"):
        service.answer("What is a decision tree?")


def test_comparative_no_answer_can_show_the_other_verified_table_column():
    row = "| Keeps selected items | no | yes |"
    table = {
        **prose_record(), "type": "table", "label": "Table 1.1.1",
        "content": f"| | Alpha | Beta |\n| --- | --- | --- |\n{row}",
        "source_refs": [source_ref(kind="table", label="Table 1.1.1")],
    }
    claim = {"text": "No, Alpha does not keep them.", "evidence": [{"evidence_id": table["id"], "quote": row}]}
    service = AnswerService(FakeRetriever([table]), FakeProvider(AnswerDraft(status="answer", claims=[claim])), FormulaCatalog({}))

    answer = service.answer("Does Alpha keep selected items?")
    assert "marks Beta as yes" in answer["answer"]
    assert [source["label"] for source in answer["sources"]] == ["Table 1.1.1"]


def test_gemini_request_is_typed_and_contains_only_current_evidence():
    import json
    from types import SimpleNamespace

    class Interactions:
        def create(self, **_kwargs):
            self.arguments = _kwargs
            return SimpleNamespace(
                output_text='{"status":"insufficient_evidence","calculation":null}'
            )

    provider = GeminiAnswerProvider.__new__(GeminiAnswerProvider)
    provider.model = "test-model"
    provider.client = SimpleNamespace(interactions=Interactions())
    evidence = prose_record()

    result = provider.draft("What is a decision tree?", [evidence])

    assert result.status == "insufficient_evidence"
    request = provider.client.interactions.arguments
    assert request["store"] is False
    payload = json.loads(request["input"][0]["text"])
    assert payload["question"] == "What is a decision tree?"
    assert [item["evidence_id"] for item in payload["evidence"]] == [evidence["id"]]
    assert "Machine_Learning_Essentials.pdf" not in payload

    formula = {
        **evidence,
        "id": "chunk-formula-house-price-model",
        "type": "formula",
    }
    provider.draft("Calculate the price.", [formula])
    formula_payload = json.loads(provider.client.interactions.arguments["input"][0]["text"])
    assert formula_payload["supported_calculation_formula_ids"] == ["house-price-model"]


def test_malformed_provider_json_becomes_a_provider_failure():
    from types import SimpleNamespace

    class Interactions:
        def create(self, **_kwargs):
            return SimpleNamespace(output_text="not JSON")

    provider = GeminiAnswerProvider.__new__(GeminiAnswerProvider)
    provider.model = "test-model"
    provider.client = SimpleNamespace(interactions=Interactions())

    with pytest.raises(ProviderFailure, match="invalid_model_response"):
        provider.draft("Question", [])


@pytest.mark.parametrize(("code", "error_name"), [
    (401, "ProviderAuthenticationFailure"),
    (403, "ProviderAuthenticationFailure"),
    (429, "ProviderRateLimited"),
    (500, "ProviderFailure"),
])
def test_gemini_http_errors_are_classified_without_forwarding_payloads(code, error_name):
    from types import SimpleNamespace

    from google.genai import errors

    class Interactions:
        def create(self, **_kwargs):
            raise errors.APIError(code, {"error": {"message": "private upstream payload"}})

    provider = GeminiAnswerProvider.__new__(GeminiAnswerProvider)
    provider.model = "test-model"
    provider.client = SimpleNamespace(interactions=Interactions())
    with pytest.raises(ProviderFailure) as error:
        provider.draft("Question", [])
    assert type(error.value).__name__ == error_name
    assert "private upstream payload" not in str(error.value)


def test_formula_line_shows_only_verified_formula_text():
    from app.answering.service import _formula_display

    assert _formula_display({"printed_form": "TP / (TP + FP)", "expression": "tp / (tp + fp)"}) == "TP / (TP + FP)"
    assert _formula_display({"printed_form": "sigmoid(z) = 1 / (1 + e^(−z)).", "expression": "x"}) == \
        "sigmoid(z) = 1 / (1 + e^(−z))"
    assert _formula_display({"printed_form": None, "expression": "mean(residuals ** 2)"}) == "mean(residuals ^ 2)"
    assert _formula_display({"printed_form": None, "expression": None}) == ""


def test_prose_instructions_put_the_direct_answer_first_and_forbid_invention():
    from app.answering.provider import ANSWER_STYLE, PROSE_INSTRUCTIONS

    assert ANSWER_STYLE in PROSE_INSTRUCTIONS
    for rule in ("first claim must answer the question directly", "Decision tree", "Graph or plot", "Table:",
                 "False premise", "Simple definition", "Never add steps, numbers, reasons, or citations"):
        assert rule in ANSWER_STYLE
