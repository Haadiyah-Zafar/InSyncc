"""Workflow routing, checkpoints and review pause/resume (issue #17).

Infrastructure only: the nodes are test agents, not the five InSync agents.
Each runtime here is built from scratch (own engine, sessions and checkpoint
connection), and the restart test runs the first half in another process.
"""

import logging
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from agents.core.checkpoint import CHECKPOINT_SCHEMA
from agents.core.review import (
    InvalidDecision,
    ReviewAlreadyDecided,
    ReviewForbidden,
    ReviewNotFound,
)
from agents.core.router import (
    Event,
    ProducerNotAllowed,
    UnknownEvent,
    WorkflowFailed,
    ensure_tracing_off,
)
from app.auth.dependencies import Principal
from app.db.models import JobStatus, UserRole
from dbsupport import World, insert_world
from langgraph.checkpoint.postgres.base import MIGRATIONS
from pydantic import ValidationError
from sqlalchemy import URL, Engine, text
from workflowsupport import (
    BOARD_KIND,
    SUPPORT_SQL,
    recommend_event,
    run_counts,
    running_router,
)

pytestmark = pytest.mark.db

TESTS_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = TESTS_DIR.parent


@pytest.fixture(scope="session")
def support(migrated_engine: Engine) -> Engine:
    with migrated_engine.begin() as connection:
        for statement in SUPPORT_SQL.split(";"):
            if statement.strip():
                connection.execute(text(statement))
    return migrated_engine


@pytest.fixture
def committed_world(support: Engine) -> World:
    # Workflows commit in their own transactions, so their world must be
    # committed too. IDs are random, so worlds never collide.
    with support.begin() as connection:
        return insert_world(connection)


@pytest.fixture
def runtime(test_database_url: URL, support: Engine):
    with running_router(test_database_url) as parts:
        yield parts


def principal(user_id: uuid.UUID, role: UserRole = UserRole.teacher) -> Principal:
    return Principal(user_id, role, "Synthetic", "x@example.test", 0)


def key() -> str:
    return f"test-{uuid.uuid4()}"


def review_row(engine: Engine, review_id: uuid.UUID):
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT status, decision, decided_by, class_id, kind "
                "FROM public.workflow_review WHERE review_id = :r"
            ),
            {"r": review_id},
        ).one()


# --- Routing ----------------------------------------------------------------


def test_only_registered_events_are_routed(runtime, committed_world: World):
    router, _, _ = runtime
    assert ("test.recommend", 1) in router.registered_events()
    event = recommend_event(committed_world.teacher_a, committed_world.class_a, key())
    with pytest.raises(UnknownEvent):
        router.dispatch(event.model_copy(update={"type": "test.unknown"}))
    with pytest.raises(UnknownEvent):
        router.dispatch(event.model_copy(update={"version": 2}))


def test_only_the_owning_producer_may_emit_an_event(runtime, committed_world: World):
    router, _, engine = runtime
    event = recommend_event(
        committed_world.teacher_a, committed_world.class_a, key(), source="test_apply"
    )
    count = "SELECT count(*) FROM public.job"
    with engine.connect() as connection:
        before = connection.execute(text(count)).scalar_one()
    with pytest.raises(ProducerNotAllowed):
        router.dispatch(event)
    with engine.connect() as connection:
        assert connection.execute(text(count)).scalar_one() == before  # no run started


def test_events_are_validated():
    with pytest.raises(ValidationError):
        Event(
            type="NotDotted", source="api", idempotency_key="k", actor_id=uuid.uuid4()
        )
    with pytest.raises(ValidationError):
        Event(type="a.b", source="api", idempotency_key="", actor_id=uuid.uuid4())
    with pytest.raises(ValidationError):
        Event(
            type="a.b",
            source="api",
            idempotency_key="k",
            actor_id=uuid.uuid4(),
            hidden_answer="x",  # unknown fields are rejected
        )


def test_evidence_from_two_producers_is_merged_by_source(runtime, committed_world):
    router, _, _ = runtime
    result = router.dispatch(
        Event(
            type="test.evidence",
            source="api",
            idempotency_key=key(),
            actor_id=committed_world.teacher_a,
        )
    )
    assert result.status is JobStatus.completed
    state = router.state_of("test_evidence", result.job_id)
    # Same key from two sources: both kept. A repeat from one source: first wins.
    assert [(e["source"], e["data"]["n"]) for e in state["evidence"]] == [
        ("test_prepare", 1),
        ("test_other", 2),
    ]
    assert set(state["outputs"]) == {"test_prepare", "test_other"}


# --- Review pause and resume ---------------------------------------------------


def test_run_pauses_for_the_teacher_and_resumes_on_approval(
    runtime, committed_world: World
):
    router, reviews, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    assert paused.status is JobStatus.paused_for_review
    assert paused.review_id is not None
    row = review_row(engine, paused.review_id)
    assert (row.status, row.class_id, row.kind) == (
        "pending",
        w.class_a,
        "recommendation",
    )
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1}

    done = reviews.decide(
        paused.review_id,
        actor=principal(w.teacher_a),
        decision="approve",
        decision_key=key(),
    )
    assert done.run is not None and done.run.status is JobStatus.completed
    state = router.state_of("test_review", paused.job_id)
    assert state["outputs"]["test_apply"] == {"applied": True, "decision": "approve"}
    assert state["reviews"]["teacher"]["decision"] == "approve"
    # The step before the review did not run again on resume (C1 replay).
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1, "test_apply": 1}
    row = review_row(engine, paused.review_id)
    assert (row.status, row.decision, row.decided_by) == (
        "decided",
        "approve",
        w.teacher_a,
    )


def test_dismissed_recommendation_runs_no_learning_action(runtime, committed_world):
    router, reviews, _ = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    reviews.decide(
        paused.review_id,
        actor=principal(w.teacher_a),
        decision="dismiss",
        decision_key=key(),
    )
    state = router.state_of("test_review", paused.job_id)
    assert state["outputs"]["test_apply"] == {"applied": False, "decision": "dismiss"}


@pytest.mark.parametrize(
    ("who", "error"),
    [
        ("teacher_b", ReviewNotFound),  # another class's teacher
        ("unlinked_student", ReviewNotFound),
        ("enrolled_a", ReviewForbidden),  # a student of the class
        ("pending_a", ReviewForbidden),
    ],
)
def test_only_the_class_teacher_may_decide(runtime, committed_world, who, error):
    router, reviews, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    actor_id = getattr(w, who)
    role = UserRole.teacher if who.startswith("teacher") else UserRole.student
    with pytest.raises(error):
        reviews.decide(
            paused.review_id,
            actor=principal(actor_id, role),
            decision="approve",
            decision_key=key(),
        )
    assert review_row(engine, paused.review_id).status == "pending"
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1}


def test_only_approved_decisions_are_accepted(runtime, committed_world):
    router, reviews, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    for decision in ("edit", "APPROVE", "", "accept"):
        with pytest.raises(InvalidDecision):
            reviews.decide(
                paused.review_id,
                actor=principal(w.teacher_a),
                decision=decision,
                decision_key=key(),
            )
    assert review_row(engine, paused.review_id).status == "pending"
    with pytest.raises(ReviewNotFound):
        reviews.decide(
            uuid.uuid4(),
            actor=principal(w.teacher_a),
            decision="approve",
            decision_key="k",
        )


def test_learner_review_is_decided_only_by_that_learner(runtime, committed_world):
    router, reviews, _ = runtime
    w = committed_world
    paused = router.dispatch(
        Event(
            type="test.board_change",
            source="api",
            idempotency_key=key(),
            actor_id=w.enrolled_a,
            student_id=w.enrolled_a,
        )
    )
    assert paused.status is JobStatus.paused_for_review
    for other in (w.enrolled_b, w.teacher_a):
        with pytest.raises(ReviewNotFound):
            reviews.decide(
                paused.review_id,
                actor=principal(other),
                decision="accept",
                decision_key=key(),
            )
    done = reviews.decide(
        paused.review_id,
        actor=principal(w.enrolled_a, UserRole.student),
        decision="accept",
        decision_key=key(),
    )
    assert done.run.status is JobStatus.completed
    state = router.state_of("test_board", paused.job_id)
    assert state["reviews"]["learner"]["kind"] == BOARD_KIND


# --- Duplicates ------------------------------------------------------------------


def test_repeated_event_returns_the_same_run(runtime, committed_world):
    router, _, engine = runtime
    w = committed_world
    event = recommend_event(w.teacher_a, w.class_a, key())
    first = router.dispatch(event)
    again = router.dispatch(event)
    assert again.duplicate and again.job_id == first.job_id
    assert again.status is JobStatus.paused_for_review
    assert run_counts(engine, first.job_id) == {"test_prepare": 1}


def test_idempotency_keys_are_scoped_to_the_actor(runtime, committed_world):
    router, _, _ = runtime
    w = committed_world
    shared = key()
    a = router.dispatch(recommend_event(w.teacher_a, w.class_a, shared))
    b = router.dispatch(recommend_event(w.teacher_b, w.class_b, shared))
    assert a.job_id != b.job_id and not b.duplicate


def test_repeated_approval_has_no_second_effect(runtime, committed_world):
    router, reviews, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    decision_key = key()
    teacher = principal(w.teacher_a)
    first = reviews.decide(
        paused.review_id, actor=teacher, decision="approve", decision_key=decision_key
    )
    again = reviews.decide(
        paused.review_id, actor=teacher, decision="approve", decision_key=decision_key
    )
    assert not first.duplicate and again.duplicate and again.run is None
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1, "test_apply": 1}
    with pytest.raises(ReviewAlreadyDecided):
        reviews.decide(
            paused.review_id, actor=teacher, decision="dismiss", decision_key=key()
        )
    with pytest.raises(ReviewAlreadyDecided):
        reviews.decide(
            paused.review_id, actor=teacher, decision="approve", decision_key=key()
        )
    assert (
        router.state_of("test_review", paused.job_id)["outputs"]["test_apply"][
            "decision"
        ]
        == "approve"
    )


# --- Restart and recovery --------------------------------------------------------


def test_pending_review_survives_a_process_restart(
    test_database_url: URL, support: Engine, committed_world: World
):
    w = committed_world
    env = {
        **os.environ,
        "INSYNC_WORKFLOW_TEST_URL": test_database_url.render_as_string(
            hide_password=False
        ),
        "PYTHONPATH": os.pathsep.join([str(BACKEND_DIR), str(TESTS_DIR)]),
    }
    finished = subprocess.run(
        [
            sys.executable,
            str(TESTS_DIR / "workflowsupport.py"),
            str(w.teacher_a),
            str(w.class_a),
            key(),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert finished.returncode == 0, finished.stderr[-2000:]
    job_id = uuid.UUID(finished.stdout.strip().splitlines()[-1])

    # A new process: nothing is shared with the one that paused the run.
    with running_router(test_database_url) as (router, reviews, engine):
        review_id = router.pending_review_id("test_review", job_id)
        assert review_id is not None
        with engine.connect() as connection:
            status = connection.execute(
                text("SELECT status FROM public.job WHERE job_id = :j"), {"j": job_id}
            ).scalar_one()
        assert status == "paused_for_review"
        done = reviews.decide(
            review_id,
            actor=principal(w.teacher_a),
            decision="approve",
            decision_key=key(),
        )
        assert done.run.status is JobStatus.completed
        assert run_counts(engine, job_id) == {"test_prepare": 1, "test_apply": 1}


def test_decision_recorded_before_a_crash_is_applied_once(
    runtime, committed_world, monkeypatch
):
    router, reviews, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))

    real_resume = router.resume

    def crash(job_id, value):
        raise SystemExit("process stopped after the decision was stored")

    monkeypatch.setattr(router, "resume", crash)
    with pytest.raises(SystemExit):
        reviews.decide(
            paused.review_id,
            actor=principal(w.teacher_a),
            decision="approve",
            decision_key=key(),
        )
    assert review_row(engine, paused.review_id).status == "decided"
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1}

    monkeypatch.setattr(router, "resume", real_resume)
    resumed = [r for r in reviews.resume_decided() if r.job_id == paused.job_id]
    assert [r.status for r in resumed] == [JobStatus.completed]
    assert not [r for r in reviews.resume_decided() if r.job_id == paused.job_id]
    assert run_counts(engine, paused.job_id) == {"test_prepare": 1, "test_apply": 1}


# --- Failures --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("event_type", "code"),
    [("test.broken", "agent_error"), ("test.bad_output", "invalid_output")],
)
def test_failed_agent_marks_the_job_failed_without_leaking_details(
    runtime, committed_world, caplog, event_type, code
):
    router, _, engine = runtime
    event = Event(
        type=event_type,
        source="api",
        idempotency_key=key(),
        actor_id=committed_world.teacher_a,
    )
    with caplog.at_level(logging.INFO):
        with pytest.raises(WorkflowFailed) as raised:
            router.dispatch(event)
    assert raised.value.code == code
    assert "learner answer text" not in caplog.text
    assert "learner answer text" not in str(raised.value)
    with engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM public.job WHERE job_id = :j"),
            {"j": raised.value.job_id},
        ).scalar_one()
    assert status == "failed"
    # The completed step's checkpoint is kept for a later retry (#19).
    workflow = event_type.replace(".", "_")
    assert "test_prepare" in router.state_of(workflow, raised.value.job_id)["outputs"]


# --- Storage boundaries ----------------------------------------------------------


def test_frozen_checkpoint_tables_match_the_installed_saver():
    from importlib import import_module

    migration = import_module("migrations.versions.0004_workflow_infrastructure")

    def normal(sql: str) -> str:
        return " ".join(sql.replace("CONCURRENTLY ", "").replace(";", "").split())

    assert [normal(s) for s in migration.CHECKPOINT_MIGRATIONS] == [
        normal(s) for s in MIGRATIONS
    ]


def test_clients_cannot_reach_workflow_storage(support: Engine):
    with support.connect() as connection:
        for role in ("anon", "authenticated"):
            for table in (
                "public.job",
                "public.workflow_review",
                f"{CHECKPOINT_SCHEMA}.checkpoints",
                f"{CHECKPOINT_SCHEMA}.checkpoint_blobs",
                f"{CHECKPOINT_SCHEMA}.checkpoint_writes",
            ):
                allowed = connection.execute(
                    text(
                        "SELECT has_table_privilege(:role, :t, 'SELECT') "
                        "OR has_table_privilege(:role, :t, 'INSERT')"
                    ),
                    {"role": role, "t": table},
                ).scalar_one()
                assert not allowed, (role, table)
            usage = connection.execute(
                text("SELECT has_schema_privilege(:role, :s, 'USAGE')"),
                {"role": role, "s": CHECKPOINT_SCHEMA},
            ).scalar_one()
            assert not usage


def test_a_checkpoint_is_saved_after_every_step(runtime, committed_world):
    router, _, engine = runtime
    w = committed_world
    paused = router.dispatch(recommend_event(w.teacher_a, w.class_a, key()))
    with engine.connect() as connection:
        saved = connection.execute(
            text(
                f"SELECT count(*) FROM {CHECKPOINT_SCHEMA}.checkpoints "
                "WHERE thread_id = :t"
            ),
            {"t": str(paused.job_id)},
        ).scalar_one()
    assert saved >= 3  # input, prepare and the review pause: one per step (C1)


def test_external_tracing_cannot_be_switched_on(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    with pytest.raises(RuntimeError, match="LANGSMITH_TRACING"):
        ensure_tracing_off()
