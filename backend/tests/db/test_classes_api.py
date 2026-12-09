"""Classes, invitations, membership, topics and concepts through the API (#23).

Each test runs in a rolled-back transaction on the synthetic world
(``dbsupport.insert_world``): class A (teacher A) has an enrolled, an invited
and a declined student; class B (teacher B) has one enrolled student; one
student has no class. Requests are signed with synthetic Supabase tokens.
"""

import uuid
from collections.abc import Iterator

import pytest
from app.config import Settings
from app.db.session import get_db_session
from app.main import create_app
from authsupport import SUPABASE_URL, FakeSupabase
from dbsupport import World
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db

CLASS_FIELDS = {"class_id", "name", "status", "teacher_name", "relation", "created_at"}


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


class As:
    """Requests as one user; ``change`` adds a fresh idempotency key."""

    def __init__(self, api: TestClient, supabase: FakeSupabase, user_id: uuid.UUID):
        self.api = api
        self.headers = {"Authorization": f"Bearer {supabase.token(user_id)}"}

    def get(self, path: str):
        return self.api.get(path, headers=self.headers)

    def change(self, method: str, path: str, json=None, key: str | None = None):
        headers = {**self.headers, "Idempotency-Key": key or str(uuid.uuid4())}
        return self.api.request(method, path, headers=headers, json=json)


@pytest.fixture
def people(api, supabase, world: World):
    def as_(name: str) -> As:
        return As(api, supabase, getattr(world, name))

    return as_


def email_of(db: Connection, user_id: uuid.UUID) -> str:
    return db.execute(
        text('SELECT email FROM public."user" WHERE user_id = :u'), {"u": user_id}
    ).scalar_one()


def membership(db: Connection, class_id: uuid.UUID, student_id: uuid.UUID):
    return db.execute(
        text(
            "SELECT status::text, joined_at FROM public.class_member "
            "WHERE class_id = :c AND student_id = :s"
        ),
        {"c": class_id, "s": student_id},
    ).one_or_none()


def error_code(response) -> str:
    return response.json()["error"]["code"]


# --- Classes -------------------------------------------------------------------


def test_teacher_creates_a_class_once_per_key(people):
    teacher = people("teacher_a")
    created = teacher.change("POST", "/classes", {"name": "  Python Basics "}, key="k1")
    assert created.status_code == 201
    body = created.json()
    assert set(body) == CLASS_FIELDS  # no join code or teacher ID
    assert (body["name"], body["status"], body["relation"]) == (
        "Python Basics",
        "active",
        "teacher",
    )

    again = teacher.change("POST", "/classes", {"name": "Python Basics"}, key="k1")
    assert again.status_code == 200
    assert again.json()["class_id"] == body["class_id"]
    reused = teacher.change("POST", "/classes", {"name": "Other"}, key="k1")
    assert reused.status_code == 409
    assert error_code(reused) == "idempotency_key_reused"
    # The same key from another teacher is a different request.
    other = people("teacher_b").change("POST", "/classes", {"name": "X"}, key="k1")
    assert other.status_code == 201
    assert other.json()["class_id"] != body["class_id"]

    # A new class has no topics yet: an empty list, not an error.
    topics = teacher.get(f"/classes/{body['class_id']}/topics")
    assert (topics.status_code, topics.json()) == (200, [])


def test_class_creation_is_validated_and_teacher_only(people, api):
    teacher = people("teacher_a")
    for name in ("", "   ", "x" * 201):
        response = teacher.change("POST", "/classes", {"name": name})
        assert response.status_code == 422
        assert error_code(response) == "validation_error"
    missing_key = api.post("/classes", json={"name": "A"}, headers=teacher.headers)
    assert missing_key.status_code == 422
    student = people("enrolled_a").change("POST", "/classes", {"name": "Mine"})
    assert (student.status_code, error_code(student)) == (403, "teacher_only")


def test_each_user_lists_only_their_classes(people, world: World):
    def listed(name: str):
        return {
            (c["class_id"], c["relation"]) for c in people(name).get("/classes").json()
        }

    a, b = str(world.class_a), str(world.class_b)
    assert listed("teacher_a") == {(a, "teacher")}
    assert listed("teacher_b") == {(b, "teacher")}
    assert listed("enrolled_a") == {(a, "enrolled")}
    assert listed("pending_a") == {(a, "invited")}
    assert listed("declined_a") == set()
    assert listed("unlinked_student") == set()


@pytest.mark.parametrize(
    "viewer, status",
    [
        ("teacher_a", 200),
        ("enrolled_a", 200),
        ("pending_a", 200),
        ("declined_a", 404),
        ("unlinked_student", 404),
        ("teacher_b", 404),
        ("enrolled_b", 404),
    ],
)
def test_who_can_read_a_class(people, world: World, viewer, status):
    response = people(viewer).get(f"/classes/{world.class_a}")
    assert response.status_code == status
    if status == 404:
        assert error_code(response) == "class_not_found"


def test_only_the_class_teacher_renames_it(people, world: World):
    path = f"/classes/{world.class_a}"
    renamed = people("teacher_a").change("PATCH", path, {"name": "PF 2026"})
    assert (renamed.status_code, renamed.json()["name"]) == (200, "PF 2026")
    student = people("enrolled_a").change("PATCH", path, {"name": "Mine"})
    assert (student.status_code, error_code(student)) == (403, "teacher_only")
    other = people("teacher_b").change("PATCH", path, {"name": "Mine"})
    assert (other.status_code, error_code(other)) == (404, "class_not_found")
    assert people("teacher_a").get(path).json()["name"] == "PF 2026"


def test_archiving_needs_the_class_name_and_keeps_records_read_only(
    people, db, world: World
):
    teacher = people("teacher_a")
    archive = f"/classes/{world.class_a}/archive"
    wrong = teacher.change("POST", archive, {"confirm_name": "Programming"})
    assert (wrong.status_code, error_code(wrong)) == (422, "archive_not_confirmed")
    assert teacher.get(f"/classes/{world.class_a}").json()["status"] == "active"
    student = people("enrolled_a").change(
        "POST", archive, {"confirm_name": "Programming Fundamentals A"}
    )
    assert student.status_code == 403

    done = teacher.change(
        "POST", archive, {"confirm_name": "Programming Fundamentals A"}
    )
    assert (done.status_code, done.json()["status"]) == (200, "archived")
    repeat = teacher.change("POST", archive, {"confirm_name": "anything"})
    assert (repeat.status_code, repeat.json()["status"]) == (200, "archived")

    # Records are kept and still readable by the teacher and enrolled student.
    assert len(teacher.get(f"/classes/{world.class_a}/members").json()) == 3
    for reader in ("teacher_a", "enrolled_a"):
        topics = people(reader).get(f"/classes/{world.class_a}/topics")
        assert [t["name"] for t in topics.json()] == ["Loops"]
        concepts = people(reader).get(f"/topics/{world.topic_a}/concepts")
        assert [c["name"] for c in concepts.json()] == ["for loop"]
    assert [c["status"] for c in people("enrolled_a").get("/classes").json()] == [
        "archived"
    ]

    # Nothing can change any more.
    unlinked = email_of(db, world.unlinked_student)
    attempts = [
        teacher.change("PATCH", f"/classes/{world.class_a}", {"name": "New"}),
        teacher.change(
            "POST", f"/classes/{world.class_a}/invitations", {"email": unlinked}
        ),
        teacher.change(
            "DELETE", f"/classes/{world.class_a}/members/{world.enrolled_a}"
        ),
        teacher.change("POST", f"/classes/{world.class_a}/topics", {"name": "Lists"}),
        teacher.change("PATCH", f"/topics/{world.topic_a}", {"name": "While"}),
        teacher.change(
            "POST", f"/topics/{world.topic_a}/concepts", {"name": "while loop"}
        ),
        teacher.change("PATCH", f"/concepts/{world.concept_a}", {"name": "range"}),
        people("pending_a").change(
            "POST", f"/classes/{world.class_a}/invitation/accept"
        ),
    ]
    for response in attempts:
        assert (response.status_code, error_code(response)) == (409, "class_archived")
    assert membership(db, world.class_a, world.enrolled_a)[0] == "enrolled"
    assert membership(db, world.class_a, world.pending_a)[0] == "pending"


# --- Invitations and membership ---------------------------------------------------


def test_invited_student_accepts_and_gains_content_access(people, db, world: World):
    teacher, student = people("teacher_a"), people("unlinked_student")
    email = email_of(db, world.unlinked_student)
    path = f"/classes/{world.class_a}/invitations"

    invited = teacher.change("POST", path, {"email": f"  {email.upper()} "})
    assert invited.status_code == 201
    assert (invited.json()["status"], invited.json()["joined_at"]) == ("pending", None)
    repeat = teacher.change("POST", path, {"email": email})
    assert (repeat.status_code, repeat.json()["status"]) == (200, "pending")

    assert [i["class_id"] for i in student.get("/invitations").json()] == [
        str(world.class_a)
    ]
    # Invited: the class is visible, its content is not yet.
    assert student.get(f"/classes/{world.class_a}").json()["relation"] == "invited"
    blocked = student.get(f"/classes/{world.class_a}/topics")
    assert (blocked.status_code, error_code(blocked)) == (403, "not_enrolled")

    accept = f"/classes/{world.class_a}/invitation/accept"
    joined = student.change("POST", accept)
    assert (joined.status_code, joined.json()["relation"]) == (200, "enrolled")
    status, joined_at = membership(db, world.class_a, world.unlinked_student)
    assert status == "enrolled" and joined_at is not None
    assert student.change("POST", accept).status_code == 200  # repeat: no change
    assert membership(db, world.class_a, world.unlinked_student)[1] == joined_at
    assert student.get("/invitations").json() == []
    assert student.get(f"/classes/{world.class_a}/topics").status_code == 200
    # Inviting an enrolled student again changes nothing.
    again = teacher.change("POST", path, {"email": email})
    assert (again.status_code, again.json()["status"]) == (200, "enrolled")


def test_only_existing_student_accounts_can_be_invited(people, db, world: World):
    teacher = people("teacher_a")
    path = f"/classes/{world.class_a}/invitations"
    for email in ("nobody@example.test", email_of(db, world.teacher_b)):
        response = teacher.change("POST", path, {"email": email})
        assert (response.status_code, error_code(response)) == (
            404,
            "student_not_found",
        )
    other_teacher = people("teacher_b").change(
        "POST", path, {"email": email_of(db, world.unlinked_student)}
    )
    assert other_teacher.status_code == 404
    student = people("enrolled_a").change(
        "POST", path, {"email": email_of(db, world.unlinked_student)}
    )
    assert (student.status_code, error_code(student)) == (403, "teacher_only")
    assert membership(db, world.class_a, world.unlinked_student) is None


def test_declined_invitation_is_kept_and_can_be_sent_again(people, db, world: World):
    student = people("pending_a")
    declined = student.change("POST", f"/classes/{world.class_a}/invitation/decline")
    assert declined.status_code == 204
    assert membership(db, world.class_a, world.pending_a)[0] == "declined"
    assert student.get("/invitations").json() == []
    assert student.get(f"/classes/{world.class_a}").status_code == 404
    late = student.change("POST", f"/classes/{world.class_a}/invitation/accept")
    assert (late.status_code, error_code(late)) == (409, "invitation_declined")

    # The teacher sees the declined record and may invite again.
    members = people("teacher_a").get(f"/classes/{world.class_a}/members").json()
    assert {m["student_id"]: m["status"] for m in members}[str(world.pending_a)] == (
        "declined"
    )
    again = people("teacher_a").change(
        "POST",
        f"/classes/{world.class_a}/invitations",
        {"email": email_of(db, world.pending_a)},
    )
    assert (again.status_code, again.json()["status"]) == (201, "pending")
    assert [i["class_id"] for i in student.get("/invitations").json()] == [
        str(world.class_a)
    ]


def test_enrolled_student_cannot_decline_and_strangers_have_no_invitation(
    people, world: World
):
    enrolled = people("enrolled_a").change(
        "POST", f"/classes/{world.class_a}/invitation/decline"
    )
    assert (enrolled.status_code, error_code(enrolled)) == (409, "already_enrolled")
    for name in ("enrolled_b", "unlinked_student", "teacher_b"):
        response = people(name).change(
            "POST", f"/classes/{world.class_a}/invitation/accept"
        )
        assert (response.status_code, error_code(response)) == (
            404,
            "invitation_not_found",
        )


def test_removing_a_student_ends_access_at_once(people, db, world: World):
    teacher, student = people("teacher_a"), people("enrolled_a")
    path = f"/classes/{world.class_a}/members/{world.enrolled_a}"
    assert student.get(f"/topics/{world.topic_a}").status_code == 200

    assert teacher.change("DELETE", path).status_code == 204
    assert membership(db, world.class_a, world.enrolled_a) is None
    assert student.get(f"/classes/{world.class_a}").status_code == 404
    assert student.get(f"/topics/{world.topic_a}").status_code == 404
    assert teacher.change("DELETE", path).status_code == 204  # repeat: no change

    # Withdrawing an invitation also works; a declined record is kept.
    withdraw = teacher.change(
        "DELETE", f"/classes/{world.class_a}/members/{world.pending_a}"
    )
    assert withdraw.status_code == 204
    declined = teacher.change(
        "DELETE", f"/classes/{world.class_a}/members/{world.declined_a}"
    )
    assert (declined.status_code, error_code(declined)) == (409, "invitation_declined")
    assert membership(db, world.class_a, world.declined_a)[0] == "declined"
    stranger = people("teacher_b").change(
        "DELETE", f"/classes/{world.class_a}/members/{world.declined_a}"
    )
    assert stranger.status_code == 404


def test_only_the_teacher_sees_the_member_list(people, world: World):
    members = people("teacher_a").get(f"/classes/{world.class_a}/members")
    assert members.status_code == 200
    assert {(m["student_id"], m["status"]) for m in members.json()} == {
        (str(world.enrolled_a), "enrolled"),
        (str(world.pending_a), "pending"),
        (str(world.declined_a), "declined"),
    }
    assert people("enrolled_a").get(
        f"/classes/{world.class_a}/members"
    ).status_code == (403)
    assert people("teacher_b").get(f"/classes/{world.class_a}/members").status_code == (
        404
    )


# --- Topics and concepts ---------------------------------------------------------


def test_teacher_manages_topics_and_enrolled_students_read_them(people, world: World):
    teacher = people("teacher_a")
    path = f"/classes/{world.class_a}/topics"
    created = teacher.change(
        "POST", path, {"name": "Lists", "description": "Indexing"}, key="t1"
    )
    assert created.status_code == 201
    topic = created.json()
    assert (topic["class_id"], topic["description"]) == (str(world.class_a), "Indexing")
    assert teacher.change("POST", path, {"name": "Lists"}, key="t1").status_code == 200
    duplicate = teacher.change("POST", path, {"name": "  LISTS "})
    assert (duplicate.status_code, error_code(duplicate)) == (409, "topic_exists")

    listed = people("enrolled_a").get(path).json()
    assert [t["name"] for t in listed] == ["Lists", "Loops"]

    updated = teacher.change(
        "PATCH", f"/topics/{topic['topic_id']}", {"description": None}
    )
    assert (updated.status_code, updated.json()["description"]) == (200, None)
    clash = teacher.change("PATCH", f"/topics/{topic['topic_id']}", {"name": "loops"})
    assert (clash.status_code, error_code(clash)) == (409, "topic_exists")
    # Another class may use the same name.
    other = people("teacher_b").change(
        "POST", f"/classes/{world.class_b}/topics", {"name": "Lists"}
    )
    assert other.status_code == 201


@pytest.mark.parametrize(
    "viewer, status, code",
    [
        ("pending_a", 403, "not_enrolled"),
        ("declined_a", 404, None),
        ("enrolled_b", 404, None),
        ("teacher_b", 404, None),
    ],
)
def test_topics_are_hidden_from_everyone_else(
    people, world: World, viewer, status, code
):
    for path in (
        f"/classes/{world.class_a}/topics",
        f"/topics/{world.topic_a}",
        f"/topics/{world.topic_a}/concepts",
    ):
        response = people(viewer).get(path)
        assert response.status_code == status
        if code:
            assert error_code(response) == code


def test_students_cannot_change_topics_or_concepts(people, world: World):
    student = people("enrolled_a")
    attempts = [
        student.change("POST", f"/classes/{world.class_a}/topics", {"name": "Mine"}),
        student.change("PATCH", f"/topics/{world.topic_a}", {"name": "Mine"}),
        student.change("POST", f"/topics/{world.topic_a}/concepts", {"name": "Mine"}),
        student.change("PATCH", f"/concepts/{world.concept_a}", {"name": "Mine"}),
    ]
    for response in attempts:
        assert (response.status_code, error_code(response)) == (403, "teacher_only")
    other = people("teacher_b").change(
        "PATCH", f"/concepts/{world.concept_a}", {"name": "Mine"}
    )
    assert (other.status_code, error_code(other)) == (404, "concept_not_found")


def test_concepts_belong_to_one_topic(people, world: World):
    teacher = people("teacher_a")
    path = f"/topics/{world.topic_a}/concepts"
    created = teacher.change("POST", path, {"name": "while loop"}, key="c1")
    assert created.status_code == 201
    concept = created.json()
    assert concept["topic_id"] == str(world.topic_a)
    assert teacher.change(
        "POST", path, {"name": "while loop"}, key="c1"
    ).status_code == (200)
    duplicate = teacher.change("POST", path, {"name": "For Loop"})
    assert (duplicate.status_code, error_code(duplicate)) == (409, "concept_exists")

    names = [c["name"] for c in people("enrolled_a").get(path).json()]
    assert names == ["for loop", "while loop"]  # topic names never appear here
    renamed = teacher.change(
        "PATCH", f"/concepts/{concept['concept_id']}", {"name": "nested loops"}
    )
    assert (renamed.status_code, renamed.json()["name"]) == (200, "nested loops")
    # Class B's topic has its own concepts.
    assert [
        c["name"]
        for c in people("teacher_b").get(f"/topics/{world.topic_b}/concepts").json()
    ] == ["base case"]
    # Another teacher cannot add a concept to this topic.
    other = people("teacher_b").change("POST", path, {"name": "x"})
    assert (other.status_code, error_code(other)) == (404, "topic_not_found")


def test_unknown_ids_are_not_found(people):
    teacher = people("teacher_a")
    for path, code in (
        (f"/classes/{uuid.uuid4()}", "class_not_found"),
        (f"/topics/{uuid.uuid4()}", "topic_not_found"),
        (f"/topics/{uuid.uuid4()}/concepts", "topic_not_found"),
    ):
        response = teacher.get(path)
        assert (response.status_code, error_code(response)) == (404, code)
