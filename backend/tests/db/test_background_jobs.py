"""Background execution and recovery (issue #19).

Test workflows only (``workflowsupport``), against the local Supabase Postgres.
Node runs are logged in a test-only table, so each test can prove which steps ran
and how often. The restart test kills a worker running in another process.
"""

import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from agents.core import jobs
from agents.core.review import ReviewClosed
from agents.core.router import TEMPORARY_FAILURES, Event, RetryPolicy
from app.auth.dependencies import Principal
from app.db.models import JobStatus, UserRole
from dbsupport import World
from sqlalchemy import URL, Engine, text
from sqlalchemy.orm import Session
from workflowsupport import (
    gate,
    recommend_event,
    run_counts,
    running_router,
    worker_for,
)

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("quiet_queue")]

TESTS_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = TESTS_DIR.parent

FAST_RETRIES = RetryPolicy()  # the approved policy; tests move run_after forward


def event(world: World, type_: str, **payload) -> Event:
    return Event(
        type=type_,
        source="api",
        idempotency_key=f"test-{uuid.uuid4()}",
        actor_id=world.teacher_a,
        class_id=world.class_a,
        payload=payload,
    )


def job_row(engine: Engine, job_id: uuid.UUID):
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT status::text AS status, attempts, last_error_code, "
                "run_after, lease_expires_at, run_after - now() AS wait, "
                "requested_by, class_id FROM public.job WHERE job_id = :j"
            ),
            {"j": job_id},
        ).one()


def make_due(engine: Engine, job_id: uuid.UUID) -> None:
    """Skip the retry wait (the delays themselves are checked separately)."""
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE public.job SET run_after = now() WHERE job_id = :j"),
            {"j": job_id},
        )


def wait_for(condition, timeout_s: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached in time")
        time.sleep(0.05)


def started(engine: Engine, job_id: uuid.UUID, times: int = 1):
    return lambda: run_counts(engine, job_id).get("test_started", 0) >= times


def in_thread(func):
    result: dict[str, object] = {}

    def target():
        result["value"] = func()

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread, result


# --- Submission and the worker ---------------------------------------------


def test_submit_returns_at_once_and_the_worker_runs_the_job(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        name = f"gate-{uuid.uuid4()}"
        submitted = router.submit(event(committed_world, "test.slow", gate=name))
        assert submitted.status is JobStatus.pending and not submitted.duplicate
        row = job_row(engine, submitted.job_id)
        assert (row.requested_by, row.class_id) == (
            committed_world.teacher_a,
            committed_world.class_a,
        )
        assert run_counts(engine, submitted.job_id) == {}  # nothing ran yet

        thread, result = in_thread(worker.run_once)
        wait_for(started(engine, submitted.job_id))
        # While the slow step runs, the job reports "running" and other work
        # proceeds: a second job is accepted at once.
        assert job_row(engine, submitted.job_id).status == "running"
        other = router.submit(event(committed_world, "test.slow", gate=name))
        assert other.status is JobStatus.pending
        gate(name).set()
        thread.join(20)

        assert result["value"].status is JobStatus.completed
        assert job_row(engine, submitted.job_id).status == "completed"
        assert run_counts(engine, submitted.job_id) == {
            "test_prepare": 1,
            "test_started": 1,
            "test_finished": 1,
            "test_last": 1,
        }
        assert worker.run_once().status is JobStatus.completed  # the second job


def test_a_repeated_event_does_not_create_a_second_job(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        first_event = event(committed_world, "test.flaky", fail_times=0)
        first = router.submit(first_event)
        again = router.submit(first_event)
        assert again.job_id == first.job_id and again.duplicate
        assert worker.run_once().status is JobStatus.completed
        assert worker.run_once() is None
        late = router.submit(first_event)  # delivered again after completion
        assert late.duplicate and late.status is JobStatus.completed
        assert worker.run_once() is None
        assert run_counts(engine, first.job_id)["test_prepare"] == 1


def test_two_workers_never_run_the_same_job(
    test_database_url: URL, committed_world: World
):
    lease = timedelta(seconds=1)
    with (
        running_router(test_database_url, lease=lease) as (router_a, reviews_a, eng_a),
        running_router(test_database_url, lease=lease) as (router_b, reviews_b, eng_b),
    ):
        worker_a = worker_for(router_a, reviews_a, eng_a)
        worker_b = worker_for(router_b, reviews_b, eng_b)
        name = f"gate-{uuid.uuid4()}"
        job_id = router_a.submit(event(committed_world, "test.slow", gate=name)).job_id

        racers = [in_thread(worker_a.run_once), in_thread(worker_b.run_once)]
        wait_for(started(eng_a, job_id))
        # Longer than the lease: the running worker keeps renewing it, so the
        # other worker still finds nothing to claim.
        time.sleep(1.5)
        assert worker_b.run_once() is None
        gate(name).set()
        for thread, _ in racers:
            thread.join(20)

        outcomes = sorted(
            (result["value"] is None, getattr(result["value"], "status", None))
            for _, result in racers
        )
        assert outcomes == [(False, JobStatus.completed), (True, None)]
        assert run_counts(eng_a, job_id)["test_started"] == 1
        assert job_row(eng_a, job_id).attempts == 1


# --- Recovery ----------------------------------------------------------------


def test_a_job_continues_after_its_worker_process_is_killed(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url, lease=timedelta(seconds=2)) as (
        router,
        reviews,
        engine,
    ):
        job_id = router.submit(
            event(committed_world, "test.slow", gate="hang_once")
        ).job_id
        env = {
            **os.environ,
            "INSYNC_WORKFLOW_TEST_URL": test_database_url.render_as_string(
                hide_password=False
            ),
            "PYTHONPATH": os.pathsep.join([str(BACKEND_DIR), str(TESTS_DIR)]),
        }
        process = subprocess.Popen(
            [sys.executable, str(TESTS_DIR / "workflowsupport.py"), "work", "2"],
            cwd=BACKEND_DIR,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            wait_for(
                lambda: started(engine, job_id)() or process.poll() is not None,
                timeout_s=60,
            )
            assert process.poll() is None, process.stderr.read()[-2000:]
        finally:
            process.kill()
            process.wait(10)
            process.stderr.close()
        assert job_row(engine, job_id).status == "running"

        worker = worker_for(router, reviews, engine)
        assert worker.run_once() is None  # the dead worker's lease is still valid
        wait_for(lambda: worker.run_once() is not None, timeout_s=10)

        row = job_row(engine, job_id)
        assert (row.status, row.attempts) == ("completed", 2)
        # Continued from the checkpoint: the completed step did not run again;
        # only the interrupted step ran a second time.
        assert run_counts(engine, job_id) == {
            "test_prepare": 1,
            "test_started": 2,
            "test_finished": 1,
            "test_last": 1,
        }


def test_a_stopping_worker_hands_its_job_back(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        name = f"gate-{uuid.uuid4()}"
        job_id = router.submit(event(committed_world, "test.slow", gate=name)).job_id
        thread, result = in_thread(worker.run_once)
        wait_for(started(engine, job_id))
        worker.stop()  # the process is shutting down
        gate(name).set()
        thread.join(20)

        assert result["value"].status is JobStatus.pending
        row = job_row(engine, job_id)
        assert (row.status, row.attempts, row.lease_expires_at) == ("pending", 0, None)

        # The next worker continues after the completed step.
        assert worker_for(router, reviews, engine).run_once().status is (
            JobStatus.completed
        )
        assert run_counts(engine, job_id) == {
            "test_prepare": 1,
            "test_started": 1,
            "test_finished": 1,
            "test_last": 1,
        }


def test_a_job_that_keeps_stopping_its_worker_is_failed(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        job_id = router.submit(
            event(committed_world, "test.flaky", fail_times=0)
        ).job_id
        # Three workers claimed it and stopped without a trace (expired leases).
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE public.job SET status = 'running', attempts = 3, "
                    "lease_expires_at = now() - interval '1 second' WHERE job_id = :j"
                ),
                {"j": job_id},
            )
        result = worker_for(router, reviews, engine).run_once()
        assert (result.status, result.error_code) == (JobStatus.failed, "interrupted")
        row = job_row(engine, job_id)
        assert (row.status, row.attempts, row.last_error_code) == (
            "failed",
            4,
            "interrupted",
        )
        assert run_counts(engine, job_id) == {}  # not run a fourth time


# --- Retries -----------------------------------------------------------------


def test_retry_policy_matches_the_decision():
    policy = RetryPolicy()
    assert policy.max_attempts == 3
    assert policy.delay_after(1, "model_unavailable") == timedelta(minutes=1)
    assert policy.delay_after(2, "model_unavailable") == timedelta(minutes=5)
    assert policy.delay_after(3, "model_unavailable") is None
    assert policy.delay_after(4, "model_unavailable") is None  # after a manual retry
    for code in ("agent_error", "invalid_output", "model_unverified", "workflow_error"):
        assert code not in TEMPORARY_FAILURES
        assert policy.delay_after(1, code) is None


def test_a_temporary_failure_is_retried_after_a_wait(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url, retry=FAST_RETRIES) as (
        router,
        reviews,
        engine,
    ):
        worker = worker_for(router, reviews, engine)
        job_id = router.submit(
            event(committed_world, "test.flaky", fail_times=1)
        ).job_id
        first = worker.run_once()
        assert (first.status, first.error_code) == (
            JobStatus.pending,
            "model_unavailable",
        )
        row = job_row(engine, job_id)
        assert (row.status, row.attempts, row.last_error_code) == (
            "pending",
            1,
            "model_unavailable",
        )
        assert timedelta(seconds=50) < row.wait <= timedelta(minutes=1)
        assert worker.run_once() is None  # not due yet

        make_due(engine, job_id)
        assert worker.run_once().status is JobStatus.completed
        assert job_row(engine, job_id).attempts == 2
        # The step before the failure ran once; only the failed step was retried.
        assert run_counts(engine, job_id) == {"test_prepare": 1, "test_flaky_try": 2}


def test_exhausted_job_fails_then_a_manual_retry_runs_it_once_more(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        job_id = router.submit(
            event(committed_world, "test.flaky", fail_times=3)
        ).job_id
        waits = []
        for _ in range(2):
            assert worker.run_once().status is JobStatus.pending
            waits.append(job_row(engine, job_id).wait)
            make_due(engine, job_id)
        third = worker.run_once()
        assert (third.status, third.error_code) == (
            JobStatus.failed,
            "model_unavailable",
        )
        assert timedelta(seconds=50) < waits[0] <= timedelta(minutes=1)
        assert timedelta(minutes=4) < waits[1] <= timedelta(minutes=5)

        # Exhausted: failed with its code and kept for diagnosis and retry.
        row = job_row(engine, job_id)
        assert (row.status, row.attempts, row.last_error_code, row.run_after) == (
            "failed",
            3,
            "model_unavailable",
            None,
        )
        assert worker.run_once() is None
        assert router.state_of("test_flaky", job_id)["outputs"]["test_prepare"]

        with Session(engine) as session:
            assert jobs.retry(session, job_id, after_attempt=3)
            assert not jobs.retry(session, job_id, after_attempt=3)  # repeated
        assert worker.run_once().status is JobStatus.completed
        row = job_row(engine, job_id)
        assert (row.status, row.attempts) == ("completed", 4)
        assert run_counts(engine, job_id) == {"test_prepare": 1, "test_flaky_try": 4}


def test_a_permanent_failure_is_not_retried(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        job_id = router.submit(event(committed_world, "test.broken")).job_id
        result = worker.run_once()
        assert (result.status, result.error_code) == (JobStatus.failed, "agent_error")
        row = job_row(engine, job_id)
        assert (row.status, row.attempts, row.last_error_code, row.run_after) == (
            "failed",
            1,
            "agent_error",
            None,
        )


# --- Cancellation ------------------------------------------------------------


def test_a_cancelled_pending_job_never_runs(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        job_id = router.submit(
            event(committed_world, "test.flaky", fail_times=0)
        ).job_id
        with Session(engine) as session:
            assert jobs.cancel(session, job_id)
            assert not jobs.cancel(session, job_id)  # already cancelled
        assert worker_for(router, reviews, engine).run_once() is None
        assert run_counts(engine, job_id) == {}
        assert job_row(engine, job_id).status == "cancelled"


def test_a_running_job_stops_after_its_current_step_when_cancelled(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        worker = worker_for(router, reviews, engine)
        name = f"gate-{uuid.uuid4()}"
        job_id = router.submit(event(committed_world, "test.slow", gate=name)).job_id
        thread, result = in_thread(worker.run_once)
        wait_for(started(engine, job_id))
        with Session(engine) as session:
            assert jobs.cancel(session, job_id)
        gate(name).set()
        thread.join(20)

        assert result["value"].status is JobStatus.cancelled
        row = job_row(engine, job_id)
        assert (row.status, row.lease_expires_at) == ("cancelled", None)
        # The current step finished; the next one never started.
        assert run_counts(engine, job_id) == {
            "test_prepare": 1,
            "test_started": 1,
            "test_finished": 1,
        }
        assert worker.run_once() is None


def test_a_cancelled_review_cannot_be_decided(runtime, committed_world: World):
    router, reviews, engine = runtime
    result = router.dispatch(
        recommend_event(committed_world.teacher_a, committed_world.class_a, "k")
    )
    assert result.status is JobStatus.paused_for_review
    with Session(engine) as session:
        assert jobs.cancel(session, result.job_id)
    teacher = Principal(
        committed_world.teacher_a, UserRole.teacher, "Synthetic", "t@example.test", 0
    )
    with pytest.raises(ReviewClosed):
        reviews.decide(
            result.review_id, actor=teacher, decision="approve", decision_key="d"
        )
    assert reviews.resume_decided() == []
    assert run_counts(engine, result.job_id) == {"test_prepare": 1}


def test_finished_jobs_cannot_be_cancelled(
    test_database_url: URL, committed_world: World
):
    with running_router(test_database_url) as (router, reviews, engine):
        job_id = router.submit(
            event(committed_world, "test.flaky", fail_times=0)
        ).job_id
        worker_for(router, reviews, engine).run_once()
        with Session(engine) as session:
            assert not jobs.cancel(session, job_id)
        assert job_row(engine, job_id).status == "completed"


# --- Reviews resumed by the worker -------------------------------------------


def test_the_worker_resumes_a_decision_recorded_without_running(
    runtime, committed_world: World
):
    router, reviews, engine = runtime
    paused = router.dispatch(
        recommend_event(committed_world.teacher_a, committed_world.class_a, "k")
    )
    teacher = Principal(
        committed_world.teacher_a, UserRole.teacher, "Synthetic", "t@example.test", 0
    )
    decided = reviews.decide(
        paused.review_id,
        actor=teacher,
        decision="approve",
        decision_key="d",
        run_now=False,
    )
    assert decided.run is None  # the request did not wait for the workflow
    assert job_row(engine, paused.job_id).status == "paused_for_review"

    worker_for(router, reviews, engine).run_once()
    assert job_row(engine, paused.job_id).status == "completed"
    assert router.state_of("test_review", paused.job_id)["outputs"]["test_apply"] == {
        "applied": True,
        "decision": "approve",
    }
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1, "test_apply": 1}
