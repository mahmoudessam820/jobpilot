"""Provider integration error taxonomy.

retryable=True  -> transient: safe to retry with backoff.
retryable=False -> permanent: fail the run/record, never blind-retry.
"""


class ProviderError(Exception):
    """Base class for all provider integration failures."""

    retryable = False


class ProviderConfigError(ProviderError):
    """Source/board configuration is invalid or unknown."""


class ProviderTermsError(ProviderError):
    """Provider terms or permitted-use rules block this access method."""


class ProviderAuthError(ProviderError):
    """Credentials missing, invalid, or revoked."""


class ProviderPayloadError(ProviderError):
    """A single record failed schema validation; skip the record, keep the run."""


# Base transient failures
class ProviderTransientError(ProviderError):
    """Base for transient failures."""

    retryable = True


class ProviderRateLimitError(ProviderTransientError):
    """Provider signaled rate limiting (429 or equivalent)."""


class ProviderTimeoutError(ProviderTransientError):
    """Request exceeded the adapter timeout."""


class ProviderTransportError(ProviderTransientError):
    """Network failure or 5xx-class response."""
