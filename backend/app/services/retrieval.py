"""Authorized top-three material retrieval (issue #29).

Approved: the top 3 chunks (P0-07 S6); filter by the authorized class and the
current topic **before** similarity selection (AGENTS.md); "missing material"
means no chunk above the relevance threshold (P0-05 G). User decisions of
9 Dec 2026: the threshold is **0.15** cosine similarity, chosen from a
measurement with the approved embedding model (25 on-topic questions scored
0.19-0.53 against their topic, 6 off-topic ones at most 0.10); retrieval is
internal, used by the Tutor Agent (#30), with no API endpoint of its own.

One call, :meth:`Retriever.retrieve`:

1. **Access, checked on every call.** The caller must be the class teacher or
   an enrolled student of the topic's class *now*, so a removed student loses
   retrieval at once (P0-03 E). Others get :class:`RetrievalDenied`.
2. **Material state.** A topic without materials is ``no_material``; one whose
   materials are all still processing or failed is ``not_ready``.
3. **Similarity, inside the topic only.** The question is embedded with the
   approved model (interactive deadline), and the SQL ranks only the chunks of
   that topic's ``ready`` materials. A closer chunk from another topic or class
   is never even compared.
4. Up to three chunks scoring at least 0.15 are returned (``found``); none is
   ``no_match``. Fewer than three is normal.

A failed embedding call raises :class:`RetrievalUnavailable` with a safe code,
so "the provider is down" is never mistaken for "the material doesn't cover
this". No question text is logged.
"""

import enum
import functools
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from agents.core.base import BaseAgent
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.auth.access import ClassRelation, class_relation
from app.auth.dependencies import Principal
from app.db.models import LearningMaterial, MaterialStatus, Topic
from app.llm.embeddings import EmbeddingClient
from app.llm.errors import (
    EmbeddingCompatibilityError,
    EmbeddingError,
    LLMConfigurationError,
)
from app.llm.policy import Mode

logger = logging.getLogger("insync.retrieval")

TOP_K = 3  # P0-07 S6
MIN_SIMILARITY = 0.15  # user decision, 9 Dec 2026 (measured; see module docstring)
MAX_QUESTION_CHARS = 2000

Embedder = Callable[[], EmbeddingClient]

# Class and topic are fixed before similarity is computed: the WHERE clause
# limits the candidates, then ORDER BY ranks only those. The cosine-distance
# operator lives in the ``extensions`` schema with the ``vector`` type (0007).
SEARCH_SQL = text(
    """
SELECT c.chunk_id, c.material_id, m.title, c.chunk_index, c.chunk_text,
       1 - (c.embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector))
         AS similarity
FROM public.material_chunk AS c
JOIN public.learning_material AS m ON m.material_id = c.material_id
JOIN public.topic AS t ON t.topic_id = m.topic_id
WHERE m.topic_id = :topic_id
  AND t.class_id = :class_id
  AND m.status = 'ready'
ORDER BY c.embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector),
         c.chunk_id
LIMIT :limit
"""
)


class RetrievalStatus(enum.StrEnum):
    FOUND = "found"  # one to three relevant chunks
    NO_MATCH = "no_match"  # ready material, nothing above the threshold
    NO_MATERIAL = "no_material"  # the topic has no materials at all
    NOT_READY = "not_ready"  # materials exist, none ready (processing/failed)


class RetrievalDenied(PermissionError):
    """The caller may not read this topic's content (or it does not exist)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason  # "not_found" or "not_enrolled"


class RetrievalUnavailable(RuntimeError):
    """The question could not be embedded. ``code`` is safe to show and log."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    material_id: uuid.UUID
    material_title: str
    chunk_index: int
    text: str
    similarity: float


@dataclass(frozen=True)
class Retrieval:
    status: RetrievalStatus
    chunks: tuple[RetrievedChunk, ...] = ()
    materials_processing: int = 0
    materials_failed: int = 0


class Retriever:
    def __init__(
        self,
        embedder: Embedder,
        *,
        top_k: int = TOP_K,
        min_similarity: float = MIN_SIMILARITY,
    ):
        self._embedder = embedder
        self.top_k = top_k
        self.min_similarity = min_similarity

    def retrieve(
        self,
        db: Session,
        user: Principal,
        topic_id: uuid.UUID,
        question: str,
        *,
        request_id: str,
    ) -> Retrieval:
        question = question.strip()[:MAX_QUESTION_CHARS]
        if not question:
            raise ValueError("question is empty")
        topic = db.get(Topic, topic_id)
        if topic is None:
            raise RetrievalDenied("not_found")
        relation = class_relation(db, user, topic.class_id)
        if relation is ClassRelation.NONE:
            raise RetrievalDenied("not_found")
        if relation not in (ClassRelation.TEACHER, ClassRelation.ENROLLED):
            raise RetrievalDenied("not_enrolled")

        counts = dict(
            db.execute(
                select(LearningMaterial.status, func.count())
                .where(LearningMaterial.topic_id == topic_id)
                .group_by(LearningMaterial.status)
            ).all()
        )
        processing = counts.get(MaterialStatus.processing, 0)
        failed = counts.get(MaterialStatus.failed, 0)
        if not counts:
            return Retrieval(RetrievalStatus.NO_MATERIAL)
        if not counts.get(MaterialStatus.ready, 0):
            return Retrieval(RetrievalStatus.NOT_READY, (), processing, failed)

        vector = self._embed(question, request_id)
        rows = db.execute(
            SEARCH_SQL,
            {
                "query": _vector_literal(vector),
                "topic_id": topic_id,
                "class_id": topic.class_id,
                "limit": self.top_k,
            },
        ).all()
        chunks = tuple(
            RetrievedChunk(
                chunk_id=row.chunk_id,
                material_id=row.material_id,
                material_title=row.title,
                chunk_index=row.chunk_index,
                text=row.chunk_text,
                similarity=float(row.similarity),
            )
            for row in rows
            if row.similarity >= self.min_similarity
        )
        status = RetrievalStatus.FOUND if chunks else RetrievalStatus.NO_MATCH
        logger.info(
            "retrieval request_id=%s topic_id=%s status=%s chunks=%d",
            request_id,
            topic_id,
            status.value,
            len(chunks),
        )
        return Retrieval(status, chunks, processing, failed)

    def _embed(self, question: str, request_id: str) -> tuple[float, ...]:
        try:
            client = self._embedder()
        except LLMConfigurationError:
            raise RetrievalUnavailable("embeddings_not_configured") from None
        call = functools.partial(
            client.embed, [question], request_id=request_id, mode=Mode.INTERACTIVE
        )
        try:
            return BaseAgent.call_async(call).vectors[0]
        except EmbeddingCompatibilityError:
            raise RetrievalUnavailable("embedding_mismatch") from None
        except EmbeddingError:
            raise RetrievalUnavailable("embedding_unavailable") from None


def _vector_literal(vector: tuple[float, ...]) -> str:
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"
