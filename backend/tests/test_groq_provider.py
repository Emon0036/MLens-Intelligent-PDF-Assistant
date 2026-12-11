import json

import httpx
import pytest
from groq import Groq

from app.answering.groq_provider import GROQ_BASE_URL, GroqAnswerProvider
from app.answering.provider import ProviderAuthenticationFailure, ProviderFailure, ProviderRateLimited
from app.config import Settings


def adapter_with(handler, models="openai/gpt-oss-120b"):
    provider = GroqAnswerProvider("test-only-placeholder", models)
    provider.close()
    provider.client = Groq(
        api_key="test-only-placeholder", base_url=GROQ_BASE_URL.removesuffix("/openai/v1"),
        max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return provider


def completion(content, *, finish="stop"):
    return httpx.Response(200, json={
        "id": "test", "created": 1, "model": "openai/gpt-oss-120b", "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": finish, "message": {
            "role": "assistant", "content": content, "reasoning": "must not be parsed",
        }}],
    })


def test_groq_structured_transport_uses_correct_path_and_only_final_json():
    def handler(request):
        assert str(request.url) == f"{GROQ_BASE_URL}/chat/completions"
        payload = json.loads(request.content)
        assert payload["model"] == "openai/gpt-oss-120b"
        assert payload["include_reasoning"] is False and payload["reasoning_effort"] == "low"
        assert payload["response_format"]["type"] == "json_schema"
        assert not {"tools", "tool_choice", "web_search_options"}.intersection(payload)
        data = json.loads(payload["messages"][1]["content"])
        assert data["question"] == "A question" and data["evidence"] == []
        return completion('{"status":"insufficient_evidence"}')

    provider = adapter_with(handler)
    try:
        assert provider.draft("A question", []).status == "insufficient_evidence"
    finally:
        provider.close()


@pytest.mark.parametrize(("code", "expected"), [(401, ProviderAuthenticationFailure), (429, ProviderRateLimited)])
def test_authentication_and_long_rate_limits_are_not_retried_or_leaked(code, expected, monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(code, headers={"Retry-After": "40.4"}, json={"error": "private error body"})

    monkeypatch.setattr("app.answering.groq_provider.sleep", lambda _: pytest.fail("must not wait"))
    provider = adapter_with(handler)
    try:
        with pytest.raises(expected) as error:
            provider.draft("A question", [])
        assert "private error body" not in str(error.value)
        assert len(requests) == 1
        if code == 429:
            assert error.value.retry_after == 41
    finally:
        provider.close()


MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")


def test_rate_limited_model_falls_back_to_next_model_without_waiting(monkeypatch):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "20"})
        return completion('{"status":"insufficient_evidence"}')

    monkeypatch.setattr("app.answering.groq_provider.sleep", lambda _: pytest.fail("must not wait"))
    provider = adapter_with(handler, MODELS)
    try:
        assert provider.draft("A question", []).status == "insufficient_evidence"
        assert seen == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    finally:
        provider.close()


def test_all_models_rate_limited_waits_for_shortest_reset_then_retries(monkeypatch):
    seen, waits = [], []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        if len(seen) <= 3:
            return httpx.Response(429, headers={"Retry-After": str(len(seen) * 4)})
        return completion('{"status":"insufficient_evidence"}')

    monkeypatch.setattr("app.answering.groq_provider.sleep", waits.append)
    provider = adapter_with(handler, MODELS)
    try:
        assert provider.draft("A question", []).status == "insufficient_evidence"
        assert seen == [*MODELS, "openai/gpt-oss-120b"] and waits == [4]
    finally:
        provider.close()


def test_rate_limit_wait_is_bounded_in_total(monkeypatch):
    waits = []
    monkeypatch.setattr("app.answering.groq_provider.sleep", waits.append)
    provider = adapter_with(lambda _: httpx.Response(429, headers={"Retry-After": "12"}), MODELS)
    try:
        with pytest.raises(ProviderRateLimited) as error:
            provider.draft("A question", [])
        assert waits == [12, 12] and error.value.retry_after == 12
    finally:
        provider.close()


def test_invalid_output_falls_back_and_authentication_does_not(monkeypatch):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        if seen[-1] == "openai/gpt-oss-120b":
            return completion('{"status":"not_supported"}')
        return completion('{"status":"insufficient_evidence"}')

    monkeypatch.setattr("app.answering.groq_provider.sleep", lambda _: None)
    provider = adapter_with(handler, MODELS)
    try:
        assert provider.draft("A question", []).status == "insufficient_evidence"
        assert seen == ["openai/gpt-oss-120b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    finally:
        provider.close()

    denied = []
    provider = adapter_with(lambda request: denied.append(request) or httpx.Response(401), MODELS)
    try:
        with pytest.raises(ProviderAuthenticationFailure):
            provider.draft("A question", [])
        assert len(denied) == 1
    finally:
        provider.close()


def test_alternate_view_starts_from_next_model_and_shares_client():
    provider = GroqAnswerProvider("test-only-placeholder", MODELS)
    try:
        view = provider.alternate()
        assert view.models == (MODELS[1], MODELS[2], MODELS[0]) and view.client is provider.client
        assert provider.models == MODELS
        assert GroqAnswerProvider("test-only-placeholder", MODELS[0]).alternate() is None
    finally:
        provider.close()


def test_fallback_models_are_allowlisted_deduplicated_and_can_be_disabled():
    default = Settings(_env_file=None, GROQ_API_KEY="test-groq")
    assert default.active_answer_models == MODELS[:2]
    opted_in = Settings(_env_file=None, GROQ_FALLBACK_MODELS=list(MODELS[1:]))
    assert opted_in.active_answer_models == MODELS
    single = Settings(_env_file=None, GROQ_API_KEY="test-groq", GROQ_FALLBACK_MODELS=[])
    assert single.active_answer_models == ("openai/gpt-oss-120b",)
    repeated = Settings(_env_file=None, GROQ_MODEL="openai/gpt-oss-20b",
                        GROQ_FALLBACK_MODELS=["openai/gpt-oss-20b", "openai/gpt-oss-120b"])
    assert repeated.active_answer_models == ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
    with pytest.raises(ValueError):
        Settings(_env_file=None, GROQ_FALLBACK_MODELS=["unlisted/model"])


def test_transient_failure_retried_once_then_invalid_final_rejected(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503) if len(calls) == 1 else completion('{"status":"not_supported"}')

    monkeypatch.setattr("app.answering.groq_provider.sleep", lambda _: None)
    provider = adapter_with(handler)
    try:
        with pytest.raises(ProviderFailure, match="invalid_model_response"):
            provider.draft("A question", [])
        assert len(calls) == 2
    finally:
        provider.close()


def test_selected_provider_reads_only_its_own_credential():
    values = {"GROQ_API_KEY": "test-groq", "GEMINI_API_KEY": "test-gemini"}
    primary = Settings(_env_file=None, **values)
    optional = Settings(_env_file=None, LLM_PROVIDER="gemini", **values)
    assert primary.llm_provider == "groq" and primary.active_answer_model == "openai/gpt-oss-120b"
    assert primary.active_answer_key.get_secret_value() == "test-groq"
    assert optional.active_answer_key.get_secret_value() == "test-gemini"


def test_record_local_passage_id_resolves_to_literal_evidence():
    record = {"id": "text-a", "content": "First line.\n\nExact second line.", "type": "text",
              "section": "1.1 Introduction", "label": "", "pdf_page": 5}

    def handler(request):
        data = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert data["evidence"][0]["content"]["q3"] == "Exact second line."
        return completion('{"status":"answer","claims":[{"text":"Exact second line.",'
                          '"evidence":[{"evidence_id":"text-a","quote":"q3"}]}]}')

    provider = adapter_with(handler)
    try:
        assert provider.draft("A question", [record]).claims[0].evidence[0].quote == "Exact second line."
    finally:
        provider.close()


def test_square_metres_prediction_uses_a_plan_only_response():
    def handler(request):
        schema = json.loads(request.content)["response_format"]["json_schema"]
        assert schema["name"] == "CalculationDraft" and "claims" not in schema["schema"]["properties"]
        return completion('{"status":"insufficient_evidence"}')

    provider = adapter_with(handler)
    try:
        assert provider.draft("What is the predicted price for 82 square metres?", []).claims == []
    finally:
        provider.close()


def test_best_effort_schema_rejection_falls_back_once_to_validated_json():
    modes = []

    def handler(request):
        modes.append(json.loads(request.content)["response_format"]["type"])
        if len(modes) == 1:
            return httpx.Response(400, json={"error": {"code": "json_validate_failed"}})
        return completion('{"status":"insufficient_evidence"}')

    provider = adapter_with(handler)
    try:
        assert provider.draft("A question", []).status == "insufficient_evidence"
        assert modes == ["json_schema", "json_object"]
    finally:
        provider.close()


def test_null_optional_lists_are_accepted_as_empty_but_required_lists_stay_strict():
    # Exact shape returned live by openai/gpt-oss-120b on 2026-12-11; the draft
    # instructions permit null for unused fields.
    from app.answering.models import AnswerDraft, CalculationDraft, ProseDraft

    plan = CalculationDraft.model_validate_json(
        '{"status":"answer","calculation":{"formula_id":"house-price-model",'
        '"evidence_id":"chunk-formula-house-price-model","inputs":{"area":70,"age":5},'
        '"input_units":{},"input_provenance":{"area":[],"age":[]}},"calculations":null}')
    assert plan.calculations == [] and plan.calculation.inputs == {"area": 70, "age": 5}
    assert ProseDraft.model_validate_json('{"status":"insufficient_evidence","claims":null}').claims == []
    assert AnswerDraft.model_validate_json('{"status":"answer","claims":null,"calculations":null}').claims == []
    with pytest.raises(ValueError):
        ProseDraft.model_validate_json('{"status":"answer","claims":[{"text":"x","evidence":null}]}')
    assert CalculationDraft.model_json_schema()["properties"]["calculations"]["type"] == "array"
