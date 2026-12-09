"""The application's workflows (registered at startup by ``app.main``).

Requests call ``app.state.workflows.router.submit(event)``; the background
worker (#19) runs the job, and ``GET /jobs/{job_id}`` reports its status.

Registered:

- ``material_ingestion`` for ``material.uploaded`` (#27, extended by #28), when
  file storage is configured.

Feature issues add their workflows here, for example quiz generation and
progress analysis.
"""

from dataclasses import dataclass

from agents import materials
from agents.core.router import EventRouter
from app.services.material_storage import MaterialStorage
from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class WorkflowServices:
    sessions: sessionmaker[Session]
    storage: MaterialStorage | None = None


def register_workflows(router: EventRouter, services: WorkflowServices) -> None:
    """Register the application's workflows on ``router``."""
    if services.storage is not None:
        materials.register(router, services.sessions, services.storage)
