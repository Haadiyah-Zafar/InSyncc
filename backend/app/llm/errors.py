"""Provider failure classes and the outcomes callers see (issue #18).

Transports raise ``ProviderError`` with a ``FailureKind``. ``LLMClient`` decides
what each kind means for the request (fail over, stop, or block the quota
domain) and finally raises one of the ``LLMError`` subclasses. No exception here
carries prompt text, model output, response bodies or credentials.
"""

from dataclasses import dataclass
from enum import StrEnum


class FailureKind(StrEnum):
    # Transient: try the next eligible route (P1-08 acceptance: 429, timeout,
    # connection failure, provider 5xx). Counted by the circuit breaker.
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    SERVER_ERROR = "server_error"
    EMPTY_REPLY = "empty_reply"
    # The shared account cannot serve anything until its reset (daily cap, 402).
    QUOTA_EXHAUSTED = "quota_exhausted"
    # This route is misconfigured or withdrawn (404, model-level 403): skip it.
    ROUTE_UNAVAILABLE = "route_unavailable"
    # Stop the request at once; another model would fail the same way.
    AUTHENTICATION = "authentication"
    INVALID_REQUEST = "invalid_request"


TRANSIENT = frozenset(
    {
        FailureKind.RATE_LIMITED,
        FailureKind.TIMEOUT,
        FailureKind.CONNECTION,
        FailureKind.SERVER_ERROR,
        FailureKind.EMPTY_REPLY,
    }
)


@dataclass(eq=False)
class ProviderError(Exception):
    kind: FailureKind
    status: int | None = None
    # Seconds until the route (or, for QUOTA_EXHAUSTED, the domain) may be used.
    retry_after_s: float | None = None

    def __str__(self) -> str:
        status = f" (HTTP {self.status})" if self.status is not None else ""
        return f"{self.kind}{status}"


class Outcome(StrEnum):
    """Why a logical request produced no validated result."""

    UNAVAILABLE = "unavailable"  # no eligible route, chain or deadline exhausted
    UNVERIFIED = "unverified"  # outputs failed validation after regeneration
    CONFIGURATION = "configuration"  # credentials or setup are wrong
    INVALID_REQUEST = "invalid_request"  # the request itself was rejected


# P0-07 S22, approved wording. Shown to learners; the "slow" message is shown by
# the client while it waits (S20: over 20 s), not by the adapter.
LEARNER_MESSAGES = {
    "slow": "The tutor is taking longer than usual. Please wait a moment.",
    Outcome.UNAVAILABLE: (
        "The tutor is not active right now. Please wait a few minutes and try again."
    ),
    Outcome.UNVERIFIED: (
        "The tutor could not give a verified answer. "
        "Please try again or ask your teacher."
    ),
    Outcome.CONFIGURATION: (
        "InSync is temporarily down. Your saved work is safe. Please try again shortly."
    ),
    Outcome.INVALID_REQUEST: (
        "The tutor could not give a verified answer. "
        "Please try again or ask your teacher."
    ),
    "material_processing": (
        "Your material is still being processed. It will appear here when ready."
    ),
}


class LLMError(Exception):
    outcome: Outcome

    def __init__(self, detail: str, attempts: tuple = ()):
        super().__init__(detail)
        self.detail = detail
        # AttemptRecord tuple (see client.py): model, reason, timings; no content.
        self.attempts = attempts

    @property
    def learner_message(self) -> str:
        return LEARNER_MESSAGES[self.outcome]


class LLMUnavailable(LLMError):
    outcome = Outcome.UNAVAILABLE


class LLMUnverified(LLMError):
    outcome = Outcome.UNVERIFIED


class LLMConfigurationError(LLMError):
    outcome = Outcome.CONFIGURATION


class LLMRequestError(LLMError):
    outcome = Outcome.INVALID_REQUEST


class IdempotencyConflict(LLMError):
    """The same request ID was reused for a different request."""

    outcome = Outcome.INVALID_REQUEST


class OutputRejected(Exception):
    """Raised by an operation's validator: the output breaks a content rule.

    ``reason`` is a short code (for example ``reveals_answer``), logged as is.
    """

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class EmbeddingError(Exception):
    """Embedding failure. Never falls back to a different embedding model."""

    def __init__(self, detail: str, kind: FailureKind | None = None):
        super().__init__(detail)
        self.kind = kind


class EmbeddingCompatibilityError(EmbeddingError):
    """Model or dimension differs from the stored vector space (P0-07 S3)."""
