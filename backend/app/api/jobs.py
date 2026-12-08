"""Background job status, cancellation and manual retry (issue #19).

User decisions of 9 Dec 2026: a job is visible to its requester and to the
teacher of its class; either may cancel a waiting or running job, or retry a
failed one. Anyone else is told the job does not exist (404), as for classes
(#21). Responses never include the job's input, its idempotency key or any
workflow state: only its status, attempts and the safe code of its latest
failure.

Every change needs an ``Idempotency-Key`` header (P0-09 C2). Both changes are
also safe to repeat by construction: cancelling a cancelled job changes nothing,
and a retry names the attempt count it saw, so a repeated request cannot start a
second run.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from agents.core import jobs
from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.access import ClassRelation, class_relation
from app.auth.dependencies import CurrentUser, Principal
from app.db.models import Job, JobStatus
from app.db.session import get_db_session
from app.errors import AppError

router = APIRouter(prefix="/jobs", tags=["jobs"])

DbSession = Annotated[Session, Depends(get_db_session)]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
]


class JobStatusResponse(BaseModel):
    job_id: UUID
    kind: str
    status: JobStatus
    attempts: int
    last_error_code: str | None
    next_attempt_at: datetime | None  # when an automatic retry is due
    created_at: datetime


class RetryRequest(BaseModel):
    # The attempt count shown with the failed status; a repeated request then
    # finds a different count and does nothing.
    attempts: int = Field(ge=0)


def _not_found() -> AppError:
    return AppError(404, "job_not_found", "This job was not found.")


def _visible_job(db: Session, user: Principal, job_id: UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise _not_found()
    if job.requested_by == user.user_id:
        return job
    if (
        job.class_id is not None
        and class_relation(db, user, job.class_id) is ClassRelation.TEACHER
    ):
        return job
    raise _not_found()


def _response(job: Job, response: Response) -> JobStatusResponse:
    response.headers["Cache-Control"] = "no-store"
    return JobStatusResponse(
        job_id=job.job_id,
        kind=job.kind,
        status=job.status,
        attempts=job.attempts,
        last_error_code=job.last_error_code,
        next_attempt_at=job.run_after if job.status is JobStatus.pending else None,
        created_at=job.created_at,
    )


@router.get("/{job_id}", response_model=JobStatusResponse)
def job_status(
    job_id: UUID, user: CurrentUser, db: DbSession, response: Response
) -> JobStatusResponse:
    return _response(_visible_job(db, user, job_id), response)


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
def cancel_job(
    job_id: UUID,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> JobStatusResponse:
    job = _visible_job(db, user, job_id)
    if job.status is not JobStatus.cancelled and not jobs.cancel(db, job_id):
        db.refresh(job)
        if job.status is not JobStatus.cancelled:
            raise AppError(409, "job_not_cancellable", "This job has already finished.")
    db.refresh(job)
    return _response(job, response)


@router.post("/{job_id}/retry", response_model=JobStatusResponse)
def retry_job(
    job_id: UUID,
    body: RetryRequest,
    user: CurrentUser,
    db: DbSession,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> JobStatusResponse:
    job = _visible_job(db, user, job_id)
    retried = jobs.retry(db, job_id, after_attempt=body.attempts)
    db.refresh(job)
    repeated = job.attempts > body.attempts or (
        job.attempts == body.attempts and job.status is JobStatus.pending
    )
    if not retried and not repeated:
        raise AppError(409, "job_not_retryable", "Only a failed job can be retried.")
    return _response(job, response)
