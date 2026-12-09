"""Material ingestion workflow (issues #27 and #28).

An upload stores the file and submits a ``material.uploaded`` event. The
background worker (#19) runs this workflow for it. Its one step,
``process_material``:

1. skips a material deleted while its job waited;
2. reads the stored file back and checks its SHA-256 against the hash in its
   ``file_path`` (#27);
3. extracts the text (pypdf, python-docx, or UTF-8 text) and splits it into
   chunks of about 500 tokens with 50 overlap (P0-07 S6; ``chunking``);
4. embeds the chunks with the approved model (S3a, 2048 dimensions; #18
   ``EmbeddingClient``, which rejects another model or dimension);
5. in one transaction, replaces the material's chunks and marks it ``ready``.

Nothing is stored until every chunk has its embedding, so a failed or partial
run never leaves a ``ready`` material or half its chunks. Running it again (a
retry) replaces the chunks, never duplicates them.

Failure codes (the job's ``last_error_code``; the material becomes ``failed``
once the job finally fails):

- retried automatically: ``storage_unavailable``, ``embedding_unavailable``;
- not retried: ``file_missing``, ``file_changed``, ``unreadable_file``,
  ``encrypted_file``, ``no_text``, ``embedding_mismatch``, ``embedding_failed``,
  ``embeddings_not_configured``.

Only identifiers go into the workflow state, never file content or text.
"""

import functools
import hashlib
import logging
import uuid
from collections.abc import Callable
from typing import Any

from agents.core.base import AgentFailed, BaseAgent
from agents.core.context import WorkflowContext, workflow_graph
from agents.core.router import EventRouter
from agents.core.state import InSyncState
from app.db.models import LearningMaterial, MaterialChunk, MaterialStatus
from app.llm.embeddings import MAX_BATCH, EmbeddingClient
from app.llm.errors import (
    TRANSIENT,
    EmbeddingCompatibilityError,
    EmbeddingError,
    FailureKind,
    LLMConfigurationError,
)
from app.services.chunking import chunk_text
from app.services.material_storage import (
    MaterialStorage,
    ObjectMissing,
    StorageUnavailable,
)
from app.services.material_text import ExtractionFailed, extract_text
from langgraph.graph import END, START
from langgraph.runtime import Runtime
from sqlalchemy import delete, insert, update
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("insync.materials")

WORKFLOW = "material_ingestion"
EVENT = "material.uploaded"
STEP = "materials"  # the name failures are reported under

# Returns the embedding client, or raises LLMConfigurationError without a key.
Embedder = Callable[[], EmbeddingClient]


def material_id_of(state: InSyncState) -> uuid.UUID:
    return uuid.UUID(state["event"]["payload"]["material_id"])


def _fail(code: str) -> AgentFailed:
    return AgentFailed(STEP, code)


def _embed(embedder: Embedder, texts: list[str], material_id: uuid.UUID):
    try:
        client = embedder()
    except LLMConfigurationError:
        raise _fail("embeddings_not_configured") from None
    vectors: list[tuple[float, ...]] = []
    for start in range(0, len(texts), MAX_BATCH):
        batch = texts[start : start + MAX_BATCH]
        call = functools.partial(
            client.embed, batch, request_id=f"material:{material_id}:{start}"
        )
        try:
            result = BaseAgent.call_async(call)
        except EmbeddingCompatibilityError:
            raise _fail("embedding_mismatch") from None
        except EmbeddingError as error:
            temporary = (
                error.kind is None
                or error.kind in TRANSIENT
                or (error.kind is FailureKind.QUOTA_EXHAUSTED)
            )
            raise _fail(
                "embedding_unavailable" if temporary else "embedding_failed"
            ) from None
        vectors.extend(result.vectors)
    return vectors


def ingestion_graph(storage: MaterialStorage, embedder: Embedder):
    def process_material(
        state: InSyncState, runtime: Runtime[WorkflowContext]
    ) -> dict[str, Any]:
        material_id = material_id_of(state)
        with runtime.context.sessions() as session:
            material = session.get(LearningMaterial, material_id)
            if material is None:
                return {}  # deleted while waiting: nothing to do
            path = material.file_path
            if material.status is not MaterialStatus.processing:
                # A retry or reprocessing: never show old chunks as ready.
                material.status = MaterialStatus.processing
                session.commit()

        try:
            content = storage.download(path)
        except ObjectMissing:
            raise _fail("file_missing") from None
        except StorageUnavailable:
            raise _fail("storage_unavailable") from None
        if hashlib.sha256(content).hexdigest() != path.split("/")[2]:
            raise _fail("file_changed")
        try:
            text = extract_text(path.rsplit("/", 1)[-1], content)
        except ExtractionFailed as failed:
            raise _fail(failed.code) from None
        chunks = chunk_text(text)
        vectors = _embed(embedder, chunks, material_id)

        with runtime.context.sessions() as session:
            material = session.get(LearningMaterial, material_id, with_for_update=True)
            if material is None:
                return {}  # deleted while processing
            session.execute(
                delete(MaterialChunk).where(MaterialChunk.material_id == material_id)
            )
            session.execute(
                insert(MaterialChunk),
                [
                    {
                        "material_id": material_id,
                        "chunk_index": index,
                        "chunk_text": chunk,
                        "embedding": list(vector),
                    }
                    for index, (chunk, vector) in enumerate(
                        zip(chunks, vectors, strict=True)
                    )
                ],
            )
            material.status = MaterialStatus.ready
            session.commit()
        logger.info("material_ready material_id=%s chunks=%d", material_id, len(chunks))
        return {}

    graph = workflow_graph()
    graph.add_node("process_material", process_material)
    graph.add_edge(START, "process_material")
    graph.add_edge("process_material", END)
    return graph


def mark_failed(sessions: sessionmaker[Session]):
    def hook(payload: dict[str, Any], code: str) -> None:
        material_id = uuid.UUID(payload["payload"]["material_id"])
        with sessions() as session:
            session.execute(
                update(LearningMaterial)
                .where(LearningMaterial.material_id == material_id)
                .values(status=MaterialStatus.failed)
            )
            session.commit()

    return hook


def register(
    router: EventRouter,
    sessions: sessionmaker[Session],
    storage: MaterialStorage,
    embedder: Embedder,
) -> None:
    router.add_workflow(WORKFLOW, ingestion_graph(storage, embedder))
    router.route(EVENT, workflow=WORKFLOW, producers={"api"})
    router.on_failure(WORKFLOW, mark_failed(sessions))
