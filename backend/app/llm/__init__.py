"""Model-provider adapters with validated outputs (issue #18, P1-08).

Agents use ``LLMClient.generate`` (text) and ``EmbeddingClient.embed`` through
``app.state.llm``; they never call a provider directly. See ``backend/README.md``
("Model gateway") for the contract.
"""

import logging
from dataclasses import dataclass

from pydantic import SecretStr

from app.config import Settings
from app.llm.client import AttemptRecord, Generation, LLMClient
from app.llm.embeddings import APPROVED_EMBEDDING_SPACE, EmbeddingClient, Embeddings
from app.llm.errors import (
    EmbeddingCompatibilityError,
    LLMConfigurationError,
    LLMError,
    LLMRequestError,
    LLMUnavailable,
    LLMUnverified,
    OutputRejected,
)
from app.llm.policy import (
    DEFAULT_ROUTES_FILE,
    Mode,
    Operation,
    RouteRegistry,
    load_registry,
)
from app.llm.transport import ChatMessage, OpenRouterTransport

__all__ = [
    "AttemptRecord",
    "ChatMessage",
    "EmbeddingClient",
    "Embeddings",
    "Generation",
    "LLMClient",
    "LLMConfigurationError",
    "LLMError",
    "LLMRequestError",
    "LLMServices",
    "LLMUnavailable",
    "LLMUnverified",
    "Mode",
    "Operation",
    "OutputRejected",
    "build_llm_services",
]

logger = logging.getLogger("insync.llm")


@dataclass
class LLMServices:
    """One per process, so route health is shared by every request."""

    registry: RouteRegistry
    _api_key: SecretStr | None
    _embedding_model: str
    _transport: OpenRouterTransport | None = None
    _text: LLMClient | None = None
    _embeddings: EmbeddingClient | None = None

    @property
    def configured(self) -> bool:
        return self._api_key is not None

    def _get_transport(self) -> OpenRouterTransport:
        if self._api_key is None:
            raise LLMConfigurationError("OPENROUTER_API_KEY is not set")
        if self._transport is None:
            self._transport = OpenRouterTransport(self._api_key)
        return self._transport

    @property
    def text(self) -> LLMClient:
        if self._text is None:
            self._text = LLMClient(self.registry, self._get_transport())
        return self._text

    @property
    def embeddings(self) -> EmbeddingClient:
        if self._embeddings is None:
            self._embeddings = EmbeddingClient(
                self._get_transport(),
                self.registry.policy,
                configured_model=self._embedding_model,
            )
        return self._embeddings

    async def aclose(self) -> None:
        if self._transport is not None:
            await self._transport.aclose()


def build_llm_services(settings: Settings) -> LLMServices:
    """Validate the route file now; connect to the provider only on first use."""
    registry = load_registry(settings.llm_routes_file or DEFAULT_ROUTES_FILE)
    if registry.pool_shortfall:
        logger.warning(
            "llm_pool_below_minimum routes=%d minimum=%d",
            len(registry.routes),
            registry.policy.minimum_pool_size,
        )
    # Fail at startup, not on the first upload, if the embedding model was changed
    # without a re-embedding migration.
    if settings.embedding_model != APPROVED_EMBEDDING_SPACE.model:
        raise EmbeddingCompatibilityError(
            "EMBEDDING_MODEL differs from the stored vector space; "
            "changing it requires an approved re-embedding migration"
        )
    return LLMServices(registry, settings.openrouter_api_key, settings.embedding_model)
