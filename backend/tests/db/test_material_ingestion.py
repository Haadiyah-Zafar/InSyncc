"""The material ingestion job, run by the real background worker (issue #27).

The worker (#19) claims the ``material.uploaded`` job and checks the stored file
(in-memory Storage stand-in). Text extraction, chunks and embeddings arrive with
#28; until then a checked material stays ``processing``.
"""

import hashlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from agents import materials
from agents.core import jobs
from agents.core.checkpoint import checkpointer_connection
from agents.core.review import ReviewService
from agents.core.router import Event, EventRouter
from agents.core.worker import JobWorker
from app.db.models import JobStatus
from dbsupport import World
from sqlalchemy import URL, Engine, create_engine, pool, text
from sqlalchemy.orm import Session, sessionmaker
from storagesupport import FakeStorage

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("quiet_queue")]

CONTENT = b"# Recursion\n\nA base case stops the recursion.\n"


@dataclass
class Runtime:
    router: EventRouter
    worker: JobWorker
    engine: Engine
    storage: FakeStorage


@pytest.fixture
def runtime(test_database_url: URL, support: Engine) -> Iterator[Runtime]:
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    fake = FakeStorage()
    try:
        with checkpointer_connection(test_database_url) as checkpointer:
            router = EventRouter(sessions, checkpointer)
            materials.register(router, sessions, fake.client())
            worker = JobWorker(router, ReviewService(sessions, router), sessions)
            yield Runtime(router, worker, engine, fake)
    finally:
        engine.dispose()


def add_material(rt: Runtime, world: World, content: bytes = CONTENT) -> uuid.UUID:
    sha = hashlib.sha256(content).hexdigest()
    material_id = uuid.uuid4()
    path = f"{world.class_a}/{world.topic_a}/{sha}/{material_id.hex}.md"
    rt.storage.client().upload(path, content, "text/markdown")
    with rt.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO public.learning_material "
                "(material_id, topic_id, title, file_path, status) "
                "VALUES (:m, :t, 'Recursion', :p, 'processing')"
            ),
            {"m": material_id, "t": world.topic_a, "p": path},
        )
    rt.router.submit(
        Event(
            type="material.uploaded",
            source="api",
            idempotency_key=f"material:{material_id}",
            actor_id=world.teacher_a,
            class_id=world.class_a,
            topic_id=world.topic_a,
            payload={"material_id": str(material_id)},
        )
    )
    return material_id


def state(rt: Runtime, material_id: uuid.UUID):
    with rt.engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT m.status::text AS material, j.status::text AS job, "
                "j.last_error_code AS code, j.attempts, m.file_path, j.job_id "
                "FROM public.learning_material m JOIN public.job j "
                "ON j.payload->'payload'->>'material_id' = m.material_id::text "
                "WHERE m.material_id = :m"
            ),
            {"m": material_id},
        ).one()


def make_due(rt: Runtime, job_id) -> None:
    with rt.engine.begin() as connection:
        connection.execute(
            text("UPDATE public.job SET run_after = now() WHERE job_id = :j"),
            {"j": job_id},
        )


def test_a_stored_file_is_checked_and_stays_processing(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    assert runtime.worker.run_once().status is JobStatus.completed
    row = state(runtime, material_id)
    # Waiting for text processing (#28).
    assert (row.material, row.job, row.attempts) == ("processing", "completed", 1)


def test_a_missing_file_fails_the_material_and_a_retry_recovers(
    runtime, committed_world
):
    material_id = add_material(runtime, committed_world)
    path = state(runtime, material_id).file_path
    saved = runtime.storage.objects.pop(f"materials/{path}")

    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, "file_missing")
    row = state(runtime, material_id)
    assert (row.material, row.job, row.code) == ("failed", "failed", "file_missing")

    # The file is back; a manual retry (the material retry endpoint uses this)
    # runs the job again and the material returns to processing.
    runtime.storage.objects[f"materials/{path}"] = saved
    with Session(runtime.engine) as session:
        assert jobs.retry(session, row.job_id, after_attempt=row.attempts)
    assert runtime.worker.run_once().status is JobStatus.completed
    assert state(runtime, material_id).material == "processing"


def test_a_changed_file_is_refused(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    path = state(runtime, material_id).file_path
    runtime.storage.objects[f"materials/{path}"] = (b"tampered", "text/markdown")
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, "file_changed")
    assert state(runtime, material_id).material == "failed"


def test_a_storage_outage_is_retried_then_fails(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    runtime.storage.available = False
    for attempt in (1, 2):
        result = runtime.worker.run_once()
        assert (result.status, result.error_code) == (
            JobStatus.pending,
            "storage_unavailable",
        )
        row = state(runtime, material_id)
        # Still processing while an automatic retry is scheduled.
        assert (row.material, row.attempts) == ("processing", attempt)
        make_due(runtime, row.job_id)
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (
        JobStatus.failed,
        "storage_unavailable",
    )
    assert state(runtime, material_id).material == "failed"


def test_a_material_deleted_before_processing_is_skipped(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    with runtime.engine.begin() as connection:
        connection.execute(
            text("DELETE FROM public.learning_material WHERE material_id = :m"),
            {"m": material_id},
        )
    assert runtime.worker.run_once().status is JobStatus.completed
