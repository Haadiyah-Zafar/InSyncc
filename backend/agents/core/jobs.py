"""Workflow run records in the S16 ``job`` table (issue #17).

Status changes are compare-and-set, so two processes never run the same job at
once. Leases and retries belong to the background worker (#19).
"""

import hashlib
import uuid

from app.db.models import Job, JobStatus
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session


def job_key(event_type: str, actor_id: uuid.UUID, client_key: str) -> str:
    """Namespace the client's idempotency key (P0-09 C2) by event type and actor,
    so two users can never collide on, or discover, each other's runs."""
    raw = f"{event_type}\x00{actor_id}\x00{client_key}".encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def create_or_get(session: Session, *, kind: str, key: str) -> tuple[Job, bool]:
    """Insert a pending job for ``key``, or return the existing one. Commits."""
    job_id = session.scalar(
        insert(Job)
        .values(kind=kind, status=JobStatus.pending, idempotency_key=key, attempts=0)
        .on_conflict_do_nothing(index_elements=[Job.idempotency_key])
        .returning(Job.job_id)
    )
    session.commit()
    created = job_id is not None
    job = session.scalars(select(Job).where(Job.idempotency_key == key)).one()
    return job, created


def transition(
    session: Session,
    job_id: uuid.UUID,
    *,
    from_: tuple[JobStatus, ...],
    to: JobStatus,
    count_attempt: bool = False,
) -> bool:
    """Move a job between states only if it is in one of ``from_``. Commits."""
    values: dict[str, object] = {"status": to}
    if count_attempt:
        values["attempts"] = Job.attempts + 1
    changed = session.execute(
        update(Job).where(Job.job_id == job_id, Job.status.in_(from_)).values(**values)
    ).rowcount
    session.commit()
    return changed == 1


def status_of(session: Session, job_id: uuid.UUID) -> JobStatus | None:
    return session.scalar(select(Job.status).where(Job.job_id == job_id))
