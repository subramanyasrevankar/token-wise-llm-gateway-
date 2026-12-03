"""Regression tests ensuring existing routes continue to function."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_analytics_and_history_empty_db(client: TestClient) -> None:
    analytics = client.get("/analytics")
    assert analytics.status_code == 200
    assert analytics.json()["total_requests"] == 0

    history = client.get("/history")
    assert history.status_code == 200
    assert history.json()["items"] == []
    assert history.json()["total_items"] == 0


def test_ask_endpoint_preserved(client: TestClient, monkeypatch) -> None:
    from app.services import ask_service

    class StubGeminiService:
        def __init__(self, settings) -> None:
            pass

        def count_tokens(self, text: str) -> int:
            return len(text.split())

        def generate_response(self, prompt: str) -> str:
            return "Stubbed Gemini answer."

    monkeypatch.setattr(ask_service, "GeminiService", StubGeminiService)

    res = client.post("/ask", json={"prompt": "Could you please explain Redis?"})
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["response"] == "Stubbed Gemini answer."
    assert data["tokens_saved"] >= 1
