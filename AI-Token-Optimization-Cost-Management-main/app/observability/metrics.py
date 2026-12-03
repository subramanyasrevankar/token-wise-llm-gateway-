"""Lightweight Prometheus-compatible metrics registry for the LLM Gateway."""

from __future__ import annotations

from collections import defaultdict
import threading


class MetricsRegistry:
    """Thread-safe counter and latency histogram collector with Prometheus exposition."""

    _LATENCY_BUCKETS: tuple[float, ...] = (10.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 2500.0, 5000.0)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._latency_sum: float = 0.0
        self._latency_count: int = 0
        self._latency_buckets: dict[float, int] = {b: 0 for b in self._LATENCY_BUCKETS}

    def inc(self, name: str, amount: float = 1.0, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += amount

    def observe_latency(self, latency_ms: float) -> None:
        with self._lock:
            self._latency_sum += latency_ms
            self._latency_count += 1
            for bucket in self._LATENCY_BUCKETS:
                if latency_ms <= bucket:
                    self._latency_buckets[bucket] += 1

    def record_gateway_request(
        self,
        *,
        provider: str,
        model: str,
        status: str,
        latency_ms: float,
        input_tokens: int,
        output_tokens: int,
        cost_usd: float,
        cache_hit: bool,
        cache_type: str,
        retry_count: int,
        fallback_used: bool,
    ) -> None:
        """Record low-cardinality metrics for a completed gateway request."""

        self.inc("gateway_requests_total", 1.0, provider=provider, model=model, status=status)
        self.observe_latency(latency_ms)

        if input_tokens > 0:
            self.inc("gateway_tokens_total", float(input_tokens), provider=provider, type="input")
        if output_tokens > 0:
            self.inc("gateway_tokens_total", float(output_tokens), provider=provider, type="output")
        if cost_usd > 0:
            self.inc("gateway_cost_usd_total", cost_usd, provider=provider)

        if cache_hit:
            self.inc("gateway_cache_hits_total", 1.0, cache_type=cache_type)
        else:
            self.inc("gateway_cache_misses_total", 1.0)

        if retry_count > 0:
            self.inc("gateway_retries_total", float(retry_count), provider=provider)
        if fallback_used:
            self.inc("gateway_fallbacks_total", 1.0, provider=provider)
        if status != "success":
            self.inc("gateway_provider_errors_total", 1.0, provider=provider)

    def render_prometheus(self) -> str:
        """Render all collected metrics in Prometheus text exposition format."""

        lines: list[str] = []
        with self._lock:
            by_metric: dict[str, list[tuple[tuple[tuple[str, str], ...], float]]] = defaultdict(list)
            for (name, labels), value in self._counters.items():
                by_metric[name].append((labels, value))

            for name in sorted(by_metric):
                lines.append(f"# TYPE {name} counter")
                for labels, value in sorted(by_metric[name]):
                    if labels:
                        label_str = ",".join(f'{k}="{v}"' for k, v in labels)
                        lines.append(f"{name}{{{label_str}}} {value}")
                    else:
                        lines.append(f"{name} {value}")

            lines.append("# TYPE gateway_request_latency_ms histogram")
            for bucket in self._LATENCY_BUCKETS:
                lines.append(
                    f'gateway_request_latency_ms_bucket{{le="{bucket}"}} {self._latency_buckets[bucket]}'
                )
            lines.append(f'gateway_request_latency_ms_bucket{{le="+Inf"}} {self._latency_count}')
            lines.append(f"gateway_request_latency_ms_sum {round(self._latency_sum, 3)}")
            lines.append(f"gateway_request_latency_ms_count {self._latency_count}")

        return "\n".join(lines) + "\n"


_GLOBAL_METRICS = MetricsRegistry()


def get_metrics_registry() -> MetricsRegistry:
    """Return the process-wide MetricsRegistry singleton."""

    return _GLOBAL_METRICS
