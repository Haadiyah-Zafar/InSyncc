"""Core table integrity rules, run as the backend (table owner)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from app.db.base import Base
from dbsupport import (
    CHECK_VIOLATION,
    FOREIGN_KEY_VIOLATION,
    INVALID_TEXT_REPRESENTATION,
    UNIQUE_VIOLATION,
    World,
    db_error,
)
from sqlalchemy import Connection, text

pytestmark = pytest.mark.db


def scalar(db: Connection, sql: str, **params):
    return db.execute(text(sql), params).scalar_one()


def rows_for(db: Connection, table: str, column: str, value: uuid.UUID) -> int:
    sql = f"SELECT count(*) FROM public.{table} WHERE {column} = :value"
    return scalar(db, sql, value=value)


def test_models_match_migrated_schema(db: Connection):
    context = MigrationContext.configure(db, opts={"compare_type": True})
    assert compare_metadata(context, Base.metadata) == []


def test_class_owner_must_be_a_teacher(db: Connection, world: World):
    with db_error(db, CHECK_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.class (teacher_id, name, join_code, status) "
                "VALUES (:t, 'X', 'JOIN-X', 'active')"
            ),
            {"t": world.enrolled_a},
        )
    with db_error(db, CHECK_VIOLATION):
        db.execute(
            text("UPDATE public.class SET teacher_id = :s WHERE class_id = :c"),
            {"s": world.unlinked_student, "c": world.class_a},
        )


def test_class_member_must_be_a_student(db: Connection, world: World):
    with db_error(db, CHECK_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.class_member (class_id, student_id, status) "
                "VALUES (:c, :t, 'pending')"
            ),
            {"c": world.class_a, "t": world.teacher_b},
        )


def test_role_cannot_change_while_linked(db: Connection, world: World):
    update_role = text(
        'UPDATE public."user" SET role = CAST(:role AS user_role) WHERE user_id = :u'
    )
    with db_error(db, CHECK_VIOLATION):
        db.execute(update_role, {"role": "student", "u": world.teacher_a})
    with db_error(db, CHECK_VIOLATION):
        db.execute(update_role, {"role": "teacher", "u": world.declined_a})
    # Seeded teacher accounts are set up by the backend (P0-03 A1); a user with no
    # class links may change role.
    db.execute(update_role, {"role": "teacher", "u": world.unlinked_student})
    role_sql = 'SELECT role::text FROM public."user" WHERE user_id = :u'
    assert scalar(db, role_sql, u=world.unlinked_student) == "teacher"


@pytest.mark.parametrize(
    ("status", "has_joined_at"),
    [("enrolled", False), ("pending", True), ("declined", True)],
)
def test_joined_at_is_set_exactly_when_enrolled(
    db: Connection, world: World, status: str, has_joined_at: bool
):
    with db_error(db, CHECK_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.class_member "
                "(class_id, student_id, status, joined_at) VALUES "
                "(:c, :s, CAST(:status AS class_member_status), :joined)"
            ),
            {
                "c": world.class_b,
                "s": world.unlinked_student,
                "status": status,
                "joined": datetime.now(UTC) if has_joined_at else None,
            },
        )


@pytest.mark.parametrize(
    ("status", "end_offset_hours"),
    [
        ("ended", None),  # ended without an end time
        ("active", 1),  # end time on an active session
        ("ended", -1),  # ends before it starts
    ],
)
def test_session_end_rules(
    db: Connection, world: World, status: str, end_offset_hours: int | None
):
    started = datetime.now(UTC)
    ended = None
    if end_offset_hours is not None:
        ended = started + timedelta(hours=end_offset_hours)
    with db_error(db, CHECK_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.learning_session "
                "(topic_id, status, started_at, ended_at) VALUES "
                "(:t, CAST(:status AS learning_session_status), :started, :ended)"
            ),
            {"t": world.topic_a, "status": status, "started": started, "ended": ended},
        )


def test_unique_email_join_code_and_membership(db: Connection, world: World):
    email = scalar(
        db, 'SELECT email FROM public."user" WHERE user_id = :u', u=world.teacher_a
    )
    with db_error(db, UNIQUE_VIOLATION):
        db.execute(
            text(
                'INSERT INTO public."user" (user_id, full_name, email, role) '
                "VALUES (:id, 'Copy', :email, 'student')"
            ),
            {"id": uuid.uuid4(), "email": email},
        )
    code = scalar(
        db, "SELECT join_code FROM public.class WHERE class_id = :c", c=world.class_a
    )
    with db_error(db, UNIQUE_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.class (teacher_id, name, join_code, status) "
                "VALUES (:t, 'Copy', :code, 'active')"
            ),
            {"t": world.teacher_b, "code": code},
        )
    with db_error(db, UNIQUE_VIOLATION):
        db.execute(
            text(
                "INSERT INTO public.class_member (class_id, student_id, status) "
                "VALUES (:c, :s, 'pending')"
            ),
            {"c": world.class_a, "s": world.pending_a},
        )


def test_unknown_enum_value_is_rejected(db: Connection):
    with db_error(db, INVALID_TEXT_REPRESENTATION):
        db.execute(
            text(
                'INSERT INTO public."user" (user_id, full_name, email, role) '
                "VALUES (:id, 'Synthetic', 'admin@example.test', 'admin')"
            ),
            {"id": uuid.uuid4()},
        )


def test_dissolving_a_class_deletes_its_data_and_keeps_the_teacher(
    db: Connection, world: World
):
    db.execute(
        text("DELETE FROM public.class WHERE class_id = :c"), {"c": world.class_a}
    )

    assert rows_for(db, "class_member", "class_id", world.class_a) == 0
    assert rows_for(db, "topic", "class_id", world.class_a) == 0
    assert rows_for(db, "concept", "topic_id", world.topic_a) == 0
    assert rows_for(db, "learning_session", "topic_id", world.topic_a) == 0
    # P0-07 S15: the teacher account stays, and the other class is untouched.
    assert rows_for(db, '"user"', "user_id", world.teacher_a) == 1
    assert rows_for(db, "class_member", "class_id", world.class_b) == 1
    assert rows_for(db, "learning_session", "topic_id", world.topic_b) == 1


def test_deleting_a_linked_user_is_refused(db: Connection, world: World):
    delete_user = text('DELETE FROM public."user" WHERE user_id = :u')
    for user_id in (world.teacher_a, world.enrolled_a):
        with db_error(db, FOREIGN_KEY_VIOLATION):
            db.execute(delete_user, {"u": user_id})
    db.execute(delete_user, {"u": world.unlinked_student})
    assert rows_for(db, '"user"', "user_id", world.unlinked_student) == 0
