"""Job status, cancel and retry through the API (issue #19).

The first tests run inside a rolled-back transaction (like the #21 API tests).
The last one starts the real application with its background worker on the
test database and shows that a slow job does not block requests.
"""

import time
import uuid
from collections.abc import Iterator

import pytest
from agents.core import jobs
from agents.core.router import Event
from app.config import Settings
from app.db.session import get_db_session
from app.main import create_app
from authsupport import SUPABASE_URL, FakeSupabase
from dbsupport import World
from fastapi.testclient import TestClient
from sqlalchemy import URL, Connection, Engine, create_engine, pool, text
from sqlalchemy.orm import Session, sessionmaker
from workflowsupport import gate, register_test_workflows, run_counts

pytestmark = pytest.mark.db

STATUS_FIELDS = {
    "job_id",
    "kind",
    "status",
    "attempts",
    "last_error_code",
    "next_attempt_at",
    "created_at",
}


@pytest.fixture
def supabase() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def api(db: Connection, supabase: FakeSupabase) -> Iterator[TestClient]:
    app = create_app(
        Settings(environment="test", supabase_url=SUPABASE_URL, _env_file=None)
    )

    def session_in_test_transaction() -> Iterator[Session]:
        with Session(bind=db, join_transaction_mode="create_savepoint") as session:
            yield session

    app.dependency_overrides[get_db_session] = session_in_test_transaction
    with TestClient(app) as client:
        app.state.auth = supabase.verifier()
        yield client


def bearer(supabase: FakeSupabase, user_id: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {supabase.token(user_id)}"}


def change(supabase: FakeSupabase, user_id: uuid.UUID) -> dict[str, str]:
    return {**bearer(supabase, user_id), "Idempotency-Key": str(uuid.uuid4())}


def add_job(
    db: Connection,
    requested_by: uuid.UUID,
    class_id: uuid.UUID | None,
    *,
    status: str = "pending",
    attempts: int = 0,
    error: str | None = None,
) -> uuid.UUID:
    with Session(bind=db, join_transaction_mode="create_savepoint") as session:
        job, _ = jobs.create_or_get(
            session,
            kind="progress_analysis",
            key=f"sha256:{uuid.uuid4().hex}",
            requested_by=requested_by,
            class_id=class_id,
            payload={"payload": {"note": "private learner text"}},
        )
    db.execute(
        text(
            "UPDATE public.job SET status = CAST(:s AS public.job_status), "
            "attempts = :a, last_error_code = :e WHERE job_id = :j"
        ),
        {"s": status, "a": attempts, "e": error, "j": job.job_id},
    )
    return job.job_id


def status_of(db: Connection, job_id: uuid.UUID) -> tuple[str, int]:
    row = db.execute(
        text("SELECT status::text, attempts FROM public.job WHERE job_id = :j"),
        {"j": job_id},
    ).one()
    return row[0], row[1]


# --- Who may see a job ---------------------------------------------------------


def test_requester_and_class_teacher_see_the_status_only(api, supabase, db, world):
    job_id = add_job(
        db,
        world.enrolled_a,
        world.class_a,
        status="failed",
        attempts=3,
        error="model_unavailable",
    )
    for viewer in (world.enrolled_a, world.teacher_a):
        response = api.get(f"/jobs/{job_id}", headers=bearer(supabase, viewer))
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        body = response.json()
        # Never the job's input, idempotency key or workflow state.
        assert set(body) == STATUS_FIELDS
        assert "private learner text" not in response.text
        assert (body["status"], body["attempts"], body["last_error_code"]) == (
            "failed",
            3,
            "model_unavailable",
        )


@pytest.mark.parametrize(
    "viewer", ["teacher_b", "enrolled_b", "pending_a", "unlinked_student"]
)
def test_anyone_else_is_told_the_job_does_not_exist(api, supabase, db, world, viewer):
    job_id = add_job(db, world.enrolled_a, world.class_a)
    response = api.get(
        f"/jobs/{job_id}", headers=bearer(supabase, getattr(world, viewer))
    )
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "job_not_found", "message": "This job was not found."}
    }


def test_another_student_of_the_class_cannot_see_a_job(api, supabase, db, world):
    # Only the requester and the teacher: classmates see nothing.
    job_id = add_job(db, world.teacher_a, world.class_a)
    response = api.get(f"/jobs/{job_id}", headers=bearer(supabase, world.enrolled_a))
    assert response.status_code == 404


def test_unknown_job_and_missing_token(api, supabase, world):
    unknown = api.get(
        f"/jobs/{uuid.uuid4()}", headers=bearer(supabase, world.teacher_a)
    )
    assert unknown.status_code == 404
    assert api.get(f"/jobs/{uuid.uuid4()}").status_code == 401


# --- Cancel ----------------------------------------------------------------------


def test_cancel_needs_an_idempotency_key(api, supabase, db, world):
    job_id = add_job(db, world.teacher_a, world.class_a)
    response = api.post(
        f"/jobs/{job_id}/cancel", headers=bearer(supabase, world.teacher_a)
    )
    assert response.status_code == 422
    assert status_of(db, job_id) == ("pending", 0)


def test_requester_cancels_a_waiting_job_and_a_repeat_changes_nothing(
    api, supabase, db, world
):
    job_id = add_job(db, world.enrolled_a, world.class_a)
    for _ in range(2):
        response = api.post(
            f"/jobs/{job_id}/cancel", headers=change(supabase, world.enrolled_a)
        )
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
    assert status_of(db, job_id) == ("cancelled", 0)


@pytest.mark.parametrize("status", ["running", "paused_for_review"])
def test_class_teacher_cancels_a_running_or_paused_job(
    api, supabase, db, world, status
):
    job_id = add_job(db, world.enrolled_a, world.class_a, status=status, attempts=1)
    response = api.post(
        f"/jobs/{job_id}/cancel", headers=change(supabase, world.teacher_a)
    )
    assert response.status_code == 200
    assert status_of(db, job_id) == ("cancelled", 1)


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_a_finished_job_cannot_be_cancelled(api, supabase, db, world, status):
    job_id = add_job(db, world.teacher_a, world.class_a, status=status, attempts=1)
    response = api.post(
        f"/jobs/{job_id}/cancel", headers=change(supabase, world.teacher_a)
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "job_not_cancellable"
    assert status_of(db, job_id) == (status, 1)


def test_others_cannot_cancel(api, supabase, db, world):
    job_id = add_job(db, world.enrolled_a, world.class_a)
    for other in (world.teacher_b, world.enrolled_b):
        response = api.post(f"/jobs/{job_id}/cancel", headers=change(supabase, other))
        assert response.status_code == 404
    assert status_of(db, job_id) == ("pending", 0)


# --- Retry ------------------------------------------------------------------------


def test_a_failed_job_is_retried_once_even_if_the_request_repeats(
    api, supabase, db, world
):
    job_id = add_job(
        db,
        world.enrolled_a,
        world.class_a,
        status="failed",
        attempts=3,
        error="model_unavailable",
    )
    for _ in range(2):
        response = api.post(
            f"/jobs/{job_id}/retry",
            headers=change(supabase, world.teacher_a),
            json={"attempts": 3},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "pending"
    assert status_of(db, job_id) == ("pending", 3)

    # The retried run started and failed again: the old request still does nothing.
    db.execute(
        text("UPDATE public.job SET status = 'failed', attempts = 4 WHERE job_id = :j"),
        {"j": job_id},
    )
    response = api.post(
        f"/jobs/{job_id}/retry",
        headers=change(supabase, world.teacher_a),
        json={"attempts": 3},
    )
    assert response.status_code == 200
    assert status_of(db, job_id) == ("failed", 4)


@pytest.mark.parametrize("status", ["completed", "cancelled", "running"])
def test_only_a_failed_job_can_be_retried(api, supabase, db, world, status):
    job_id = add_job(db, world.teacher_a, world.class_a, status=status, attempts=1)
    response = api.post(
        f"/jobs/{job_id}/retry",
        headers=change(supabase, world.teacher_a),
        json={"attempts": 1},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "job_not_retryable"
    assert status_of(db, job_id) == (status, 1)


def test_others_cannot_retry(api, supabase, db, world):
    job_id = add_job(db, world.enrolled_a, world.class_a, status="failed", attempts=3)
    response = api.post(
        f"/jobs/{job_id}/retry",
        headers=change(supabase, world.teacher_b),
        json={"attempts": 3},
    )
    assert response.status_code == 404
    assert status_of(db, job_id) == ("failed", 3)


# --- The real application with its worker -----------------------------------------


@pytest.mark.usefixtures("quiet_queue")
def test_a_slow_job_does_not_block_requests(
    test_database_url: URL,
    support: Engine,
    committed_world: World,
    supabase: FakeSupabase,
):
    url = test_database_url.render_as_string(hide_password=False)
    settings = Settings(
        environment="test",
        database_url=url,
        supabase_url=SUPABASE_URL,
        _env_file=None,
    )
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    app = create_app(
        settings, workflows=lambda router: register_test_workflows(router, sessions)
    )
    name = f"gate-{uuid.uuid4()}"
    teacher = committed_world.teacher_a
    try:
        with TestClient(app) as client:
            app.state.auth = supabase.verifier()
            job_id = app.state.workflows.router.submit(
                Event(
                    type="test.slow",
                    source="api",
                    idempotency_key=name,
                    actor_id=teacher,
                    class_id=committed_world.class_a,
                    payload={"gate": name},
                )
            ).job_id

            deadline = time.monotonic() + 20
            while run_counts(support, job_id).get("test_started", 0) == 0:
                assert time.monotonic() < deadline, "the worker never started the job"
                time.sleep(0.05)

            # The worker is inside the slow step; requests are answered at once.
            begin = time.monotonic()
            health = client.get("/health")
            status = client.get(f"/jobs/{job_id}", headers=bearer(supabase, teacher))
            assert time.monotonic() - begin < 5
            assert health.status_code == 200
            assert status.json()["status"] == "running"

            gate(name).set()
            deadline = time.monotonic() + 20
            while status.json()["status"] != "completed":
                assert time.monotonic() < deadline, "the job did not complete"
                time.sleep(0.1)
                status = client.get(
                    f"/jobs/{job_id}", headers=bearer(supabase, teacher)
                )
            assert status.json()["attempts"] == 1
    finally:
        engine.dispose()
    assert run_counts(support, job_id) == {
        "test_prepare": 1,
        "test_started": 1,
        "test_finished": 1,
        "test_last": 1,
    }
