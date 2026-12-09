"""``EventRouter``: event-to-workflow routing and execution (#17, #19).

Clients never call agents directly (AGENTS.md): application code builds an
:class:`Event` and submits it here.

- Only registered ``(type, version)`` pairs are accepted (``UnknownEvent``).
- Each route names the producers allowed to emit it (``ProducerNotAllowed``),
  which keeps producer ownership at the routing boundary.
- Every event carries an idempotency key (P0-09 C2). It is namespaced by type
  and actor and stored on the job, so a repeated event returns the existing run
  instead of starting a second one.
- ``submit`` stores the job for the background worker (#19) and returns at once;
  ``dispatch`` runs it in the calling thread (scripts and tests).
- A run is one LangGraph thread (``thread_id = job_id``) with a checkpoint after
  every step (``durability="sync"``, Q01 C1). A node that needs a human decision
  pauses the run (``paused_for_review``) and the review service resumes it.

Execution (#19, P0-07 S7/S10 and the user decisions of 9 Dec 2026):

- The worker holds a lease while it runs a job and renews it in the background.
  Between steps it checks that it still holds the job: a cancelled job stops
  after its current step.
- A job continues from its last checkpoint: after a crash (expired lease), an
  automatic retry or a manual retry. Completed steps are not run again.
- A temporary failure (all models busy, database unreachable, worker stopped)
  is retried automatically: up to 3 attempts in total, 1 minute then 5 minutes
  apart. Any other failure, or the third, marks the job ``failed`` with its safe
  code; the requester or class teacher can then retry it by hand.
- Only safe codes are logged, never workflow state.
"""

import logging
import os
import threading
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from agents.core import jobs
from agents.core.base import AgentFailed
from agents.core.context import WorkflowContext
from agents.core.state import EventInfo, InSyncState
from app.db.models import Job, JobStatus
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("insync.workflow")

TRACING_VARIABLES = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)

# Failures that a later attempt may not repeat.
TEMPORARY_FAILURES = frozenset(
    {
        "model_unavailable",  # every eligible model busy or down (#18)
        "database_unavailable",
        "interrupted",  # the worker stopped mid-run (expired lease)
        "storage_unavailable",  # file storage did not answer (#27)
        "embedding_unavailable",  # the embedding model is busy or down (#28)
    }
)

# Called once a job has finally failed (no automatic retry left), with the job's
# event payload and the safe failure code. Workflows use it to record the
# failure on their own records, for example a material's status (#27).
FailureHook = Callable[[dict[str, Any], str], None]


@dataclass(frozen=True)
class RetryPolicy:
    """Automatic retries (user decision for #19, 9 Dec 2026): 3 attempts in
    total, waiting 1 minute, then 5 minutes. A manual retry after that runs the
    job once more without further automatic attempts."""

    max_attempts: int = 3
    delays: tuple[timedelta, ...] = (timedelta(minutes=1), timedelta(minutes=5))

    def delay_after(self, attempt: int, code: str) -> timedelta | None:
        """How long to wait before retrying, or ``None`` to fail the job."""
        if code not in TEMPORARY_FAILURES or attempt >= self.max_attempts:
            return None
        return self.delays[min(attempt, len(self.delays)) - 1]


# P0-07 S10: the lease outlives a worker only briefly. It is renewed every third
# of its length while the job runs.
DEFAULT_LEASE = timedelta(minutes=2)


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
    error_code: str | None = None


def ensure_tracing_off() -> None:
    """LangSmith tracing would send workflow state (learner data) to an external
    service. It is off by default; refuse to run if someone switches it on."""
    for name in TRACING_VARIABLES:
        if os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}:
            raise RuntimeError(
                f"{name} is enabled; external tracing of learner data is not allowed"
            )


class _LeaseKeeper:
    """Renews a claim's lease in a background thread while a step runs."""

    def __init__(
        self, sessions: sessionmaker[Session], claim: jobs.Claim, lease: timedelta
    ):
        self._sessions = sessions
        self._claim = claim
        self._lease = lease
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(
            target=self._loop, name=f"lease-{claim.job_id}", daemon=True
        )

    def __enter__(self) -> "_LeaseKeeper":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()

    def _loop(self) -> None:
        interval = self._lease.total_seconds() / 3
        while not self._stop.wait(interval):
            if not self.renew():
                return

    def renew(self) -> bool:
        """Renew now; ``False`` once the claim is lost (cancelled or taken)."""
        if self._lost.is_set():
            return False
        try:
            with self._sessions() as session:
                held = jobs.renew(session, self._claim, lease=self._lease)
        except OperationalError:
            # The database is briefly unreachable: keep running; the lease is
            # still valid until it expires.
            return True
        if not held:
            self._lost.set()
        return held

    @property
    def lost(self) -> bool:
        return self._lost.is_set()


class EventRouter:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        checkpointer: BaseCheckpointSaver,
        *,
        lease: timedelta = DEFAULT_LEASE,
        retry: RetryPolicy | None = None,
    ):
        ensure_tracing_off()
        self._sessions = sessions
        self._checkpointer = checkpointer
        self._workflows: dict[str, CompiledStateGraph] = {}
        self._routes: dict[tuple[str, int], Route] = {}
        self._failure_hooks: dict[str, FailureHook] = {}
        self.lease = lease
        self.retry = retry or RetryPolicy()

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

    def on_failure(self, workflow: str, hook: FailureHook) -> None:
        """Run ``hook`` when a job of ``workflow`` finally fails."""
        if workflow not in self._workflows:
            raise ValueError(f"unknown workflow {workflow!r}")
        self._failure_hooks[workflow] = hook

    def registered_events(self) -> set[tuple[str, int]]:
        return set(self._routes)

    def workflows(self) -> list[str]:
        return sorted(self._workflows)

    # --- submission ---------------------------------------------------------

    def submit(self, event: Event) -> RunResult:
        """Store a pending job for the background worker; returns at once.

        A repeated event (same type, actor and idempotency key) returns the
        existing job with ``duplicate=True``."""
        route = self._routes.get((event.type, event.version))
        if route is None:
            raise UnknownEvent(f"{event.type} v{event.version}")
        if event.source not in route.producers:
            raise ProducerNotAllowed(f"{event.source} may not emit {event.type}")
        info: EventInfo = {
            "type": event.type,
            "version": event.version,
            "source": event.source,
            "actor_id": str(event.actor_id),
            "class_id": _str(event.class_id),
            "topic_id": _str(event.topic_id),
            "student_id": _str(event.student_id),
            "payload": event.payload,
        }
        with self._sessions() as session:
            job, created = jobs.create_or_get(
                session,
                kind=route.workflow,
                key=jobs.job_key(event.type, event.actor_id, event.idempotency_key),
                requested_by=event.actor_id,
                class_id=event.class_id,
                payload=dict(info),
            )
        return RunResult(job.job_id, job.status, duplicate=not created)

    def dispatch(self, event: Event) -> RunResult:
        """Submit and run the job in the calling thread (scripts and tests).
        Application requests use :meth:`submit` and the background worker."""
        submitted = self.submit(event)
        if submitted.duplicate:
            return submitted
        with self._sessions() as session:
            claim = jobs.claim(
                session, submitted.job_id, from_=JobStatus.pending, lease=self.lease
            )
            if claim is None:
                # A worker took this job first; report its current state.
                status = jobs.status_of(session, submitted.job_id)
                return RunResult(submitted.job_id, status or JobStatus.running, True)
        return self.execute(claim)

    def resume(self, job_id: uuid.UUID, value: dict[str, Any]) -> RunResult | None:
        """Continue a paused run with a recorded decision. Returns ``None`` when the
        run is not waiting for that review (already resumed, cancelled, or another
        review)."""
        with self._sessions() as session:
            job = session.get(Job, job_id)
        if job is None or job.status is not JobStatus.paused_for_review:
            return None
        if str(self.pending_review_id(job.kind, job_id)) != value.get("review_id"):
            return None
        with self._sessions() as session:
            claim = jobs.claim(
                session,
                job_id,
                from_=JobStatus.paused_for_review,
                lease=self.lease,
                count_attempt=False,
            )
        if claim is None:
            return None
        return self.execute(claim, Command(resume=value))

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

    def execute(
        self,
        claim: jobs.Claim,
        graph_input: Command | None = None,
        *,
        stop: threading.Event | None = None,
    ) -> RunResult:
        """Run a claimed job until it completes, pauses, fails or loses its claim.

        Without ``graph_input`` the run starts from the job's event, or continues
        from its last checkpoint when it has one. When ``stop`` is set (the
        process is shutting down), the job is handed back after the current step
        and the next worker continues it; that is not counted as an attempt."""
        graph = self._workflows[claim.kind]
        config = _config(claim.job_id)
        if graph_input is None and not _has_checkpoint(graph, config):
            graph_input = self._initial_state(claim)  # type: ignore[assignment]
        context = WorkflowContext(sessions=self._sessions)
        stopped = False
        try:
            with _LeaseKeeper(self._sessions, claim, self.lease) as keeper:
                for _ in graph.stream(
                    graph_input,
                    config,
                    context=context,
                    durability="sync",
                    stream_mode="updates",
                ):
                    if not keeper.renew():
                        break  # cancelled, or another worker took over
                    if stop is not None and stop.is_set():
                        stopped = True
                        break
        except Exception as error:
            return self._failed(claim, _failure_code(error))
        if stopped:
            with self._sessions() as session:
                if jobs.release(session, claim):
                    logger.info("workflow_released job_id=%s", claim.job_id)
                    return RunResult(claim.job_id, JobStatus.pending)
        if keeper.lost:
            with self._sessions() as session:
                status = jobs.status_of(session, claim.job_id)
            logger.info("workflow_stopped job_id=%s status=%s", claim.job_id, status)
            return RunResult(claim.job_id, status or JobStatus.cancelled)
        review_id = self.pending_review_id(claim.kind, claim.job_id)
        final = JobStatus.paused_for_review if review_id else JobStatus.completed
        with self._sessions() as session:
            if not jobs.finish(session, claim, to=final):
                status = jobs.status_of(session, claim.job_id) or final
                return RunResult(claim.job_id, status)
        logger.info("workflow_%s job_id=%s", final.value, claim.job_id)
        return RunResult(claim.job_id, final, review_id=review_id)

    def fail_interrupted(self, claim: jobs.Claim) -> RunResult:
        """A job whose worker stopped too often: record it as failed."""
        return self._failed(claim, "interrupted")

    def _failed(self, claim: jobs.Claim, code: str) -> RunResult:
        delay = self.retry.delay_after(claim.attempt, code)
        status = JobStatus.failed if delay is None else JobStatus.pending
        with self._sessions() as session:
            recorded = jobs.finish(
                session, claim, to=status, error_code=code, retry_in=delay
            )
        if not recorded:  # cancelled meanwhile
            with self._sessions() as session:
                current = jobs.status_of(session, claim.job_id) or JobStatus.cancelled
            return RunResult(claim.job_id, current, error_code=code)
        if delay is not None:
            logger.warning(
                "workflow_retry_scheduled job_id=%s attempt=%s code=%s delay_s=%d",
                claim.job_id,
                claim.attempt,
                code,
                delay.total_seconds(),
            )
            return RunResult(claim.job_id, status, error_code=code)
        logger.warning(
            "workflow_failed job_id=%s attempt=%s code=%s",
            claim.job_id,
            claim.attempt,
            code,
        )
        hook = self._failure_hooks.get(claim.kind)
        if hook is not None:
            try:
                hook(claim.payload, code)
            except Exception as error:
                logger.warning(
                    "workflow_failure_hook_failed job_id=%s error=%s",
                    claim.job_id,
                    type(error).__name__,
                )
        raise WorkflowFailed(claim.job_id, code)

    def _initial_state(self, claim: jobs.Claim) -> InSyncState:
        return {
            "job_id": str(claim.job_id),
            "workflow": claim.kind,
            "event": claim.payload,  # type: ignore[typeddict-item]
        }


def _failure_code(error: Exception) -> str:
    if isinstance(error, AgentFailed):
        return error.code
    if isinstance(error, OperationalError):
        return "database_unavailable"
    return "workflow_error"


def _has_checkpoint(graph: CompiledStateGraph, config: dict[str, Any]) -> bool:
    return graph.get_state(config).created_at is not None


def _config(job_id: uuid.UUID) -> dict[str, Any]:
    return {"configurable": {"thread_id": str(job_id)}}


def _str(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)
