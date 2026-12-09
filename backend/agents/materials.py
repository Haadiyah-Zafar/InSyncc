"""Material ingestion workflow (issue #27; extended by #28).

An upload stores the file and submits a ``material.uploaded`` event. The
background worker (#19) runs this workflow for it:

1. ``check_stored_file`` (#27): the material still exists; its stored file can
   be read back and its SHA-256 matches the hash in its ``file_path``. A missing
   or altered file fails the job with ``file_missing`` or ``file_changed``;
   Storage not answering is ``storage_unavailable``, which the worker retries.
2. Text extraction, chunking and embeddings are added by #28, which then marks
   the material ``ready``. Until then a checked material stays ``processing``.

When the job finally fails, the material is marked ``failed`` (router failure
hook); the job's ``last_error_code`` says why. A material deleted while its job
waits is simply skipped.

Only identifiers go into the workflow state, never file content.
"""

import hashlib
import uuid
from typing import Any

from agents.core.base import AgentFailed
from agents.core.context import WorkflowContext, workflow_graph
from agents.core.router import EventRouter
from agents.core.state import InSyncState
from app.db.models import LearningMaterial, MaterialStatus
from app.services.material_storage import (
    MaterialStorage,
    ObjectMissing,
    StorageUnavailable,
)
from langgraph.graph import END, START
from langgraph.runtime import Runtime
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

WORKFLOW = "material_ingestion"
EVENT = "material.uploaded"
STEP = "materials"  # the name failures are reported under


def material_id_of(state: InSyncState) -> uuid.UUID:
    return uuid.UUID(state["event"]["payload"]["material_id"])


def ingestion_graph(storage: MaterialStorage):
    def check_stored_file(
        state: InSyncState, runtime: Runtime[WorkflowContext]
    ) -> dict[str, Any]:
        material_id = material_id_of(state)
        with runtime.context.sessions() as session:
            material = session.get(LearningMaterial, material_id)
            if material is None:
                return {}  # deleted while waiting: nothing to do
            path = material.file_path
            if material.status is MaterialStatus.failed:
                # A retry: show it as processing again.
                material.status = MaterialStatus.processing
                session.commit()
        try:
            content = storage.download(path)
        except ObjectMissing:
            raise AgentFailed(STEP, "file_missing") from None
        except StorageUnavailable:
            raise AgentFailed(STEP, "storage_unavailable") from None
        expected = path.split("/")[2]
        if hashlib.sha256(content).hexdigest() != expected:
            raise AgentFailed(STEP, "file_changed")
        return {}

    graph = workflow_graph()
    graph.add_node("check_stored_file", check_stored_file)
    graph.add_edge(START, "check_stored_file")
    graph.add_edge("check_stored_file", END)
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
    router: EventRouter, sessions: sessionmaker[Session], storage: MaterialStorage
) -> None:
    router.add_workflow(WORKFLOW, ingestion_graph(storage))
    router.route(EVENT, workflow=WORKFLOW, producers={"api"})
    router.on_failure(WORKFLOW, mark_failed(sessions))
