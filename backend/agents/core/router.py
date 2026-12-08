"""``EventRouter``: event-to-workflow routing and resumption (issue #17).

Clients never call agents directly (AGENTS.md): application code builds an
:class:`Event` and dispatches it here.

- Only registered ``(type, version)`` pairs are accepted (``UnknownEvent``).
- Each route names the producers allowed to emit it (``ProducerNotAllowed``),
  which keeps producer ownership at the routing boundary.
- Every event carries an idempotency key (P0-09 C2). It is namespaced by type
  and actor and stored on the S16 job, so a repeated event returns the existing
  run instead of starting a second one.
- A run is one LangGraph thread (``thread_id = job_id``) with a checkpoint after
  every step (``durability="sync"``, Q01 C1). A node that needs a human decision
  pauses the run (``paused_for_review``) and the review service resumes it.
- Failures mark the job ``failed`` and keep its checkpoints, so a later retry
  continues from the last completed step (P0-02 scenario 4). Only a safe code is
  logged.
"""

import logging
import os
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from agents.core import jobs
from agents.core.base import AgentFailed
from agents.core.context import WorkflowContext
from agents.core.state import InSyncState
from app.db.models import Job, JobStatus
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("insync.workflow")

TRACING_VARIABLES = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)


class UnknownEvent(LookupError):
    pass


class ProducerNotAllowed(PermissionError):
    pass


class WorkflowFailed(RuntimeError):
    def __init__(self, job_id: uuid.UUID, code: str):
        super().__init__(code)
        self.job_id = job_id
        self.code = code


class Event(BaseModel):
    """A domain event (P0-09 3.3: type, version, source, idempotency key, actor,
    payload). Payload schemas belong to the feature issues that register them."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: str = Field(pattern=r"^[a-z][a-z_]*(\.[a-z][a-z_]*)+$", max_length=100)
    version: int = Field(default=1, ge=1)
    source: str = Field(min_length=1, max_length=50)
    idempotency_key: str = Field(min_length=1, max_length=200)
    actor_id: uuid.UUID
    class_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class Route:
    workflow: str
    producers: frozenset[str]


@dataclass(frozen=True)
class RunResult:
    job_id: uuid.UUID
    status: JobStatus
    duplicate: bool = False
    review_id: uuid.UUID | None = None


def ensure_tracing_off() -> None:
    """LangSmith tracing would send workflow state (learner data) to an external
    service. It is off by default; refuse to run if someone switches it on."""
    for name in TRACING_VARIABLES:
        if os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}:
            raise RuntimeError(
                f"{name} is enabled; external tracing of learner data is not allowed"
            )


class EventRouter:
    def __init__(
        self, sessions: sessionmaker[Session], checkpointer: BaseCheckpointSaver
    ):
        ensure_tracing_off()
        self._sessions = sessions
        self._checkpointer = checkpointer
        self._workflows: dict[str, CompiledStateGraph] = {}
        self._routes: dict[tuple[str, int], Route] = {}

    # --- registration -------------------------------------------------------

    def add_workflow(self, name: str, graph: StateGraph) -> None:
        if name in self._workflows:
            raise ValueError(f"workflow {name!r} is already registered")
        self._workflows[name] = graph.compile(checkpointer=self._checkpointer)

    def route(
        self,
        event_type: str,
        *,
        workflow: str,
        producers: Iterable[str],
        version: int = 1,
    ) -> None:
        if workflow not in self._workflows:
            raise ValueError(f"unknown workflow {workflow!r}")
        if (event_type, version) in self._routes:
            raise ValueError(f"event {event_type} v{version} is already routed")
        self._routes[(event_type, version)] = Route(workflow, frozenset(producers))

    def registered_events(self) -> set[tuple[str, int]]:
        return set(self._routes)

    # --- dispatch -----------------------------------------------------------

    def dispatch(self, event: Event) -> RunResult:
        route = self._routes.get((event.type, event.version))
        if route is None:
            raise UnknownEvent(f"{event.type} v{event.version}")
        if event.source not in route.producers:
            raise ProducerNotAllowed(f"{event.source} may not emit {event.type}")
        key = jobs.job_key(event.type, event.actor_id, event.idempotency_key)
        with self._sessions() as session:
            job, created = jobs.create_or_get(session, kind=route.workflow, key=key)
        if not created:
            return RunResult(job.job_id, job.status, duplicate=True)
        initial: InSyncState = {
            "job_id": str(job.job_id),
            "workflow": route.workflow,
            "event": {
                "type": event.type,
                "version": event.version,
                "source": event.source,
                "actor_id": str(event.actor_id),
                "class_id": _str(event.class_id),
                "topic_id": _str(event.topic_id),
                "student_id": _str(event.student_id),
                "payload": event.payload,
            },
        }
        return self._run(job.job_id, route.workflow, initial, JobStatus.pending)

    def resume(self, job_id: uuid.UUID, value: dict[str, Any]) -> RunResult | None:
        """Continue a paused run with a recorded decision. Returns ``None`` when the
        run is not waiting for that review (already resumed, or another review)."""
        with self._sessions() as session:
            job = session.get(Job, job_id)
        if job is None or job.status is not JobStatus.paused_for_review:
            return None
        if str(self.pending_review_id(job.kind, job_id)) != value.get("review_id"):
            return None
        return self._run(
            job_id, job.kind, Command(resume=value), JobStatus.paused_for_review
        )

    def pending_review_id(self, workflow: str, job_id: uuid.UUID) -> uuid.UUID | None:
        snapshot = self._workflows[workflow].get_state(_config(job_id))
        for interrupt in snapshot.interrupts:
            value = interrupt.value
            if isinstance(value, dict) and "review_id" in value:
                return uuid.UUID(value["review_id"])
        return None

    def state_of(self, workflow: str, job_id: uuid.UUID) -> dict[str, Any]:
        return dict(self._workflows[workflow].get_state(_config(job_id)).values)

    # --- execution ----------------------------------------------------------

    def _run(
        self,
        job_id: uuid.UUID,
        workflow: str,
        graph_input: InSyncState | Command,
        expected: JobStatus,
    ) -> RunResult:
        with self._sessions() as session:
            if not jobs.transition(
                session,
                job_id,
                from_=(expected,),
                to=JobStatus.running,
                count_attempt=True,
            ):
                # Another process took this run first; report its current state.
                status = jobs.status_of(session, job_id) or JobStatus.running
                return RunResult(job_id, status, duplicate=True)
        graph = self._workflows[workflow]
        try:
            graph.invoke(
                graph_input,
                _config(job_id),
                context=WorkflowContext(sessions=self._sessions),
                durability="sync",
            )
        except Exception as error:
            code = error.code if isinstance(error, AgentFailed) else "workflow_error"
            with self._sessions() as session:
                jobs.transition(
                    session, job_id, from_=(JobStatus.running,), to=JobStatus.failed
                )
            logger.warning("workflow_failed job_id=%s code=%s", job_id, code)
            raise WorkflowFailed(job_id, code) from None
        review_id = self.pending_review_id(workflow, job_id)
        final = JobStatus.paused_for_review if review_id else JobStatus.completed
        with self._sessions() as session:
            jobs.transition(session, job_id, from_=(JobStatus.running,), to=final)
        logger.info("workflow_%s job_id=%s", final.value, job_id)
        return RunResult(job_id, final, review_id=review_id)


def _config(job_id: uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(job_id)}}


def _str(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)
