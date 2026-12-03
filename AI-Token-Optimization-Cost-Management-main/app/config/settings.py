from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    app_name: str = "AI Token Optimization & Cost Management Platform"
    default_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-lite-latest"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_default_model: str = "gpt-4o-mini"
    anthropic_api_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    anthropic_default_model: str = "claude-3-5-haiku-latest"
    anthropic_api_version: str = "2023-06-01"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_default_model: str = "openai/gpt-oss-20b"
    provider_timeout_seconds: float = 30.0
    retry_max_retries: int = 2
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_recovery_seconds: float = 30.0
    redact_prompts_in_logs: bool = False
    auth_required: bool = False
    database_url: str = ""
    input_cost_per_million_tokens: float = 0.0
    output_cost_per_million_tokens: float = 0.0
    redis_url: str = ""
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    cache_ttl_seconds: int = 3600
    exact_cache_enabled: bool = True
    semantic_cache_enabled: bool = True
    semantic_cache_threshold: float = 0.85
    semantic_cache_ttl_seconds: int = 3600
    cache_in_memory_fallback: bool = True
    max_context_tokens: int = 4096
    summary_trigger_tokens: int = 3000

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for reuse across requests."""

    return Settings()
