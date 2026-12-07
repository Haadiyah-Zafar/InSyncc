"""Row-level security for the core tables (P0-03 Decision C matrix, Decision D2).

Each test acts as a Supabase ``authenticated`` user (JWT ``sub`` claim), ``anon``
or ``service_role``. The backend's own (owner) rights bypass RLS by design and
are covered by the schema tests.
"""

import uuid

import pytest
from app.db.access import act_as_user
from dbsupport import INSUFFICIENT_PRIVILEGE, World, as_role, db_error, read_ids
from sqlalchemy import Connection, text

pytestmark = pytest.mark.db

ID_COLUMNS = {
    '"user"': "user_id",
    "class": "class_id",
    "topic": "topic_id",
    "concept": "concept_id",
    "learning_session": "session_id",
}


def visible(db: Connection, user_id: uuid.UUID) -> dict[str, set[uuid.UUID]]:
    return {
        table: read_ids(db, user_id, table, column)
        for table, column in ID_COLUMNS.items()
    }


def memberships(db: Connection, user_id: uuid.UUID) -> set[tuple[uuid.UUID, uuid.UUID]]:
    with act_as_user(db, user_id):
        rows = db.execute(text("SELECT class_id, student_id FROM public.class_member"))
        return {(row.class_id, row.student_id) for row in rows}


def test_teacher_reads_only_their_own_class(db: Connection, world: World):
    seen = visible(db, world.teacher_a)
    assert seen["class"] == {world.class_a}
    assert seen["topic"] == {world.topic_a}
    assert seen["concept"] == {world.concept_a}
    assert seen["learning_session"] == {world.session_a}
    # Own profile plus every student they invited, whatever the invitation status.
    assert seen['"user"'] == {
        world.teacher_a,
        world.enrolled_a,
        world.pending_a,
        world.declined_a,
    }
    assert memberships(db, world.teacher_a) == {
        (world.class_a, world.enrolled_a),
        (world.class_a, world.pending_a),
        (world.class_a, world.declined_a),
    }


def test_enrolled_student_reads_own_class_content_only(db: Connection, world: World):
    seen = visible(db, world.enrolled_a)
    assert seen == {
        '"user"': {world.enrolled_a},
        "class": {world.class_a},
        "topic": {world.topic_a},
        "concept": {world.concept_a},
        "learning_session": {world.session_a},
    }
    # Only their own membership: classmates' rows and invitations stay hidden.
    assert memberships(db, world.enrolled_a) == {(world.class_a, world.enrolled_a)}


def test_pending_student_sees_the_invitation_but_no_content(
    db: Connection, world: World
):
    seen = visible(db, world.pending_a)
    assert seen == {
        '"user"': {world.pending_a},
        "class": {world.class_a},
        "topic": set(),
        "concept": set(),
        "learning_session": set(),
    }
    assert memberships(db, world.pending_a) == {(world.class_a, world.pending_a)}


def test_declined_student_sees_only_their_own_membership(db: Connection, world: World):
    seen = visible(db, world.declined_a)
    assert seen == {
        '"user"': {world.declined_a},
        "class": set(),
        "topic": set(),
        "concept": set(),
        "learning_session": set(),
    }
    assert memberships(db, world.declined_a) == {(world.class_a, world.declined_a)}


def test_unlinked_student_sees_only_their_profile(db: Connection, world: World):
    seen = visible(db, world.unlinked_student)
    assert seen['"user"'] == {world.unlinked_student}
    assert all(not ids for table, ids in seen.items() if table != '"user"')
    assert memberships(db, world.unlinked_student) == set()


def test_client_supplied_ids_are_only_filters(db: Connection, world: World):
    # Naming another class's IDs grants nothing (P0-03 §7 example 4).
    with act_as_user(db, world.enrolled_a):
        for sql, params in (
            ("SELECT count(*) FROM public.class WHERE class_id = :id", world.class_b),
            ("SELECT count(*) FROM public.topic WHERE class_id = :id", world.class_b),
            ("SELECT count(*) FROM public.concept WHERE topic_id = :id", world.topic_b),
            (
                "SELECT count(*) FROM public.class_member WHERE student_id = :id",
                world.enrolled_b,
            ),
            ('SELECT count(*) FROM public."user" WHERE user_id = :id', world.teacher_a),
        ):
            assert db.execute(text(sql), {"id": params}).scalar_one() == 0


def test_authenticated_without_a_user_claim_reads_nothing(db: Connection, world: World):
    with as_role(db, "authenticated"):
        for table in ID_COLUMNS:
            count = db.execute(text(f"SELECT count(*) FROM public.{table}"))
            assert count.scalar_one() == 0


@pytest.mark.parametrize("table", [*ID_COLUMNS, "class_member", "alembic_version"])
def test_anon_has_no_access(db: Connection, world: World, table: str):
    with db_error(db, INSUFFICIENT_PRIVILEGE), as_role(db, "anon"):
        db.execute(text(f"SELECT 1 FROM public.{table}"))


def test_private_helpers_are_not_callable_by_anon(db: Connection, world: World):
    with db_error(db, INSUFFICIENT_PRIVILEGE), as_role(db, "anon"):
        db.execute(
            text("SELECT insync_private.is_class_teacher(:c)"), {"c": world.class_a}
        )


WRITES = {
    "student_promotes_self": (
        "enrolled_a",
        """UPDATE public."user" SET role = 'teacher' WHERE user_id = :me""",
    ),
    "student_renames_self": (
        "enrolled_a",
        """UPDATE public."user" SET full_name = 'X' WHERE user_id = :me""",
    ),
    "student_enrols_self": (
        "unlinked_student",
        "INSERT INTO public.class_member (class_id, student_id, status, joined_at) "
        "VALUES (:class_b, :me, 'enrolled', now())",
    ),
    "student_accepts_directly": (
        "pending_a",
        "UPDATE public.class_member SET status = 'enrolled', joined_at = now() "
        "WHERE student_id = :me",
    ),
    "student_leaves_directly": (
        "enrolled_a",
        "DELETE FROM public.class_member WHERE student_id = :me",
    ),
    "teacher_adds_topic_directly": (
        "teacher_a",
        "INSERT INTO public.topic (class_id, name) VALUES (:class_a, 'New')",
    ),
    "teacher_renames_class_directly": (
        "teacher_a",
        "UPDATE public.class SET name = 'X' WHERE class_id = :class_a",
    ),
    "teacher_deletes_class_directly": (
        "teacher_a",
        "DELETE FROM public.class WHERE class_id = :class_a",
    ),
    "teacher_starts_session_directly": (
        "teacher_a",
        "INSERT INTO public.learning_session (topic_id, status, started_at) "
        "VALUES (:topic_a, 'active', now())",
    ),
    "user_creates_profile_directly": (
        "unlinked_student",
        'INSERT INTO public."user" (user_id, full_name, email, role) '
        "VALUES (gen_random_uuid(), 'X', 'x@example.test', 'teacher')",
    ),
}


@pytest.mark.parametrize("case", WRITES)
def test_clients_cannot_write_core_tables(db: Connection, world: World, case: str):
    """All writes go through the backend; a client token alone changes nothing."""
    actor, sql = WRITES[case]
    params = {
        "me": getattr(world, actor),
        "class_a": world.class_a,
        "class_b": world.class_b,
        "topic_a": world.topic_a,
    }
    used = {name: value for name, value in params.items() if f":{name}" in sql}
    with db_error(db, INSUFFICIENT_PRIVILEGE), act_as_user(db, getattr(world, actor)):
        db.execute(text(sql), used)


def test_service_role_bypasses_rls_for_backend_operations(db: Connection, world: World):
    with as_role(db, "service_role"):
        classes = db.execute(text("SELECT class_id FROM public.class")).scalars()
        assert {world.class_a, world.class_b} <= set(classes)
        db.execute(
            text("INSERT INTO public.topic (class_id, name) VALUES (:c, 'Arrays')"),
            {"c": world.class_b},
        )
