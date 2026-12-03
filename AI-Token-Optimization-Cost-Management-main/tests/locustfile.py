"""Locust load test suite for AI FinOps & LLM Gateway throughput and caching."""

from locust import HttpUser, between, task


class GatewayUser(HttpUser):
    """Simulates concurrent client traffic across cache hits, misses, and analytics."""

    wait_time = between(0.2, 1.0)

    @task(5)
    def gateway_cache_hit(self) -> None:
        self.client.post(
            "/api/v1/gateway/chat",
            json={
                "prompt": "What is the capital of France?",
                "tenant_id": "load-test",
                "use_cache": True,
            },
        )

    @task(2)
    def gateway_cache_miss(self) -> None:
        self.client.post(
            "/api/v1/gateway/chat",
            json={
                "prompt": "Explain Kubernetes pod scheduling.",
                "tenant_id": "load-test",
                "use_cache": False,
            },
        )

    @task(2)
    def analytics_overview(self) -> None:
        self.client.get("/api/v1/analytics/overview")
