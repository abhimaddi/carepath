import json
import httpx
import pytest
from app.advocate import answer_question
from app.advocate_provider import Review
from app.config import settings
from test_generative_advocate import start, output


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(settings(), "advocate_provider", "gemini")
    monkeypatch.setattr(settings(), "advocate_model", "gemini-3.8-flash")
    monkeypatch.setattr(settings(), "gemini_api_key", "test-only-gemini-key")


def install_transport(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        "app.advocate_provider.httpx.AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs),
    )


def response(data, finish="STOP"):
    return {
        "candidates": [
            {
                "finishReason": finish,
                "content": {
                    "parts": [
                        {"thought": True, "text": "PRIVATE_THOUGHT"},
                        {"text": json.dumps(data)},
                    ]
                },
            }
        ]
    }


@pytest.mark.asyncio
async def test_gemini_generation_review_and_selection(gemini, monkeypatch):
    requests = []

    def handler(r):
        data = json.loads(r.content)
        requests.append(data)
        assert r.headers["x-goog-api-key"] == "test-only-gemini-key"
        assert "key" not in r.url.query.decode()
        assert r.url.path.endswith("/gemini-3.8-flash:generateContent")
        schema = data["generationConfig"]["responseFormat"]["text"]["schema"]
        value = (
            output(
                "Triage is expected after check-in, but no order is recorded.",
                ["triage"],
            )
            if schema["title"] == "GeneratedExplanation"
            else {k: True for k in Review.model_fields}
        )
        return httpx.Response(200, json=response(value))

    install_transport(monkeypatch, handler)
    result = await answer_question(start(), "What follows check-in?")
    assert result["mode"] == "provider" and not result["fallback"]
    assert "PRIVATE_THOUGHT" not in json.dumps(result)
    assert len(requests) == 2
    for r in requests:
        assert "tools" not in r and r["generationConfig"]["thinkingConfig"] == {
            "thinkingLevel": "low"
        }
        assert (
            r["generationConfig"]["responseFormat"]["text"]["mimeType"]
            == "APPLICATION_JSON"
        )
        assert "test-only-gemini-key" not in json.dumps(r)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"promptFeedback": {"blockReason": "SAFETY"}},
        response({}, "MAX_TOKENS"),
        response({}, "SAFETY"),
        {"candidates": []},
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"functionCall": {}}]}}
            ]
        },
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": "not json"}]}}
            ]
        },
    ],
)
async def test_gemini_invalid_or_blocked_response_falls_back(gemini, monkeypatch, body):
    install_transport(monkeypatch, lambda r: httpx.Response(200, json=body))
    result = await answer_question(start(), "What happens next?")
    assert result["fallback"] and result["mode"] == "deterministic"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 429, 503])
async def test_gemini_http_errors_fall_back(gemini, monkeypatch, status):
    install_transport(
        monkeypatch,
        lambda r: httpx.Response(status, json={"error": {"message": "PRIVATE_ERROR"}}),
    )
    result = await answer_question(start(), "What happens next?")
    assert result["fallback"] and "PRIVATE_ERROR" not in json.dumps(result)


@pytest.mark.asyncio
async def test_missing_gemini_key_never_calls_provider(gemini, monkeypatch):
    monkeypatch.setattr(settings(), "gemini_api_key", "")

    def forbidden(r):
        raise AssertionError("Must not send request")

    install_transport(monkeypatch, forbidden)
    assert (await answer_question(start(), "What happens next?"))["fallback"]
