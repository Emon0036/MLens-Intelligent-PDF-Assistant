import pytest
from fastapi.testclient import TestClient

from app.answering.provider import ProviderAuthenticationFailure, ProviderFailure, ProviderRateLimited, ProviderTimeout
from app.answering.service import AnswerServiceUnavailable
from app.config import Settings
from app.main import create_app
from app.calculation.operations import CalculationError
from app.schemas import AskRequest

FRONTEND_ORIGIN = "http://127.0.0.1:5173"
EXPECTED_ANSWER = {
    "answer": "A decision tree makes predictions by following decisions from a root to a leaf.",
    "sources": [
        {
            "section": "7.1 Decision Trees",
            "page": 33,
            "type": "figure",
            "label": "Figure 7.1.1",
        },
    ],
}


class FixedAnswerService:
    def answer(self, question: str) -> dict:
        assert isinstance(question, str)
        return EXPECTED_ANSWER

    def close(self):
        pass


class FailingAnswerService:
    def __init__(self, error):
        self.error = error

    def answer(self, question: str) -> dict:
        assert isinstance(question, str)
        raise self.error

    def close(self):
        pass


@pytest.fixture
def client():
    settings = Settings(_env_file=None, cors_origins=[FRONTEND_ORIGIN])
    with TestClient(create_app(settings, answer_service=FixedAnswerService())) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["retrieval_ready"] is True


@pytest.mark.parametrize("question", ["What is a decision tree?", "Read me.  "])
def test_valid_question_returns_public_success_contract(client, question):
    response = client.post("/ask", json={"question": question})
    assert response.status_code == 200
    assert response.json() == EXPECTED_ANSWER


@pytest.mark.parametrize(
    ("error", "status_code"),
    [
        (AnswerServiceUnavailable("test"), 503),
        (ProviderFailure("test"), 502),
        (ProviderAuthenticationFailure("private-auth-details"), 503),
        (ProviderRateLimited("private-quota-details"), 429),
        (ProviderTimeout("test"), 504),
        (CalculationError("test"), 422),
        (RuntimeError("private-internal-details"), 500),
    ],
)
def test_operational_and_calculation_errors_are_distinct(error, status_code):
    settings = Settings(_env_file=None, cors_origins=[FRONTEND_ORIGIN])
    service = FailingAnswerService(error)
    with TestClient(create_app(settings, answer_service=service)) as test_client:
        response = test_client.post("/ask", json={"question": "Calculate this."})
        if isinstance(error, ProviderAuthenticationFailure):
            health = test_client.get("/health").json()
            assert health["provider"] == "authentication_failed"
            assert not health["ready"] and health["retrieval_ready"]
    assert response.status_code == status_code
    assert str(error) not in response.json()["detail"]


def test_missing_provider_configuration_is_not_an_out_of_book_answer():
    settings = Settings(_env_file=None, GEMINI_API_KEY=None)
    with TestClient(create_app(settings)) as test_client:
        response = test_client.post("/ask", json={"question": "What is a decision tree?"})
        health = test_client.get("/health").json()

    assert response.status_code == 503
    assert "sources" not in response.json()
    assert health["provider"] == "not_configured" and not health["ready"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": " \t\n\u00a0 "},
        {"question": None},
        {"question": 123},
        {"question": True},
        {"question": []},
        {"question": {}},
        {"question": "x" * 4_001},
    ],
)
def test_invalid_questions_are_rejected(client, body):
    response = client.post("/ask", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "question"]


def test_missing_body_is_rejected(client):
    assert client.post("/ask").status_code == 422


def test_question_schema_trims_whitespace():
    assert AskRequest(question="  Ask about the textbook.\n").question == (
        "Ask about the textbook."
    )


def test_allowed_frontend_origin(client):
    response = client.get("/health", headers={"Origin": FRONTEND_ORIGIN})
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


def test_json_post_preflight(client):
    response = client.options(
        "/ask",
        headers={
            "Origin": FRONTEND_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN


def test_unlisted_origin_has_no_access_control_header(client):
    response = client.get("/health", headers={"Origin": "https://example.com"})
    assert "access-control-allow-origin" not in response.headers


def test_openapi_describes_future_success_and_current_unavailability(client):
    responses = client.get("/openapi.json").json()["paths"]["/ask"]["post"]["responses"]
    assert responses["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/AskResponse",
    }
    assert {"422", "502", "503", "504"} <= set(responses)
