"""Embedding adapter, kept separate from text-generation failover (issue #18).

Stored vectors belong to one embedding space: the approved model and dimension
(P0-07 §10, S3a: ``nvidia/nemotron-3.5-embed-1b:free``, 2048, ``vector(2048)``
without an index; it replaced the withdrawn ``nemotron-3-embed-1b`` on 8 Dec 2026).
Equal dimensions do not make two models' spaces interchangeable, so:

- configuring another model fails at construction (a model change needs an
  approved re-embedding migration and a new ``EmbeddingSpace``);
- a reply from another model, or with another dimension, is rejected and no
  vectors are returned;
- transient failures retry the same model only, within the S8 attempt cap and
  the mode's deadline. There is no cross-model embedding fallback.
"""

import asyncio
import logging
import math
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from app.llm.errors import (
    TRANSIENT,
    EmbeddingCompatibilityError,
    EmbeddingError,
    FailureKind,
    ProviderError,
)
from app.llm.policy import FailoverPolicy, Mode
from app.llm.transport import EmbeddingTransport, Usage

logger = logging.getLogger("insync.llm")

MAX_BATCH = 64


@dataclass(frozen=True)
class EmbeddingSpace:
    model: str
    dimension: int


# P0-07 §10 S3a (approved 8 Dec 2026). Changing it needs a migration of stored vectors.
APPROVED_EMBEDDING_SPACE = EmbeddingSpace("nvidia/nemotron-3.5-embed-1b:free", 2048)


@dataclass(frozen=True)
class Embeddings:
    space: EmbeddingSpace
    vectors: tuple[tuple[float, ...], ...]
    usage: Usage


class EmbeddingClient:
    def __init__(
        self,
        transport: EmbeddingTransport,
        policy: FailoverPolicy,
        *,
        configured_model: str,
        space: EmbeddingSpace = APPROVED_EMBEDDING_SPACE,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        if configured_model != space.model:
            raise EmbeddingCompatibilityError(
                "EMBEDDING_MODEL differs from the stored vector space; "
                "changing it requires an approved re-embedding migration"
            )
        self.space = space
        self._transport = transport
        self._policy = policy
        self._clock = clock
        self._sleep = sleep

    async def embed(
        self,
        texts: Sequence[str],
        *,
        request_id: str,
        mode: Mode = Mode.BACKGROUND,
    ) -> Embeddings:
        texts = list(texts)
        if not texts or len(texts) > MAX_BATCH:
            raise EmbeddingError(f"embed between 1 and {MAX_BATCH} texts per call")
        if any(not text.strip() for text in texts):
            raise EmbeddingError("cannot embed empty text")
        deadline = self._clock() + self._policy.deadline_s(mode)
        last: ProviderError | None = None
        for attempt in range(1, self._policy.max_models_per_operation + 1):
            remaining = deadline - self._clock()
            if remaining < 1.0:
                break
            timeout_s = min(self._policy.attempt_timeout_s, remaining)
            try:
                async with asyncio.timeout(timeout_s):
                    reply = await self._transport.embed(
                        self.space.model, texts, timeout_s=timeout_s
                    )
            except (ProviderError, TimeoutError) as caught:
                last = (
                    caught
                    if isinstance(caught, ProviderError)
                    else ProviderError(FailureKind.TIMEOUT)
                )
                self._log(request_id, attempt, last.kind.value, len(texts))
                if last.kind not in TRANSIENT:
                    raise EmbeddingError(
                        "embedding request failed", last.kind
                    ) from None
                if last.retry_after_s is not None:
                    wait = last.retry_after_s
                    if self._clock() + wait + 1.0 > deadline:
                        break
                    await self._sleep(wait)
                continue
            self._check(reply.model, reply.vectors, len(texts))
            self._log(request_id, attempt, "ok", len(texts))
            return Embeddings(self.space, reply.vectors, reply.usage)
        raise EmbeddingError(
            "embedding unavailable", last.kind if last is not None else None
        )

    def _check(
        self, model: str, vectors: tuple[tuple[float, ...], ...], count: int
    ) -> None:
        # OpenRouter may echo the ID without the ":free" variant; same weights.
        if model.split(":")[0] != self.space.model.split(":")[0]:
            raise EmbeddingCompatibilityError("reply came from a different model")
        if len(vectors) != count:
            raise EmbeddingError("reply has the wrong number of vectors")
        for vector in vectors:
            if len(vector) != self.space.dimension:
                raise EmbeddingCompatibilityError(
                    f"vector dimension {len(vector)} != {self.space.dimension}"
                )
            if not all(math.isfinite(value) for value in vector):
                raise EmbeddingError("reply contains a non-finite value")

    @staticmethod
    def _log(request_id: str, attempt: int, outcome: str, count: int) -> None:
        logger.info(
            "embedding_attempt request_id=%s attempt=%d outcome=%s texts=%d",
            request_id,
            attempt,
            outcome,
            count,
        )
