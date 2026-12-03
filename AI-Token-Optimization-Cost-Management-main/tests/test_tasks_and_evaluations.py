"""Unit and integration tests for Phase 8 (Async Tasks) and Phase 9 (Evaluations)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.evaluation.scorer import score_deterministic
from app.main import app as fastapi_app
from app.providers.registry import ProviderRegistry
from app.providers.types import LLMRequest, LLMResponse, TokenUsage
from app.routes.tasks import get_task_dispatcher
from app.tasks.worker import execute_async_gateway_task
from tests.conftest import FakeProvider


def test_async_task_lifecycle_submit_execute_result_cancel_and_retry(
    client: TestClient,
    db_session: Session,
    fake_provider: FakeProvider,
) -> None:
    # Override dispatcher to be a no-op so we can inspect queued -> running -> completed deterministically
    fastapi_app.dependency_overrides[get_task_dispatcher] = lambda: (lambda **kwargs: None)

    submit = client.post(
        "/api/v1/gateway/tasks",
        json={
            "request": {"prompt": "Explain Celery queues", "tenant_id": "task-t1"},
            "priority": 9,
            "max_retries": 1,
        },
    )
    assert submit.status_code == 202
    task_id = submit.json()["task_id"]
    assert submit.json()["status"] == "queued"

    # Result before completion returns 409
    pending_res = client.get(f"/api/v1/gateway/tasks/{task_id}/result")
    assert pending_res.status_code == 409

    # Execute worker synchronously against test DB + fake registry
    registry = ProviderRegistry(default_provider="gemini", default_model="gemini-flash-lite-latest")
    registry.register(fake_provider)
    executed = execute_async_gateway_task(db_session, task_id=task_id, registry=registry)
    assert executed is not None
    assert executed.status == "completed"

    status_res = client.get(f"/api/v1/gateway/tasks/{task_id}")
    assert status_res.status_code == 200
    assert status_res.json()["status"] == "completed"

    result_res = client.get(f"/api/v1/gateway/tasks/{task_id}/result")
    assert result_res.status_code == 200
    assert result_res.json()["result"]["response"] == "Mocked LLM response"

    # Submit a second task and cancel it while queued
    submit2 = client.post(
        "/api/v1/gateway/tasks",
        json={"request": {"prompt": "Cancel me"}},
    )
    task2_id = submit2.json()["task_id"]
    cancel_res = client.post(f"/api/v1/gateway/tasks/{task2_id}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Failed task retry flow
    submit3 = client.post(
        "/api/v1/gateway/tasks",
        json={"request": {"prompt": "Fail once"}, "max_retries": 1},
    )
    task3_id = submit3.json()["task_id"]
    failing_reg = ProviderRegistry(default_provider="gemini", default_model="gemini-flash-lite-latest")
    failing_reg.register(FakeProvider(error_to_raise=RuntimeError("boom")))
    failed = execute_async_gateway_task(db_session, task_id=task3_id, registry=failing_reg)
    assert failed is not None and failed.status == "failed"

    retry_res = client.post(f"/api/v1/gateway/tasks/{task3_id}/retry")
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"
    assert retry_res.json()["retry_count"] == 1

    fastapi_app.dependency_overrides.pop(get_task_dispatcher, None)


def test_deterministic_scorer_variants() -> None:
    assert score_deterministic(actual_output='{"ok": true}', require_json=True).passed is True
    assert score_deterministic(actual_output="not json", require_json=True).passed is False
    kw_res = score_deterministic(
        actual_output="Redis uses in-memory storage.",
        expected_keywords=["redis", "in-memory"],
    )
    assert kw_res.quality_score == 1.0
    assert kw_res.passed is True


def test_evaluation_benchmark_compares_models_and_recommends_cheapest_passing(
    client: TestClient,
    fake_provider: FakeProvider,
) -> None:
    # Make fake_provider return model-specific quality so flagship passes and economy fails
    def custom_generate(request: LLMRequest) -> LLMResponse:
        text = "Paris is the capital of France." if request.model == "gemini-2.5-pro" else "Unknown."
        return LLMResponse(
            text=text,
            provider="gemini",
            model=request.model,
            usage=TokenUsage(input_tokens=10, output_tokens=10, total_tokens=20),
            latency_ms=15.0,
        )

    fake_provider.generate = custom_generate  # type: ignore[method-assign]

    eval_res = client.post(
        "/api/v1/evaluations",
        json={
            "name": "geography-qa-bench",
            "task_category": "simple_qa",
            "candidate_models": ["gemini-flash-lite-latest", "gemini-2.5-pro"],
            "quality_threshold": 0.7,
            "cases": [
                {
                    "prompt": "What is the capital of France?",
                    "expected_keywords": ["paris", "france"],
                }
            ],
        },
    )
    assert eval_res.status_code == 201
    body = eval_res.json()
    assert body["run"]["recommended_model"] == "gemini-2.5-pro"
    assert len(body["comparisons"]) == 2
    by_model = {c["model"]: c for c in body["comparisons"]}
    assert by_model["gemini-2.5-pro"]["meets_threshold"] is True
    assert by_model["gemini-flash-lite-latest"]["meets_threshold"] is False

    run_id = body["run"]["run_id"]
    list_res = client.get("/api/v1/evaluations")
    assert list_res.status_code == 200
    assert len(list_res.json()["runs"]) == 1

    detail_res = client.get(f"/api/v1/evaluations/{run_id}")
    assert detail_res.status_code == 200
    assert len(detail_res.json()["results"]) == 2
