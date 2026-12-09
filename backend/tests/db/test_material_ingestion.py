"""Material processing, run by the real background worker (issues #27 and #28).

The worker (#19) claims each ``material.uploaded`` job, reads the stored file
(in-memory Storage stand-in), extracts and chunks its text and embeds the chunks
with the real ``EmbeddingClient`` over a scripted transport (no provider call).
The real-provider check is separate and labelled as such in the PR notes.
"""

import hashlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from agents import materials
from agents.core import jobs
from agents.core.checkpoint import checkpointer_connection
from agents.core.review import ReviewService
from agents.core.router import Event, EventRouter
from agents.core.worker import JobWorker
from app.db.models import JobStatus
from app.llm.errors import FailureKind, LLMConfigurationError, ProviderError
from dbsupport import World
from embeddingsupport import docx_with, embedding_client, pdf_with_text
from sqlalchemy import URL, Engine, create_engine, pool, text
from sqlalchemy.orm import Session, sessionmaker
from storagesupport import FakeStorage

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("quiet_queue")]

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "materials"
CONTENT = b"# Recursion\n\nA base case stops the recursion.\n"
MODEL = "nvidia/nemotron-3.5-embed-1b:free"


@dataclass
class Runtime:
    router: EventRouter
    worker: JobWorker
    engine: Engine
    storage: FakeStorage
    replies: list = field(default_factory=list)  # scripted embedding replies
    calls: list = field(default_factory=list)
    configured: bool = True


@pytest.fixture
def runtime(test_database_url: URL, support: Engine) -> Iterator[Runtime]:
    engine = create_engine(test_database_url, poolclass=pool.NullPool)
    sessions = sessionmaker(engine, expire_on_commit=False)
    fake = FakeStorage()
    rt: Runtime

    def embedder():
        if not rt.configured:
            raise LLMConfigurationError("OPENROUTER_API_KEY is not set")
        client, transport = embedding_client(list(rt.replies))
        rt.replies.clear()
        transport.calls = rt.calls  # shared record of (model, batch size)
        return client

    try:
        with checkpointer_connection(test_database_url) as checkpointer:
            router = EventRouter(sessions, checkpointer)
            materials.register(router, sessions, fake.client(), embedder)
            worker = JobWorker(router, ReviewService(sessions, router), sessions)
            rt = Runtime(router, worker, engine, fake)
            yield rt
    finally:
        engine.dispose()


def add_material(
    rt: Runtime, world: World, content: bytes = CONTENT, name: str = "notes.md"
) -> uuid.UUID:
    sha = hashlib.sha256(content).hexdigest()
    material_id = uuid.uuid4()
    path = f"{world.class_a}/{world.topic_a}/{sha}/{material_id.hex}-{name}"
    rt.storage.client().upload(path, content, "application/octet-stream")
    with rt.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO public.learning_material "
                "(material_id, topic_id, title, file_path, status) "
                "VALUES (:m, :t, 'Test material', :p, 'processing')"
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


def chunks(rt: Runtime, material_id: uuid.UUID):
    with rt.engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT chunk_index, chunk_text, vector_dims(embedding) AS dims "
                "FROM public.material_chunk WHERE material_id = :m "
                "ORDER BY chunk_index"
            ),
            {"m": material_id},
        ).all()


def make_due(rt: Runtime, job_id) -> None:
    with rt.engine.begin() as connection:
        connection.execute(
            text("UPDATE public.job SET run_after = now() WHERE job_id = :j"),
            {"j": job_id},
        )


# --- Ready ---------------------------------------------------------------------


def test_a_pilot_material_becomes_ready_with_traceable_chunks(runtime, committed_world):
    content = (FIXTURES / "02-loops.md").read_bytes()
    material_id = add_material(runtime, committed_world, content, "02-loops.md")
    assert runtime.worker.run_once().status is JobStatus.completed

    row = state(runtime, material_id)
    assert (row.material, row.job, row.attempts) == ("ready", "completed", 1)
    stored = chunks(runtime, material_id)
    # Source-traceable: each chunk belongs to this material, in text order, and
    # carries a 2048-dimension vector in the approved space.
    assert [c.chunk_index for c in stored] == list(range(len(stored)))
    assert len(stored) >= 2
    assert all(c.dims == 2048 for c in stored)
    assert "range(start, stop)" in " ".join(c.chunk_text for c in stored)
    assert stored[0].chunk_text.startswith("# Loops")
    assert runtime.calls == [(MODEL, len(stored))]  # one batch, approved model


@pytest.mark.parametrize(
    "name, content, phrase",
    [
        ("unit.pdf", pdf_with_text("A base case stops the recursion."), "base case"),
        ("unit.docx", docx_with(["A recursive step calls itself."]), "recursive step"),
        ("unit.txt", b"Sets keep unique items.", "unique items"),
    ],
    ids=["pdf", "docx", "txt"],
)
def test_every_approved_format_is_processed(
    runtime, committed_world, name, content, phrase
):
    material_id = add_material(runtime, committed_world, content, name)
    assert runtime.worker.run_once().status is JobStatus.completed
    assert state(runtime, material_id).material == "ready"
    assert phrase in chunks(runtime, material_id)[0].chunk_text


def test_processing_again_replaces_the_chunks(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    runtime.worker.run_once()
    first = chunks(runtime, material_id)
    row = state(runtime, material_id)
    # Run the same job once more (as a retry would): no duplicate chunks.
    with runtime.engine.begin() as connection:
        connection.execute(
            text("UPDATE public.job SET status = 'failed' WHERE job_id = :j"),
            {"j": row.job_id},
        )
    with Session(runtime.engine) as session:
        assert jobs.retry(session, row.job_id, after_attempt=row.attempts)
    assert runtime.worker.run_once().status is JobStatus.completed
    assert chunks(runtime, material_id) == first
    assert state(runtime, material_id).material == "ready"


# --- Failures --------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, content, code",
    [
        ("scan.pdf", b"%PDF-1.4\n%%EOF\n", "unreadable_file"),
        ("empty.md", b"   \n\n", "no_text"),
        ("bad.docx", b"PK\x03\x04broken", "unreadable_file"),
    ],
    ids=["corrupt-pdf", "empty", "corrupt-docx"],
)
def test_unusable_files_fail_without_chunks(
    runtime, committed_world, name, content, code
):
    material_id = add_material(runtime, committed_world, content, name)
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, code)
    assert state(runtime, material_id).material == "failed"
    assert chunks(runtime, material_id) == []


def test_a_provider_outage_is_retried_and_never_exposed_as_ready(
    runtime, committed_world
):
    material_id = add_material(runtime, committed_world)
    for attempt in (1, 2):
        runtime.replies[:] = [ProviderError(FailureKind.SERVER_ERROR)] * 3
        result = runtime.worker.run_once()
        assert (result.status, result.error_code) == (
            JobStatus.pending,
            "embedding_unavailable",
        )
        row = state(runtime, material_id)
        assert (row.material, row.attempts) == ("processing", attempt)
        assert chunks(runtime, material_id) == []  # nothing partial is stored
        make_due(runtime, row.job_id)
    # The provider is back on the third attempt.
    assert runtime.worker.run_once().status is JobStatus.completed
    assert state(runtime, material_id).material == "ready"


def test_an_exhausted_provider_fails_the_material(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    for _ in range(3):
        runtime.replies[:] = [ProviderError(FailureKind.RATE_LIMITED)] * 3
        result = runtime.worker.run_once()
        make_due(runtime, state(runtime, material_id).job_id)
    assert (result.status, result.error_code) == (
        JobStatus.failed,
        "embedding_unavailable",
    )
    assert state(runtime, material_id).material == "failed"
    assert chunks(runtime, material_id) == []


@pytest.mark.parametrize(
    "reply, code",
    [
        ((MODEL, 1024), "embedding_mismatch"),  # wrong dimension
        (("other/embedding-model", 2048), "embedding_mismatch"),  # wrong model
        (ProviderError(FailureKind.AUTHENTICATION), "embedding_failed"),
    ],
    ids=["dimension", "model", "auth"],
)
def test_incompatible_or_refused_embeddings_fail_at_once(
    runtime, committed_world, reply, code
):
    material_id = add_material(runtime, committed_world)
    runtime.replies[:] = [reply]
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, code)
    assert state(runtime, material_id).material == "failed"
    assert chunks(runtime, material_id) == []


def test_without_an_embedding_key_materials_fail_clearly(runtime, committed_world):
    runtime.configured = False
    material_id = add_material(runtime, committed_world)
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (
        JobStatus.failed,
        "embeddings_not_configured",
    )
    assert state(runtime, material_id).material == "failed"


def test_a_missing_file_fails_and_a_retry_recovers(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    path = state(runtime, material_id).file_path
    saved = runtime.storage.objects.pop(f"materials/{path}")
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, "file_missing")
    row = state(runtime, material_id)
    assert (row.material, row.code) == ("failed", "file_missing")

    runtime.storage.objects[f"materials/{path}"] = saved
    with Session(runtime.engine) as session:
        assert jobs.retry(session, row.job_id, after_attempt=row.attempts)
    assert runtime.worker.run_once().status is JobStatus.completed
    assert state(runtime, material_id).material == "ready"


def test_a_changed_file_is_refused(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    path = state(runtime, material_id).file_path
    runtime.storage.objects[f"materials/{path}"] = (b"tampered", "text/markdown")
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (JobStatus.failed, "file_changed")
    assert state(runtime, material_id).material == "failed"


def test_a_storage_outage_is_retried(runtime, committed_world):
    material_id = add_material(runtime, committed_world)
    runtime.storage.available = False
    result = runtime.worker.run_once()
    assert (result.status, result.error_code) == (
        JobStatus.pending,
        "storage_unavailable",
    )
    assert state(runtime, material_id).material == "processing"


def test_a_deleted_material_is_skipped_and_its_chunks_go_with_it(
    runtime, committed_world
):
    material_id = add_material(runtime, committed_world)
    runtime.worker.run_once()
    assert chunks(runtime, material_id)
    with runtime.engine.begin() as connection:
        connection.execute(
            text("DELETE FROM public.learning_material WHERE material_id = :m"),
            {"m": material_id},
        )
    assert chunks(runtime, material_id) == []  # deleted with the material

    skipped = add_material(runtime, committed_world, b"# Another\n\nText.\n")
    with runtime.engine.begin() as connection:
        connection.execute(
            text("DELETE FROM public.learning_material WHERE material_id = :m"),
            {"m": skipped},
        )
    assert runtime.worker.run_once().status is JobStatus.completed
