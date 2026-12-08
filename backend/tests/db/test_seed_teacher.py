"""Seeded teacher accounts (P0-03 A1, issue #21) against a fake Supabase Admin API.

The fake inserts into ``auth.users`` the way Supabase Auth does, so the real
sign-up trigger runs; the command must then promote the profile.
"""

import json
import uuid

import httpx
import pytest
from app.auth.seed_teacher import SeedError, seed_teacher
from app.config import Settings
from dbsupport import World
from sqlalchemy import Connection, text

pytestmark = pytest.mark.db

SERVICE_KEY = "synthetic-service-role-key"
SETTINGS = Settings(
    environment="test",
    supabase_url="http://supabase.test",
    supabase_service_role_key=SERVICE_KEY,
    _env_file=None,
)
ADMIN = "http://supabase.test/auth/v1/admin/users"


class FakeAdmin:
    def __init__(self, db: Connection) -> None:
        self.db = db
        self.requests: list[tuple[str, str, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == SERVICE_KEY
        assert request.headers["authorization"] == f"Bearer {SERVICE_KEY}"
        body = json.loads(request.content)
        self.requests.append((request.method, str(request.url), body))
        if request.method == "POST" and str(request.url) == ADMIN:
            exists = self.db.execute(
                text("SELECT 1 FROM auth.users WHERE email = :e"), {"e": body["email"]}
            ).first()
            if exists:
                return httpx.Response(422, json={"error_code": "email_exists"})
            user_id = uuid.uuid4()
            self.db.execute(
                text(
                    "INSERT INTO auth.users (id, email, raw_user_meta_data, "
                    "raw_app_meta_data) VALUES (:id, :email, CAST(:um AS jsonb), "
                    "CAST(:am AS jsonb))"
                ),
                {
                    "id": user_id,
                    "email": body["email"],
                    "um": json.dumps(body["user_metadata"]),
                    "am": json.dumps(body["app_metadata"]),
                },
            )
            return httpx.Response(200, json={"id": str(user_id)})
        if request.method == "PUT" and str(request.url).startswith(ADMIN + "/"):
            return httpx.Response(200, json={"id": str(request.url).rsplit("/", 1)[1]})
        return httpx.Response(404)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def role_of(db: Connection, user_id: uuid.UUID) -> str | None:
    return db.execute(
        text('SELECT role FROM public."user" WHERE user_id = :id'), {"id": user_id}
    ).scalar_one_or_none()


def test_creates_a_confirmed_teacher_without_a_password(db: Connection):
    admin = FakeAdmin(db)
    teacher = seed_teacher(
        db, admin.client(), SETTINGS, email=" New.Teacher@Example.test ", name="Ms New"
    )
    assert teacher.created and teacher.email == "new.teacher@example.test"
    assert role_of(db, teacher.user_id) == "teacher"
    method, _, body = admin.requests[0]
    assert method == "POST"
    assert body["email_confirm"] is True
    assert body["app_metadata"] == {"role": "teacher"}
    assert body["user_metadata"] == {"display_name": "Ms New"}
    assert "password" not in body


def test_promotes_an_existing_student_account(db: Connection):
    admin = FakeAdmin(db)
    user_id = uuid.uuid4()
    db.execute(
        text("INSERT INTO auth.users (id, email) VALUES (:id, 'later@example.test')"),
        {"id": user_id},
    )
    assert role_of(db, user_id) == "student"  # created by the sign-up trigger

    teacher = seed_teacher(
        db, admin.client(), SETTINGS, email="later@example.test", name="Mr Later"
    )
    assert not teacher.created and teacher.user_id == user_id
    assert role_of(db, user_id) == "teacher"
    assert [r[0] for r in admin.requests] == ["POST", "PUT"]
    assert admin.requests[1][2] == {"app_metadata": {"role": "teacher"}}


def test_a_student_with_a_class_membership_cannot_become_a_teacher(
    db: Connection, world: World
):
    email = db.execute(
        text('SELECT email FROM public."user" WHERE user_id = :id'),
        {"id": world.enrolled_a},
    ).scalar_one()
    db.execute(
        text("INSERT INTO auth.users (id, email) VALUES (:id, :email)"),
        {"id": world.enrolled_a, "email": email},
    )
    with pytest.raises(SeedError, match="class membership"):
        seed_teacher(db, FakeAdmin(db).client(), SETTINGS, email=email, name="X")
    assert role_of(db, world.enrolled_a) == "student"


@pytest.mark.parametrize(
    ("email", "name", "message"),
    [
        ("not-an-email", "Name", "valid email"),
        ("a@example.test", "  ", "name"),
        ("a@example.test", "x" * 201, "name"),
    ],
)
def test_invalid_input_is_refused_before_calling_supabase(db, email, name, message):
    admin = FakeAdmin(db)
    with pytest.raises(SeedError, match=message):
        seed_teacher(db, admin.client(), SETTINGS, email=email, name=name)
    assert admin.requests == []


def test_missing_service_key_is_reported_without_values(db: Connection):
    settings = Settings(
        environment="test", supabase_url="http://supabase.test", _env_file=None
    )
    with pytest.raises(SeedError, match="INSYNC_SUPABASE_SERVICE_ROLE_KEY"):
        seed_teacher(
            db, FakeAdmin(db).client(), settings, email="a@example.test", name="A"
        )


def test_supabase_errors_never_echo_the_key_or_response(db: Connection):
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=f"bad request for {SERVICE_KEY}")

    http = httpx.Client(transport=httpx.MockTransport(refuse))
    with pytest.raises(SeedError) as raised:
        seed_teacher(db, http, SETTINGS, email="a@example.test", name="A")
    assert SERVICE_KEY not in str(raised.value)
    assert "HTTP 400" in str(raised.value)
