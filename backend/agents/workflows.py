"""The application's workflows (registered at startup by ``app.main``).

Requests call ``app.state.workflows.router.submit(event)``; the background
worker (#19) runs the job, and ``GET /jobs/{job_id}`` reports its status.

Registered:

- ``material_ingestion`` for ``material.uploaded`` (#27, #28), when file storage
  is configured. Without an embedding key it still runs and fails each material
  with ``embeddings_not_configured``.

Feature issues add their workflows here, for example quiz generation and
progress analysis.
"""

from dataclasses import dataclass

from agents import materials
from agents.core.router import EventRouter
from app.llm import LLMServices
from app.services.material_storage import MaterialStorage
from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class WorkflowServices:
    sessions: sessionmaker[Session]
    storage: MaterialStorage | None = None
    llm: LLMServices | None = None


def register_workflows(router: EventRouter, services: WorkflowServices) -> None:
    """Register the application's workflows on ``router``."""
    if services.storage is not None:
        llm = services.llm

        def embedder():
            if llm is None:
                from app.llm.errors import LLMConfigurationError

                raise LLMConfigurationError("model gateway not configured")
            return llm.embeddings

        materials.register(router, services.sessions, services.storage, embedder)
