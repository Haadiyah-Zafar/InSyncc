"""The background worker inside the backend (#19, P0-07 S7 and S10).

One worker thread polls the ``job`` table. Each round it:

1. resumes paused runs whose review decision is recorded but not yet applied
   (decisions left to the worker, or interrupted by a crash);
2. claims the oldest due job with ``FOR UPDATE SKIP LOCKED``: a pending job, a
   retry whose wait is over, or a running job whose worker stopped (expired
   lease);
3. runs it to completion, a review pause, a failure or a cancellation.

There is no other queue: the job table is the queue (S7). Requests submit jobs
and return at once, so a slow job never blocks them. A job whose worker stopped
more often than the retry policy allows is failed with ``interrupted`` instead
of being run again.

:func:`workflow_runtime` builds everything for the application: a pooled
checkpoint saver, the router with the registered workflows, the review service
and the worker. Without registered workflows it opens no connections.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from agents.core import jobs
from agents.core.checkpoint import connection_kwargs, libpq_conninfo, saver
from agents.core.review import ReviewService
from agents.core.router import EventRouter, RunResult, WorkflowFailed
from app.db.models import JobStatus
from psycopg_pool import ConnectionPool
from sqlalchemy import URL
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("insync.worker")

DEFAULT_POLL_INTERVAL_S = 1.0


class JobWorker:
    def __init__(
        self,
        router: EventRouter,
        reviews: ReviewService,
        sessions: sessionmaker[Session],
        *,
        poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    ):
        self._router = router
        self._reviews = reviews
        self._sessions = sessions
        self._poll_interval_s = poll_interval_s
        self._stop = threading.Event()

    def run_once(self) -> RunResult | None:
        """One polling round. Returns the claimed job's result, or ``None`` when
        no job was due."""
        self._reviews.resume_decided()
        with self._sessions() as session:
            claim = jobs.claim_next(
                session, kinds=self._router.workflows(), lease=self._router.lease
            )
        if claim is None:
            return None
        logger.info(
            "job_claimed job_id=%s kind=%s attempt=%s recovered=%s",
            claim.job_id,
            claim.kind,
            claim.attempt,
            claim.recovered,
        )
        try:
            if claim.recovered and claim.attempt > self._router.retry.max_attempts:
                return self._router.fail_interrupted(claim)
            return self._router.execute(claim, stop=self._stop)
        except WorkflowFailed as failed:
            return RunResult(claim.job_id, JobStatus.failed, error_code=failed.code)

    def run_forever(self) -> None:
        """Poll until :meth:`stop`. Errors are logged by type only and the loop
        continues; an unfinished job is picked up again when its lease expires."""
        logger.info("worker_started")
        while not self._stop.is_set():
            try:
                worked = self.run_once() is not None
            except Exception as error:
                logger.warning("worker_round_failed error=%s", type(error).__name__)
                worked = False
            if not worked:
                self._stop.wait(self._poll_interval_s)
        logger.info("worker_stopped")

    def stop(self) -> None:
        """Stop after the current step; a job still running is handed back."""
        self._stop.set()


@dataclass(frozen=True)
class WorkflowRuntime:
    router: EventRouter
    reviews: ReviewService
    worker: JobWorker


Register = Callable[[EventRouter], None]


@contextmanager
def workflow_runtime(
    url: URL,
    sessions: sessionmaker[Session],
    register: Register,
    *,
    pool_size: int = 4,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
) -> Iterator[WorkflowRuntime | None]:
    """The application's workflow runtime, or ``None`` when no workflow is
    registered (no database connections are opened then)."""
    pool = ConnectionPool(
        libpq_conninfo(url),
        min_size=1,
        max_size=pool_size,
        kwargs=connection_kwargs(),
        open=False,
    )
    router = EventRouter(sessions, saver(pool))
    register(router)
    if not router.workflows():
        yield None
        return
    pool.open()
    try:
        reviews = ReviewService(sessions, router)
        worker = JobWorker(router, reviews, sessions, poll_interval_s=poll_interval_s)
        yield WorkflowRuntime(router, reviews, worker)
    finally:
        pool.close()
