"""Profiles, roles and class permissions through the API (issue #21).

The API's answers are compared with the #16 row-level security for every user
and class in the synthetic world (P0-03 D2: both layers must agree).
"""

import json
import uuid
from collections.abc import Iterator

import pytest
from app.auth.access import ClassContentReader, ClassReader, ClassTeacher
from app.auth.dependencies import TeacherUser
from app.config import Settings
from app.db.access import act_as_user
from app.db.session import get_db_session
from app.main import create_app
from authsupport import SUPABASE_URL, FakeSupabase
from dbsupport import World, read_ids
from fastapi import APIRouter
from fastapi.testclient import TestClient
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db

# Test-only routes, mounted on the fixture app only.
probe = APIRouter(prefix="/test")


@probe.get("/classes/{class_id}")
def read_class(access: ClassReader):
    return {"relation": access.relation}


@probe.get("/classes/{class_id}/content")
def read_content(access: ClassContentReader):
    return {"relation": access.relation}


@probe.get("/classes/{class_id}/teach")
def teach(access: ClassTeacher):
    return {"relation": access.relation}


@probe.get("/teacher-only")
def teacher_only(user: TeacherUser):
    return {"user_id": str(user.user_id)}


@pytest.fixture
def supabase() -> FakeSupabase:
    return FakeSupabase()


@pytest.fixture
def api(db: Connection, supabase: FakeSupabase) -> Iterator[TestClient]:
    app = create_app(
        Settings(environment="test", supabase_url=SUPABASE_URL, _env_file=None)
    )
    app.include_router(probe)

    def session_in_test_transaction() -> Iterator[Session]:
        with Session(bind=db, join_transaction_mode="create_savepoint") as session:
            yield session

    app.dependency_overrides[get_db_session] = session_in_test_transaction
    with TestClient(app) as client:
        app.state.auth = supabase.verifier()
        yield client


def bearer(supabase: FakeSupabase, user_id: uuid.UUID, **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {supabase.token(user_id, **claims)}"}


def add_auth_user(
    db: Connection,
    user_id: uuid.UUID,
    email: str | None,
    user_meta: dict | None = None,
    app_meta: dict | None = None,
) -> None:
    """What Supabase Auth does at sign-up: insert into auth.users."""
    db.execute(
        text(
            "INSERT INTO auth.users (id, email, raw_user_meta_data, raw_app_meta_data) "
            "VALUES (:id, :email, CAST(:user_meta AS jsonb), CAST(:app_meta AS jsonb))"
        ),
        {
            "id": user_id,
            "email": email,
            "user_meta": json.dumps(user_meta or {}),
            "app_meta": json.dumps(app_meta or {}),
        },
    )


def profile(db: Connection, user_id: uuid.UUID):
    return db.execute(
        text('SELECT full_name, email, role FROM public."user" WHERE user_id = :id'),
        {"id": user_id},
    ).one_or_none()


# --- Profiles and roles ------------------------------------------------------


def test_me_returns_the_database_profile(api, supabase, db, world: World):
    response = api.get("/me", headers=bearer(supabase, world.teacher_a))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["user_id"] == str(world.teacher_a)
    assert body["role"] == "teacher"
    assert body["full_name"] == profile(db, world.teacher_a).full_name


def test_token_claims_cannot_make_a_student_a_teacher(api, supabase, world: World):
    headers = bearer(
        supabase,
        world.enrolled_a,
        app_metadata={"role": "teacher"},
        user_metadata={"role": "teacher"},
        user_role="teacher",
    )
    assert api.get("/me", headers=headers).json()["role"] == "student"
    response = api.get("/test/teacher-only", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "teacher_only"


def test_teacher_only_allows_teachers(api, supabase, world: World):
    response = api.get("/test/teacher-only", headers=bearer(supabase, world.teacher_b))
    assert response.status_code == 200


def test_valid_token_without_a_profile_is_refused(api, supabase):
    response = api.get("/me", headers=bearer(supabase, uuid.uuid4()))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "profile_missing"


def test_signup_creates_a_student_profile_from_the_form_name(api, supabase, db):
    user_id = uuid.uuid4()
    add_auth_user(
        db,
        user_id,
        "new.learner@example.test",
        user_meta={"display_name": "  Ada Learner  ", "role": "teacher"},
        app_meta={"role": "teacher"},  # never read by the trigger
    )
    assert tuple(profile(db, user_id)) == (
        "Ada Learner",
        "new.learner@example.test",
        "student",
    )
    me = api.get("/me", headers=bearer(supabase, user_id)).json()
    assert me["role"] == "student" and me["full_name"] == "Ada Learner"


def test_signup_without_a_name_uses_the_email_local_part(db):
    user_id = uuid.uuid4()
    add_auth_user(db, user_id, "grace@example.test", user_meta={"display_name": " "})
    assert profile(db, user_id).full_name == "grace"


def test_signup_without_email_or_with_a_taken_email_creates_no_profile(
    db, world: World
):
    no_email = uuid.uuid4()
    add_auth_user(db, no_email, None)
    assert profile(db, no_email) is None

    taken = db.execute(
        text('SELECT email FROM public."user" WHERE user_id = :id'),
        {"id": world.enrolled_a},
    ).scalar_one()
    duplicate = uuid.uuid4()
    add_auth_user(db, duplicate, taken)  # the sign-up itself still succeeds
    assert profile(db, duplicate) is None


def test_confirmed_email_change_is_copied_to_the_profile(db):
    user_id = uuid.uuid4()
    add_auth_user(db, user_id, "old@example.test", {"display_name": "Lin"})
    db.execute(
        text("UPDATE auth.users SET email = 'new@example.test' WHERE id = :id"),
        {"id": user_id},
    )
    assert profile(db, user_id).email == "new@example.test"


def test_client_roles_cannot_call_the_profile_functions(db):
    for function in (
        "create_profile_for_auth_user()",
        "sync_profile_email()",
        "profile_name(text, jsonb)",
    ):
        for role in ("anon", "authenticated"):
            allowed = db.execute(
                text("SELECT has_function_privilege(:role, :fn, 'EXECUTE')"),
                {"role": role, "fn": f"insync_private.{function}"},
            ).scalar_one()
            assert not allowed, (role, function)


# --- Class permissions: API and RLS agree ------------------------------------


def rls_view(db: Connection, user_id: uuid.UUID, class_id: uuid.UUID):
    readable = class_id in read_ids(db, user_id, "class", "class_id")
    content = class_id in read_ids(db, user_id, "topic", "class_id")
    with act_as_user(db, user_id):
        teaches = db.execute(
            text("SELECT insync_private.is_class_teacher(:c)"), {"c": class_id}
        ).scalar_one()
    return readable, content, teaches


def expected_status(allowed: bool, readable: bool) -> int:
    return 200 if allowed else 403 if readable else 404


def test_api_class_checks_match_row_level_security(api, supabase, db, world: World):
    users = [
        world.teacher_a,
        world.teacher_b,
        world.enrolled_a,
        world.pending_a,
        world.declined_a,
        world.enrolled_b,
        world.unlinked_student,
    ]
    classes = [world.class_a, world.class_b, uuid.uuid4()]
    checked = 0
    for user_id in users:
        headers = bearer(supabase, user_id)
        for class_id in classes:
            readable, content, teaches = rls_view(db, user_id, class_id)
            got = {
                "row": api.get(f"/test/classes/{class_id}", headers=headers),
                "content": api.get(
                    f"/test/classes/{class_id}/content", headers=headers
                ),
                "teach": api.get(f"/test/classes/{class_id}/teach", headers=headers),
            }
            want = {
                "row": 200 if readable else 404,
                "content": expected_status(content, readable),
                "teach": expected_status(teaches, readable),
            }
            assert {k: r.status_code for k, r in got.items()} == want, (
                user_id,
                class_id,
            )
            checked += 1
    assert checked == len(users) * len(classes)


def test_relations_in_the_synthetic_world(api, supabase, world: World):
    def relation(user_id, class_id):
        response = api.get(
            f"/test/classes/{class_id}", headers=bearer(supabase, user_id)
        )
        return response.json().get("relation", response.status_code)

    assert relation(world.teacher_a, world.class_a) == "teacher"
    assert relation(world.enrolled_a, world.class_a) == "enrolled"
    assert relation(world.pending_a, world.class_a) == "invited"
    assert relation(world.declined_a, world.class_a) == 404
    assert relation(world.teacher_b, world.class_a) == 404  # another teacher's class
    assert relation(world.enrolled_b, world.class_a) == 404


def test_denials_use_stable_codes(api, supabase, world: World):
    pending = api.get(
        f"/test/classes/{world.class_a}/content",
        headers=bearer(supabase, world.pending_a),
    )
    assert pending.status_code == 403
    assert pending.json()["error"]["code"] == "not_enrolled"

    student_teach = api.get(
        f"/test/classes/{world.class_a}/teach",
        headers=bearer(supabase, world.enrolled_a),
    )
    assert student_teach.status_code == 403
    assert student_teach.json()["error"]["code"] == "teacher_only"

    stranger = api.get(
        f"/test/classes/{world.class_a}", headers=bearer(supabase, world.teacher_b)
    )
    assert stranger.status_code == 404
    assert stranger.json() == {
        "error": {"code": "class_not_found", "message": "Class not found."}
    }


def test_removed_member_loses_access_on_the_next_request(
    api, supabase, db, world: World
):
    headers = bearer(supabase, world.enrolled_a)
    url = f"/test/classes/{world.class_a}/content"
    assert api.get(url, headers=headers).status_code == 200
    db.execute(
        text("DELETE FROM public.class_member WHERE student_id = :s AND class_id = :c"),
        {"s": world.enrolled_a, "c": world.class_a},
    )
    # The same, still unexpired token no longer opens the class (P0-03 E).
    assert api.get(url, headers=headers).status_code == 404


def test_malformed_class_id_is_a_validation_error(api, supabase, world: World):
    response = api.get(
        "/test/classes/not-a-uuid", headers=bearer(supabase, world.teacher_a)
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
