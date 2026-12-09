"""Material upload and access through the API (issue #27).

Runs in a rolled-back transaction on the synthetic world (class A: teacher A,
an enrolled, an invited and a declined student; class B: teacher B and one
enrolled student). Storage is the in-memory stand-in (``storagesupport``), and
the job queue records submitted events; the real worker is tested in
``test_material_ingestion.py``.
"""

import hashlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest
from app.config import Settings
from app.db.session import get_db_session
from app.main import create_app
from app.services.material_storage import MAX_BYTES
from authsupport import SUPABASE_URL as AUTH_URL
from authsupport import FakeSupabase
from dbsupport import World, read_ids
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session
from storagesupport import PDF_BYTES, FakeStorage, docx_bytes

pytestmark = pytest.mark.db

MATERIAL = b"# Loops\n\nA loop repeats a block of code.\n"
MATERIAL_FIELDS = {
    "material_id",
    "topic_id",
    "title",
    "status",
    "file_name",
    "file_type",
    "uploaded_at",
    "job_id",
    "processing_error",
}


@dataclass
class FakeQueue:
    """Stands in for ``app.state.workflows``: records submitted events."""

    available: bool = True
    events: list = field(default_factory=list)

    @property
    def router(self):
        return self

    def submit(self, event):
        if not self.available:
            raise RuntimeError("queue down")
        self.events.append(event)


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def api(db: Connection, storage: FakeStorage, queue: FakeQueue) -> Iterator[TestClient]:
    supabase = FakeSupabase()
    app = create_app(
        Settings(environment="test", supabase_url=AUTH_URL, _env_file=None)
    )

    def session_in_test_transaction() -> Iterator[Session]:
        with Session(bind=db, join_transaction_mode="create_savepoint") as session:
            yield session

    app.dependency_overrides[get_db_session] = session_in_test_transaction
    with TestClient(app) as client:
        app.state.auth = supabase.verifier()
        app.state.material_storage = storage.client()
        app.state.workflows = queue
        client.supabase = supabase  # type: ignore[attr-defined]
        yield client


class As:
    def __init__(self, api: TestClient, user_id: uuid.UUID):
        self.api = api
        self.headers = {"Authorization": f"Bearer {api.supabase.token(user_id)}"}  # type: ignore[attr-defined]

    def get(self, path: str):
        return self.api.get(path, headers=self.headers)

    def upload(self, topic_id, name, content, *, title=None, key=None):
        return self.api.post(
            f"/topics/{topic_id}/materials",
            headers={**self.headers, "Idempotency-Key": key or str(uuid.uuid4())},
            files={"file": (name, content)},
            data={"title": title} if title is not None else None,
        )

    def change(self, method: str, path: str):
        headers = {**self.headers, "Idempotency-Key": str(uuid.uuid4())}
        return self.api.request(method, path, headers=headers)


@pytest.fixture
def people(api, world: World):
    return lambda name: As(api, getattr(world, name))


def code(response) -> str:
    return response.json()["error"]["code"]


def materials_in(db: Connection, topic_id) -> int:
    # Scoped to this test's topic: other test modules commit their own rows.
    return db.execute(
        text("SELECT count(*) FROM public.learning_material WHERE topic_id = :t"),
        {"t": topic_id},
    ).scalar_one()


def row(db: Connection, material_id):
    return db.execute(
        text(
            "SELECT status::text, file_path, title FROM public.learning_material "
            "WHERE material_id = :m"
        ),
        {"m": material_id},
    ).one_or_none()


# --- Upload --------------------------------------------------------------------


def test_teacher_uploads_and_processing_is_queued(
    people, db, storage, queue, world: World
):
    response = people("teacher_a").upload(world.topic_a, "Loops Notes.md", MATERIAL)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == MATERIAL_FIELDS
    assert (body["status"], body["file_name"], body["file_type"], body["title"]) == (
        "processing",
        "Loops_Notes.md",
        "markdown",
        "Loops Notes",
    )
    # Stored at <class>/<topic>/<sha256>/<name>, traceable to its class and topic.
    sha = hashlib.sha256(MATERIAL).hexdigest()
    path = f"{world.class_a}/{world.topic_a}/{sha}/Loops_Notes.md"
    assert row(db, body["material_id"]) == ("processing", path, "Loops Notes")
    assert storage.stored(path) == MATERIAL
    assert storage.objects[f"materials/{path}"][1] == "text/markdown"
    # One ingestion job, for this material only.
    [event] = queue.events
    assert (event.type, event.actor_id, event.class_id, event.topic_id) == (
        "material.uploaded",
        world.teacher_a,
        world.class_a,
        world.topic_a,
    )
    assert event.payload == {"material_id": body["material_id"]}


def test_every_approved_format_is_accepted(people, world: World):
    teacher = people("teacher_a")
    for name, content, file_type in (
        ("a.pdf", PDF_BYTES, "pdf"),
        ("b.docx", docx_bytes(), "docx"),
        ("c.txt", b"plain text", "text"),
        ("d.md", b"# heading", "markdown"),
    ):
        response = teacher.upload(world.topic_a, name, content, title=f"T {name}")
        assert response.status_code == 201, response.json()
        assert (response.json()["file_type"], response.json()["title"]) == (
            file_type,
            f"T {name}",
        )


def test_the_same_file_again_is_the_same_material(people, storage, queue, world: World):
    teacher = people("teacher_a")
    first = teacher.upload(world.topic_a, "loops.md", MATERIAL).json()
    again = teacher.upload(world.topic_a, "renamed.md", MATERIAL)
    assert again.status_code == 200
    assert again.json()["material_id"] == first["material_id"]
    assert len(storage.objects) == 1 and len(queue.events) == 1
    # Another topic is a different material.
    other = people("teacher_b").upload(world.topic_b, "loops.md", MATERIAL)
    assert other.status_code == 201
    assert other.json()["material_id"] != first["material_id"]


@pytest.mark.parametrize(
    "name, content, status, error",
    [
        ("virus.exe", b"MZ", 422, "unsupported_file_type"),
        ("fake.pdf", b"hello", 422, "file_content_mismatch"),
        ("empty.md", b"", 422, "empty_file"),
        ("big.txt", b"a" * (MAX_BYTES + 1), 413, "file_too_large"),
    ],
    ids=["exe", "renamed", "empty", "too-large"],
)
def test_invalid_files_are_refused_and_nothing_is_stored(
    people, db, storage, queue, world: World, name, content, status, error
):
    response = people("teacher_a").upload(world.topic_a, name, content)
    assert (response.status_code, code(response)) == (status, error)
    assert response.json()["error"]["message"]
    assert storage.objects == {} and queue.events == []
    assert materials_in(db, world.topic_a) == 0


@pytest.mark.parametrize(
    "uploader, status, error",
    [
        ("enrolled_a", 403, "teacher_only"),
        ("pending_a", 403, "teacher_only"),
        ("teacher_b", 404, "topic_not_found"),
        ("enrolled_b", 404, "topic_not_found"),
        ("unlinked_student", 404, "topic_not_found"),
    ],
)
def test_only_the_class_teacher_uploads(
    people, storage, world: World, uploader, status, error
):
    response = people(uploader).upload(world.topic_a, "x.md", MATERIAL)
    assert (response.status_code, code(response)) == (status, error)
    assert storage.objects == {}


def test_upload_needs_a_key_and_an_active_class(people, api, db, world: World):
    teacher = people("teacher_a")
    missing = api.post(
        f"/topics/{world.topic_a}/materials",
        headers=teacher.headers,
        files={"file": ("x.md", MATERIAL)},
    )
    assert missing.status_code == 422
    db.execute(
        text("UPDATE public.class SET status = 'archived' WHERE class_id = :c"),
        {"c": world.class_a},
    )
    archived = teacher.upload(world.topic_a, "x.md", MATERIAL)
    assert (archived.status_code, code(archived)) == (409, "class_archived")


def test_storage_outage_gives_a_retryable_error_and_no_record(
    people, db, storage, queue, world: World
):
    storage.available = False
    response = people("teacher_a").upload(world.topic_a, "x.md", MATERIAL)
    assert (response.status_code, code(response)) == (503, "storage_unavailable")
    assert materials_in(db, world.topic_a) == 0
    assert queue.events == []


def test_queue_outage_marks_the_material_failed_and_retry_requeues(
    people, db, queue, world: World
):
    queue.available = False
    teacher = people("teacher_a")
    body = teacher.upload(world.topic_a, "x.md", MATERIAL).json()
    assert (body["status"], body["processing_error"]) == ("failed", "not_queued")

    queue.available = True
    retried = teacher.change("POST", f"/materials/{body['material_id']}/retry")
    assert (retried.status_code, retried.json()["status"]) == (200, "processing")
    assert len(queue.events) == 1
    again = teacher.change("POST", f"/materials/{body['material_id']}/retry")
    assert again.status_code == 200 and len(queue.events) == 1  # already processing
    db.execute(
        text(
            "UPDATE public.learning_material SET status = 'ready' WHERE material_id = :m"
        ),
        {"m": body["material_id"]},
    )
    ready = teacher.change("POST", f"/materials/{body['material_id']}/retry")
    assert (ready.status_code, code(ready)) == (409, "material_not_failed")


# --- Reading and downloading ------------------------------------------------


def test_teacher_and_enrolled_students_list_and_download(people, world: World):
    material = people("teacher_a").upload(world.topic_a, "loops.md", MATERIAL).json()
    teacher_view = people("teacher_a").get(f"/topics/{world.topic_a}/materials").json()
    assert [m["material_id"] for m in teacher_view] == [material["material_id"]]
    assert teacher_view[0]["job_id"] is None  # the fake queue creates no job row

    student_view = people("enrolled_a").get(f"/topics/{world.topic_a}/materials")
    assert student_view.status_code == 200
    [listed] = student_view.json()
    assert (listed["job_id"], listed["processing_error"]) == (None, None)
    assert (
        people("enrolled_a").get(f"/materials/{material['material_id']}").status_code
        == 200
    )

    for reader in ("teacher_a", "enrolled_a"):
        link = people(reader).get(f"/materials/{material['material_id']}/download")
        assert link.status_code == 200
        assert link.json()["expires_in"] == 300
        assert "/storage/v1/object/sign/materials/" in link.json()["url"]
        assert "token=" in link.json()["url"]
    # A topic with no materials lists nothing.
    assert people("teacher_b").get(f"/topics/{world.topic_b}/materials").json() == []


@pytest.mark.parametrize(
    "reader, status",
    [
        ("pending_a", 403),
        ("declined_a", 404),
        ("teacher_b", 404),
        ("enrolled_b", 404),
        ("unlinked_student", 404),
    ],
)
def test_everyone_else_is_refused(people, world: World, reader, status):
    material = people("teacher_a").upload(world.topic_a, "loops.md", MATERIAL).json()
    for path in (
        f"/topics/{world.topic_a}/materials",
        f"/materials/{material['material_id']}",
        f"/materials/{material['material_id']}/download",
    ):
        assert people(reader).get(path).status_code == status


def test_database_rules_agree_for_every_user(people, db, world: World):
    """RLS (second layer) gives the same readers as the API."""
    material = people("teacher_a").upload(world.topic_a, "loops.md", MATERIAL).json()
    expected = {"teacher_a", "enrolled_a"}
    for name in World.__dataclass_fields__:
        if name.startswith(("class", "topic", "concept", "session")):
            continue
        seen = read_ids(db, getattr(world, name), "learning_material", "material_id")
        assert (uuid.UUID(material["material_id"]) in seen) == (name in expected), name


def test_a_missing_file_is_reported_on_download(people, storage, world: World):
    material = people("teacher_a").upload(world.topic_a, "loops.md", MATERIAL).json()
    storage.objects.clear()
    response = people("enrolled_a").get(
        f"/materials/{material['material_id']}/download"
    )
    assert (response.status_code, code(response)) == (410, "file_missing")


# --- Deleting --------------------------------------------------------------------


def test_teacher_deletes_a_material_and_its_file(people, db, storage, world: World):
    teacher = people("teacher_a")
    material = teacher.upload(world.topic_a, "loops.md", MATERIAL).json()
    path = f"/materials/{material['material_id']}"
    assert people("enrolled_a").change("DELETE", path).status_code == 403
    assert people("teacher_b").change("DELETE", path).status_code == 404

    assert teacher.change("DELETE", path).status_code == 204
    assert row(db, material["material_id"]) is None
    assert storage.objects == {}
    assert people("enrolled_a").get(path).status_code == 404
    assert teacher.change("DELETE", path).status_code == 204  # repeat: no change
    # Deleting frees the file for a new upload ("delete to replace").
    again = teacher.upload(world.topic_a, "loops.md", MATERIAL)
    assert again.status_code == 201
    assert again.json()["material_id"] != material["material_id"]


def test_storage_outage_keeps_the_material_on_delete(people, db, storage, world: World):
    teacher = people("teacher_a")
    material = teacher.upload(world.topic_a, "loops.md", MATERIAL).json()
    storage.available = False
    response = teacher.change("DELETE", f"/materials/{material['material_id']}")
    assert (response.status_code, code(response)) == (503, "storage_unavailable")
    assert row(db, material["material_id"]) is not None
