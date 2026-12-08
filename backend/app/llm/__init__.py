"""Model-provider adapters with validated outputs (issue #18, P1-08).

Agents use ``LLMClient.generate`` (text) and ``EmbeddingClient.embed`` through
``app.state.llm``; they never call a provider directly. See ``backend/README.md``
("Model gateway") for the contract.
"""

import logging
from dataclasses import dataclass, field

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
    Gateway,
    Mode,
    Operation,
    RouteRegistry,
    load_registry,
)
from app.llm.transport import ChatMessage, GroqTransport, OpenRouterTransport

__all__ = [
    "AttemptRecord",
    "ChatMessage",
    "EmbeddingClient",
    "Embeddings",
    "Gateway",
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
    """One per process, so route health is shared by every request.

    Each gateway is used only when its key is set; routes of a gateway without a
    key are skipped. Embeddings always use OpenRouter (Groq has none).
    """

    registry: RouteRegistry
    _keys: dict[Gateway, SecretStr]
    _embedding_model: str
    _transports: dict[Gateway, GroqTransport | OpenRouterTransport] = field(
        default_factory=dict
    )
    _text: LLMClient | None = None
    _embeddings: EmbeddingClient | None = None

    @property
    def configured(self) -> bool:
        return bool(self._keys)

    @property
    def gateways(self) -> tuple[Gateway, ...]:
        return tuple(gateway for gateway in Gateway if gateway in self._keys)

    def _transport(self, gateway: Gateway) -> GroqTransport | OpenRouterTransport:
        if gateway not in self._keys:
            raise LLMConfigurationError(f"{KEY_NAMES[gateway]} is not set")
        if gateway not in self._transports:
            factory = TRANSPORTS[gateway]
            self._transports[gateway] = factory(self._keys[gateway])
        return self._transports[gateway]

    @property
    def text(self) -> LLMClient:
        if not self._keys:
            raise LLMConfigurationError(
                "Neither OPENROUTER_API_KEY nor GROQ_API_KEY is set"
            )
        if self._text is None:
            self._text = LLMClient(
                self.registry,
                {gateway: self._transport(gateway) for gateway in self.gateways},
            )
        return self._text

    @property
    def embeddings(self) -> EmbeddingClient:
        if self._embeddings is None:
            self._embeddings = EmbeddingClient(
                self._transport(Gateway.OPENROUTER),
                self.registry.policy,
                configured_model=self._embedding_model,
            )
        return self._embeddings

    async def aclose(self) -> None:
        for transport in self._transports.values():
            await transport.aclose()


KEY_NAMES = {Gateway.OPENROUTER: "OPENROUTER_API_KEY", Gateway.GROQ: "GROQ_API_KEY"}
TRANSPORTS = {Gateway.OPENROUTER: OpenRouterTransport, Gateway.GROQ: GroqTransport}


def build_llm_services(settings: Settings) -> LLMServices:
    """Validate the route file now; connect to the providers only on first use."""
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
    keys = {
        gateway: key
        for gateway, key in (
            (Gateway.OPENROUTER, settings.openrouter_api_key),
            (Gateway.GROQ, settings.groq_api_key),
        )
        if key is not None
    }
    return LLMServices(registry, keys, settings.embedding_model)
