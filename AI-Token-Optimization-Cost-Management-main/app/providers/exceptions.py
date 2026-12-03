"""Provider-independent exceptions for LLM gateway operations."""


class ProviderError(Exception):
    """Base exception for all LLM provider failures."""

    retryable: bool = False


class ProviderConfigError(ProviderError):
    """Raised when a provider is misconfigured or missing credentials."""

    retryable = False


class ProviderAuthError(ProviderError):
    """Raised when provider authentication fails (e.g., invalid API key)."""

    retryable = False


class ProviderRateLimitError(ProviderError):
    """Raised when provider rate limits or quotas are exceeded."""

    retryable = True

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request times out."""

    retryable = True


class ProviderNetworkError(ProviderError):
    """Raised when a network/connectivity error occurs calling a provider."""

    retryable = True


class ProviderUnavailableError(ProviderError):
    """Raised when a requested provider or model is not available."""

    retryable = True
