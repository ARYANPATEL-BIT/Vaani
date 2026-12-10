"""The provider-neutral interface every language model provider implements.

Callers depend on `LLMProvider`, `Message`, `TextChunk` and the error types
here — never on a vendor module. Swapping or adding a vendor then means writing
one new class, not editing every caller.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Message:
    """One message in a conversation, in OUR role names, not a vendor's.

    Each provider translates these (Gemini calls the assistant "model" and
    takes system text in a separate field).
    """

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class TextChunk:
    """One piece of streamed text.

    `model` is the model the provider says actually produced it (it can differ
    from the one we asked for), or None if the provider did not say.
    `provider` is the provider's name ("groq", "gemini"...), set by the
    ProviderChain (a provider used on its own leaves it None).
    """

    text: str
    model: str | None = None
    provider: str | None = None


# --- Errors -----------------------------------------------------------------
# A small, fixed set. Callers branch on the TYPE (retry later? fix the key?
# try another provider?) instead of parsing vendor messages or HTTP codes.
# Messages must never contain a secret.


class ProviderError(Exception):
    """Base class for every provider failure. Never raised directly."""


class RateLimitedError(ProviderError):
    """The provider refused because we are sending too much (HTTP 429).

    `retry_after_s`: the seconds its Retry-After header asked us to wait, or
    None when it sent none. The chain then skips that entry until the time
    is up (providers/budget.py).
    """

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class RequestTooLargeError(ProviderError):
    """The request is bigger than this provider accepts right now (HTTP 413:
    Groq's tokens-per-minute limit on a long prompt). Another provider with
    a larger limit may take it, so the chain fails over at once."""


class AuthenticationError(ProviderError):
    """The API key is missing, invalid, expired, or lacks permission."""


class ProviderTimeoutError(ProviderError):
    """No response (or no next chunk) arrived within the configured time."""


class ProviderUnavailableError(ProviderError):
    """Their side is broken: connection refused or reset, DNS failure, or an
    HTTP 5xx / over-capacity response. Another provider may well work."""


class ProviderFailedError(ProviderError):
    """Anything else, usually a problem on OUR side that another provider would
    not fix: a bad request (400), unknown model ID (404), no credits (402), a
    blocked prompt, or a malformed response."""


@dataclass(frozen=True)
class Attempt:
    """What one provider in a chain did before the chain gave up on it."""

    provider: str  # "provider:model", as in a [chains] entry
    error: str  # the error type's name, e.g. "RateLimitedError"
    detail: str  # the error message (already free of secrets)
    elapsed_ms: float  # from starting this provider to its failure


class ProvidersExhaustedError(ProviderError):
    """Every provider in the chain was skipped (daily budget, Retry-After) or
    failed with an error that allowed failover.

    `attempts` holds what each one did, in the order they were tried; a
    skipped one has error "Skipped" (daily budget) or "RetryAfter".
    `retry_in_s`: seconds until the next daily budget reset, when the chain
    has a budget (else None). Background jobs use it to decide when to try
    again (lectures/model.ExhaustedRetry).
    """

    def __init__(
        self, attempts: Sequence[Attempt], retry_in_s: float | None = None
    ) -> None:
        self.attempts = list(attempts)
        self.retry_in_s = retry_in_s
        tried = "; ".join(
            f"{a.provider}: {a.error} after {a.elapsed_ms:.0f} ms ({a.detail})"
            for a in self.attempts
        )
        super().__init__(f"all providers failed: {tried}")


class LLMProvider(ABC):
    """A language model that streams its answer as it is generated."""

    @abstractmethod
    def stream(
        self,
        messages: Sequence[Message],
        cancel: asyncio.Event,
        json_schema: dict | None = None,
    ) -> AsyncIterator[TextChunk]:
        """Send `messages` and yield text chunks in the order they arrive.

        `cancel` is the cancellation token. Once it is set, implementations
        stop yielding and close the underlying HTTP connection at once — even
        in the middle of waiting for the headers or the next chunk (see
        providers/streaming.py). A cancelled stream ends without an error.

        `json_schema` (optional): the reply must be JSON of this shape (JSON
        Schema, no $ref). A provider with a JSON mode uses it (gemini.py);
        one without ignores it, and the caller still validates the reply.

        Implementations are async generators (`async def ... yield`), which
        is why this is declared with plain `def` returning an AsyncIterator.

        Raises a ProviderError subclass on failure, and SpendCapExceededError
        (vaani.spend) if the request cap is used up.
        """

    @abstractmethod
    async def aclose(self) -> None:
        """Release network resources (open connections)."""
