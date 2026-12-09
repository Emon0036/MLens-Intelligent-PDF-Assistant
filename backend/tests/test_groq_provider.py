import json

import httpx
import pytest
from groq import Groq

from app.answering.groq_provider import GROQ_BASE_URL, GroqAnswerProvider
from app.answering.provider import ProviderAuthenticationFailure, ProviderFailure, ProviderRateLimited
from app.config import Settings


def adapter_with(handler):
    provider = GroqAnswerProvider("test-only-placeholder", "openai/gpt-oss-120b")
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
def test_authentication_and_rate_limits_are_not_retried_or_leaked(code, expected):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(code, headers={"Retry-After": "20.4"}, json={"error": "private error body"})

    provider = adapter_with(handler)
    try:
        with pytest.raises(expected) as error:
            provider.draft("A question", [])
        assert "private error body" not in str(error.value)
        assert len(requests) == 1
        if code == 429:
            assert error.value.retry_after == 21
    finally:
        provider.close()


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
