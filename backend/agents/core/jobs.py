"""Workflow run records in the ``job`` table (S16; #17, extended in #19).

Every change is compare-and-set, so two processes never run the same job:

- **Claiming** moves a job to ``running``, counts the attempt and sets a lease
  (P0-07 S10). The attempt number is also the claim's fencing token: a worker
  that lost its lease cannot renew it or record an outcome afterwards.
- **Leases** are renewed while the job runs. A ``running`` job whose lease has
  expired belongs to a worker that stopped; the next claim continues it from
  its last checkpoint.
- Continuing after a review decision is not a new attempt.

Times come from the database clock (``now()``), so leases work across processes.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.db.models import Job, JobStatus
from sqlalchemy import Row, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

# Waiting states a requester or class teacher may cancel (decision 9 Dec 2026).
CANCELLABLE = (JobStatus.pending, JobStatus.running, JobStatus.paused_for_review)


@dataclass(frozen=True)
class Claim:
    job_id: uuid.UUID
    kind: str
    attempt: int  # attempts after this claim; the fencing token
    payload: dict[str, Any]
    recovered: bool = False  # continues after a worker stopped mid-run
    counted: bool = True  # this claim counted an attempt (not a resume)


def job_key(event_type: str, actor_id: uuid.UUID, client_key: str) -> str:
    """Namespace the client's idempotency key (P0-09 C2) by event type and actor,
    so two users can never collide on, or discover, each other's runs."""
    raw = f"{event_type}\x00{actor_id}\x00{client_key}".encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def create_or_get(
    session: Session,
    *,
    kind: str,
    key: str,
    requested_by: uuid.UUID,
    class_id: uuid.UUID | None,
    payload: dict[str, Any],
) -> tuple[Job, bool]:
    """Insert a pending job for ``key``, or return the existing one. Commits."""
    job_id = session.scalar(
        insert(Job)
        .values(
            kind=kind,
            status=JobStatus.pending,
            idempotency_key=key,
            attempts=0,
            requested_by=requested_by,
            class_id=class_id,
            payload=payload,
        )
        .on_conflict_do_nothing(index_elements=[Job.idempotency_key])
        .returning(Job.job_id)
    )
    session.commit()
    created = job_id is not None
    job = session.scalars(select(Job).where(Job.idempotency_key == key)).one()
    return job, created


def _lease_until(lease: timedelta):
    return func.now() + lease


def _claim_from_row(row: Row) -> Claim:
    return Claim(
        job_id=row.job_id,
        kind=row.kind,
        attempt=row.attempts,
        payload=row.payload,
        recovered=row.previous_status == JobStatus.running.value,
    )


CLAIM_NEXT_SQL = text(
    """
WITH candidate AS (
  SELECT job_id, status::text AS previous_status
  FROM public.job
  WHERE kind = ANY(:kinds)
    AND ((status = 'pending' AND (run_after IS NULL OR run_after <= now()))
         OR (status = 'running'
             AND (lease_expires_at IS NULL OR lease_expires_at < now())))
  ORDER BY coalesce(run_after, created_at), created_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
UPDATE public.job AS job
SET status = 'running',
    attempts = job.attempts + 1,
    lease_expires_at = now() + :lease,
    run_after = NULL
FROM candidate
WHERE job.job_id = candidate.job_id
RETURNING job.job_id, job.kind, job.attempts, job.payload, candidate.previous_status
"""
)


def claim_next(session: Session, *, kinds: list[str], lease: timedelta) -> Claim | None:
    """Claim the oldest due job of ``kinds``: a pending job whose retry time has
    come, or a running job whose worker stopped (expired lease). Commits.

    ``FOR UPDATE SKIP LOCKED`` lets several workers poll at once without
    claiming the same job."""
    if not kinds:
        return None
    row = session.execute(CLAIM_NEXT_SQL, {"kinds": kinds, "lease": lease}).first()
    session.commit()
    return None if row is None else _claim_from_row(row)


def claim(
    session: Session,
    job_id: uuid.UUID,
    *,
    from_: JobStatus,
    lease: timedelta,
    count_attempt: bool = True,
) -> Claim | None:
    """Claim one job now if it is in state ``from_`` (inline runs and resumes).
    Commits."""
    values: dict[str, object] = {
        "status": JobStatus.running,
        "lease_expires_at": _lease_until(lease),
        "run_after": None,
    }
    if count_attempt:
        values["attempts"] = Job.attempts + 1
    row = session.execute(
        update(Job)
        .where(Job.job_id == job_id, Job.status == from_)
        .values(**values)
        .returning(Job.job_id, Job.kind, Job.attempts, Job.payload)
    ).first()
    session.commit()
    if row is None:
        return None
    return Claim(row.job_id, row.kind, row.attempts, row.payload, counted=count_attempt)


def _held(job_id: uuid.UUID, attempt: int):
    return (
        Job.job_id == job_id,
        Job.status == JobStatus.running,
        Job.attempts == attempt,
    )


def renew(session: Session, claim: Claim, *, lease: timedelta) -> bool:
    """Extend the lease. ``False`` means the claim is lost: the job was cancelled,
    or another worker took it over after the lease expired. Commits."""
    changed = session.execute(
        update(Job)
        .where(*_held(claim.job_id, claim.attempt))
        .values(lease_expires_at=_lease_until(lease))
    ).rowcount
    session.commit()
    return changed == 1


def finish(
    session: Session,
    claim: Claim,
    *,
    to: JobStatus,
    error_code: str | None = None,
    retry_in: timedelta | None = None,
) -> bool:
    """Record a run's outcome and release the lease, only while the claim is
    still held. ``retry_in`` schedules the next automatic attempt. Commits."""
    values: dict[str, object] = {
        "status": to,
        "lease_expires_at": None,
        "run_after": None if retry_in is None else func.now() + retry_in,
    }
    if error_code is not None:
        values["last_error_code"] = error_code
    changed = session.execute(
        update(Job).where(*_held(claim.job_id, claim.attempt)).values(**values)
    ).rowcount
    session.commit()
    return changed == 1


def release(session: Session, claim: Claim) -> bool:
    """Hand a job back unfinished (the process is stopping). The attempt is not
    counted, and the job is due at once for the next worker. Commits."""
    attempts = Job.attempts - 1 if claim.counted else Job.attempts
    changed = session.execute(
        update(Job)
        .where(*_held(claim.job_id, claim.attempt))
        .values(
            status=JobStatus.pending,
            attempts=attempts,
            lease_expires_at=None,
            run_after=None,
        )
    ).rowcount
    session.commit()
    return changed == 1


def cancel(session: Session, job_id: uuid.UUID) -> bool:
    """Cancel a waiting or running job. A running job stops after its current
    step: its worker's next lease renewal fails. Commits."""
    changed = session.execute(
        update(Job)
        .where(Job.job_id == job_id, Job.status.in_(CANCELLABLE))
        .values(status=JobStatus.cancelled, lease_expires_at=None, run_after=None)
    ).rowcount
    session.commit()
    return changed == 1


def retry(session: Session, job_id: uuid.UUID, *, after_attempt: int) -> bool:
    """Queue a failed job once more (a manual retry). ``after_attempt`` is the
    attempt count the caller saw, so a repeated request cannot retry twice.
    Commits."""
    changed = session.execute(
        update(Job)
        .where(
            Job.job_id == job_id,
            Job.status == JobStatus.failed,
            Job.attempts == after_attempt,
        )
        .values(status=JobStatus.pending, run_after=None)
    ).rowcount
    session.commit()
    return changed == 1


def status_of(session: Session, job_id: uuid.UUID) -> JobStatus | None:
    return session.scalar(select(Job.status).where(Job.job_id == job_id))
