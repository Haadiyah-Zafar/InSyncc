"""Pausing a workflow for a human decision and resuming it (issue #17).

A review node records a ``workflow_review`` row, then pauses the run with a
LangGraph interrupt. The checkpoint is saved before the pause, so the pause
survives a restart (P0-02 scenario 2). An unanswered review simply waits; the
1-day teacher reminder (P0-02 section 9) belongs to the notification work.

:class:`ReviewService` records a decision and resumes the run:

- **Who may decide.** For ``teacher`` reviews, only the teacher who owns the
  review's class; for ``learner`` reviews (personal tutor board changes, P0-05
  PT1), only that learner. Anyone else is told the review does not exist,
  except a member of the class who can see it, who is refused.
- **Which decisions.** Each review kind has a fixed set: recommendations are
  Approve/Dismiss, group proposals Approve/Edit (AGENTS.md). Feature issues
  register the other kinds (quiz questions, board changes) with their approved
  decisions.
- **Duplicates.** The decision is stored with its idempotency key before the run
  resumes. Repeating the same decision with the same key changes nothing; a
  different decision afterwards is refused (``ReviewAlreadyDecided``).
- **Replay.** Resuming continues from the checkpoint taken at the pause: steps
  before the review are not run again (C1). If the process stops after the
  decision is stored but before the run resumes, ``resume_decided`` applies it.
- **Background (#19).** ``decide(..., run_now=False)`` only records the
  decision; the background worker resumes the run, so the request does not wait
  for the rest of the workflow. A cancelled job's review can no longer be
  decided (``ReviewClosed``).
"""

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agents.core.context import WorkflowContext
from agents.core.router import EventRouter, RunResult, WorkflowFailed
from agents.core.state import InSyncState, ReviewResult
from app.auth.access import ClassRelation, class_relation
from app.auth.dependencies import Principal
from app.db.models import Job, JobStatus, ReviewerRole, ReviewStatus, WorkflowReview
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

# Approved decision sets (AGENTS.md, teacher control). Others are added by the
# feature issues that own them, with their approved wording.
REVIEW_DECISIONS: dict[str, frozenset[str]] = {
    "recommendation": frozenset({"approve", "dismiss"}),
    "group_proposal": frozenset({"approve", "edit"}),
}


def register_review_kind(kind: str, decisions: Iterable[str]) -> None:
    decisions = frozenset(decisions)
    if not decisions:
        raise ValueError("a review kind needs at least one decision")
    existing = REVIEW_DECISIONS.get(kind)
    if existing is not None and existing != decisions:
        raise ValueError(f"review kind {kind!r} is already registered differently")
    REVIEW_DECISIONS[kind] = decisions


class ReviewNotFound(LookupError):
    pass


class ReviewForbidden(PermissionError):
    pass


class ReviewAlreadyDecided(RuntimeError):
    pass


class InvalidDecision(ValueError):
    pass


class ReviewClosed(RuntimeError):
    """The review's job was cancelled; nothing can resume it."""


Scope = Callable[[InSyncState], tuple[uuid.UUID | None, uuid.UUID | None]]


def class_teacher_scope(state: InSyncState) -> tuple[uuid.UUID | None, None]:
    class_id = state["event"]["class_id"]
    return (uuid.UUID(class_id) if class_id else None), None


def review_node(
    *,
    key: str,
    kind: str,
    reviewer_role: ReviewerRole,
    scope: Scope = class_teacher_scope,
) -> Callable[[InSyncState, Runtime[WorkflowContext]], dict[str, Any]]:
    """A graph node that waits for a human decision, then records it in state
    under ``reviews[key]``. Later nodes read it to choose the approved action."""
    if kind not in REVIEW_DECISIONS:
        raise ValueError(f"unregistered review kind {kind!r}")

    def wait_for_review(
        state: InSyncState, runtime: Runtime[WorkflowContext]
    ) -> dict[str, Any]:
        if key in state.get("reviews", {}):
            return {}
        class_id, learner_id = scope(state)
        job_id = uuid.UUID(state["job_id"])
        with runtime.context.sessions() as session:
            review_id = _ensure_review(
                session, job_id, key, kind, reviewer_role, class_id, learner_id
            )
        # Only identifiers go into the interrupt (and so the checkpoint).
        answer = interrupt({"review_id": str(review_id), "kind": kind})
        if not isinstance(answer, dict) or answer.get("review_id") != str(review_id):
            raise RuntimeError("resume value does not match the pending review")
        result: ReviewResult = {
            "review_id": str(review_id),
            "kind": kind,
            "decision": answer["decision"],
            "payload": answer.get("payload"),
        }
        return {"reviews": {key: result}}

    wait_for_review.__name__ = f"review_{key}"
    return wait_for_review


def _ensure_review(
    session: Session,
    job_id: uuid.UUID,
    key: str,
    kind: str,
    role: ReviewerRole,
    class_id: uuid.UUID | None,
    learner_id: uuid.UUID | None,
) -> uuid.UUID:
    # The node runs again when the run resumes, so this must be idempotent.
    session.execute(
        insert(WorkflowReview)
        .values(
            job_id=job_id,
            review_key=key,
            kind=kind,
            reviewer_role=role,
            class_id=class_id,
            learner_id=learner_id,
            status=ReviewStatus.pending,
        )
        .on_conflict_do_nothing(constraint="uq_workflow_review_job_id")
    )
    session.commit()
    return session.scalars(
        select(WorkflowReview.review_id).where(
            WorkflowReview.job_id == job_id, WorkflowReview.review_key == key
        )
    ).one()


@dataclass(frozen=True)
class DecisionResult:
    review_id: uuid.UUID
    job_id: uuid.UUID
    duplicate: bool
    run: RunResult | None  # None when nothing was resumed by this call


class ReviewService:
    def __init__(self, sessions: sessionmaker[Session], router: EventRouter):
        self._sessions = sessions
        self._router = router

    def decide(
        self,
        review_id: uuid.UUID,
        *,
        actor: Principal,
        decision: str,
        decision_key: str,
        payload: dict[str, Any] | None = None,
        run_now: bool = True,
    ) -> DecisionResult:
        """Record a decision, then resume the run in this thread (``run_now``) or
        leave it to the background worker."""
        with self._sessions() as session:
            review = session.get(WorkflowReview, review_id, with_for_update=True)
            if review is None:
                raise ReviewNotFound(str(review_id))
            self._authorize(session, review, actor)
            if review.status is ReviewStatus.decided:
                if review.decision_key == decision_key and review.decision == decision:
                    job_id, value = review.job_id, _resume_value(review)
                    session.commit()
                    # The first call may have stopped before resuming the run.
                    run = self._router.resume(job_id, value) if run_now else None
                    return DecisionResult(review_id, job_id, True, run)
                raise ReviewAlreadyDecided(str(review_id))
            job_status = session.scalar(
                select(Job.status).where(Job.job_id == review.job_id)
            )
            if job_status is JobStatus.cancelled:
                raise ReviewClosed(str(review_id))
            if decision not in REVIEW_DECISIONS.get(review.kind, frozenset()):
                raise InvalidDecision(decision)
            review.status = ReviewStatus.decided
            review.decision = decision
            review.decision_payload = payload
            review.decision_key = decision_key
            review.decided_by = actor.user_id
            review.decided_at = datetime.now(UTC)
            job_id, value = review.job_id, _resume_value(review)
            session.commit()
        run = self._router.resume(job_id, value) if run_now else None
        return DecisionResult(review_id, job_id, False, run)

    def resume_decided(self) -> list[RunResult]:
        """Resume every paused run whose decision is recorded: decisions left to
        the worker (``run_now=False``) and those interrupted by a crash. Called by
        the background worker. A failed run is recorded on its job and does not
        stop the others."""
        with self._sessions() as session:
            rows = session.scalars(
                select(WorkflowReview)
                .join(Job, Job.job_id == WorkflowReview.job_id)
                .where(
                    WorkflowReview.status == ReviewStatus.decided,
                    Job.status == JobStatus.paused_for_review,
                )
            ).all()
            pending = [(row.job_id, _resume_value(row)) for row in rows]
        results = []
        for job_id, value in pending:
            try:
                result = self._router.resume(job_id, value)
            except WorkflowFailed as failed:
                result = RunResult(job_id, JobStatus.failed, error_code=failed.code)
            if result is not None:
                results.append(result)
        return results

    @staticmethod
    def _authorize(session: Session, review: WorkflowReview, actor: Principal) -> None:
        if review.reviewer_role is ReviewerRole.learner:
            if review.learner_id != actor.user_id:
                raise ReviewNotFound(str(review.review_id))
            return
        assert review.class_id is not None  # enforced by a check constraint
        relation = class_relation(session, actor, review.class_id)
        if relation is ClassRelation.TEACHER:
            return
        if relation is ClassRelation.NONE:
            raise ReviewNotFound(str(review.review_id))
        raise ReviewForbidden(str(review.review_id))


def _resume_value(review: WorkflowReview) -> dict[str, Any]:
    return {
        "review_id": str(review.review_id),
        "decision": review.decision,
        "payload": review.decision_payload,
    }
