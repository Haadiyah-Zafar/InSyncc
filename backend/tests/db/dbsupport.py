"""Helpers for the database tests (issue #16); fixtures live in conftest.py."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from app.config import ENV_FILE
from app.db.access import act_as_user
from app.db.models import Class, ClassMember, Concept, LearningSession, Topic, User
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, Connection, Engine, create_engine, insert, pool, text
from sqlalchemy.exc import DBAPIError

BACKEND = Path(__file__).resolve().parents[2]
COMPAT_SQL = Path(__file__).with_name("supabase_compat.sql")
REQUIRED_PREFIX = "insync_test"

# PostgreSQL error codes used in assertions.
INSUFFICIENT_PRIVILEGE = "42501"
CHECK_VIOLATION = "23514"
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"
INVALID_TEXT_REPRESENTATION = "22P02"


class DatabaseTestSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INSYNC_",
        env_file=ENV_FILE,
        extra="ignore",
        hide_input_in_errors=True,
    )
    test_database_url: SecretStr | None = None


def _libpq_conninfo(url: URL) -> str:
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def recreate_database(url: URL) -> Engine:
    """Drop and create ``url.database`` and apply the test-only Supabase shim."""
    name = url.database or ""
    if not name.startswith(REQUIRED_PREFIX):
        pytest.fail(
            f"Refusing to recreate a database not named {REQUIRED_PREFIX}*: "
            "check INSYNC_TEST_DATABASE_URL"
        )
    admin = _libpq_conninfo(url.set(database="postgres"))
    with psycopg.connect(admin, autocommit=True) as connection:
        connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        connection.execute(f'CREATE DATABASE "{name}"')
    with psycopg.connect(_libpq_conninfo(url), autocommit=True) as connection:
        # No parameters: psycopg sends the whole script with the simple protocol.
        connection.execute(COMPAT_SQL.read_text(encoding="utf-8"))
    return create_engine(url, poolclass=pool.NullPool)


def run_alembic(engine: Engine, direction: str, target: str) -> None:
    with engine.connect() as connection:
        config = Config(str(BACKEND / "alembic.ini"))
        config.attributes["connection"] = connection
        getattr(command, direction)(config, target)
        connection.commit()


@contextmanager
def db_error(connection: Connection, sqlstate: str) -> Iterator[None]:
    """Expect a database error inside a savepoint, keeping the test transaction."""
    savepoint = connection.begin_nested()
    with pytest.raises(DBAPIError) as raised:
        yield
    savepoint.rollback()
    assert raised.value.orig.sqlstate == sqlstate


@contextmanager
def as_role(connection: Connection, role: str) -> Iterator[None]:
    """Switch to a Supabase API role without any user claims."""
    connection.execute(text(f"SET LOCAL ROLE {role}"))
    yield
    connection.execute(text("RESET ROLE"))


def read_ids(
    connection: Connection, user_id: uuid.UUID, table: str, column: str
) -> set[uuid.UUID]:
    with act_as_user(connection, user_id):
        rows = connection.execute(text(f"SELECT {column} FROM public.{table}"))
        return {row[0] for row in rows}


@dataclass(frozen=True)
class World:
    """Two classes with synthetic people; see :func:`world` for the layout."""

    teacher_a: uuid.UUID
    teacher_b: uuid.UUID
    enrolled_a: uuid.UUID
    pending_a: uuid.UUID
    declined_a: uuid.UUID
    enrolled_b: uuid.UUID
    unlinked_student: uuid.UUID
    class_a: uuid.UUID
    class_b: uuid.UUID
    topic_a: uuid.UUID
    topic_b: uuid.UUID
    concept_a: uuid.UUID
    concept_b: uuid.UUID
    session_a: uuid.UUID
    session_b: uuid.UUID


def insert_world(connection: Connection) -> World:
    ids = {name: uuid.uuid4() for name in World.__dataclass_fields__}
    w = World(**ids)
    now = datetime.now(UTC)
    teachers = (w.teacher_a, w.teacher_b)
    students = (
        w.enrolled_a,
        w.pending_a,
        w.declined_a,
        w.enrolled_b,
        w.unlinked_student,
    )
    connection.execute(
        insert(User),
        [
            {
                "user_id": user_id,
                "full_name": f"Synthetic {role} {index}",
                "email": f"{role}-{index}-{user_id.hex[:8]}@example.test",
                "role": role,
            }
            for role, group in (("teacher", teachers), ("student", students))
            for index, user_id in enumerate(group)
        ],
    )
    connection.execute(
        insert(Class),
        [
            {
                "class_id": class_id,
                "teacher_id": teacher_id,
                "name": f"Programming Fundamentals {label}",
                "join_code": f"PF-{label}-{class_id.hex[:6]}",
                "status": "active",
            }
            for class_id, teacher_id, label in (
                (w.class_a, w.teacher_a, "A"),
                (w.class_b, w.teacher_b, "B"),
            )
        ],
    )
    memberships = (
        (w.class_a, w.enrolled_a, "enrolled", now),
        (w.class_a, w.pending_a, "pending", None),
        (w.class_a, w.declined_a, "declined", None),
        (w.class_b, w.enrolled_b, "enrolled", now),
    )
    connection.execute(
        insert(ClassMember),
        [
            {"class_id": c, "student_id": s, "status": status, "joined_at": joined}
            for c, s, status, joined in memberships
        ],
    )
    topics = (
        (w.topic_a, w.class_a, "Loops", None),
        (w.topic_b, w.class_b, "Recursion", "Base and recursive cases"),
    )
    connection.execute(
        insert(Topic),
        [
            {"topic_id": t, "class_id": c, "name": name, "description": description}
            for t, c, name, description in topics
        ],
    )
    concepts = (
        (w.concept_a, w.topic_a, "for loop"),
        (w.concept_b, w.topic_b, "base case"),
    )
    connection.execute(
        insert(Concept),
        [{"concept_id": c, "topic_id": t, "name": name} for c, t, name in concepts],
    )
    sessions = (
        (w.session_a, w.topic_a, "active", now, None),
        (w.session_b, w.topic_b, "ended", now - timedelta(hours=1), now),
    )
    connection.execute(
        insert(LearningSession),
        [
            {
                "session_id": session_id,
                "topic_id": topic_id,
                "status": status,
                "started_at": started,
                "ended_at": ended,
            }
            for session_id, topic_id, status, started, ended in sessions
        ],
    )
    return w
