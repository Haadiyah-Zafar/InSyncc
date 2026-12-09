"""Tutoring: learner context, sessions, interactions, messages and teacher flags.

Revision ID: 0008_tutoring
Revises: 0007_material_chunk
Create Date: 2026-12-09
Issue: #30 (P0-02 Q01 scope A3: learner context per student, topic and class;
P0-08 S9: a separate tutoring session with an optional class-session link;
P0-05 F/G: levels 1-3, counters, missing-material flag, history kept with the
session. User decisions of 9 Dec 2026: multiple-choice check questions marked
exactly on the server; new students start at level 1; a message table and a
teacher-flag table)

- ``learner_context``: the candidate fields (``quiz_difficulty``,
  ``explanation_level``, ``tutoring_summary``) keyed by student, topic and class
  (A3), one row per key. Other agents add their fields in their own issues.
- ``tutoring_session`` (S9) plus the session's current ``level`` and
  ``correct_streak``, which the P0-05 F rules update and reset per session.
- ``tutoring_interaction``: the candidate fields, linked to its session, plus
  the multiple-choice check question. ``check_answer`` (the correct option) is
  read by the backend only and never returned before the student answers.
  ``concept_id`` is nullable: the concept of a free question is not detected
  in #30.
- ``tutoring_message``: each student question and tutor reply (P0-05 G history).
- ``tutoring_flag``: "the material does not cover this" for the class teacher
  (P0-05 G); it never labels the learner off-topic.

All five are backend-only: no client grants, RLS on with no policies (like
``job``). The API enforces who sees what.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0008_tutoring"
down_revision: str | None = "0007_material_chunk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "learner_context",
    "tutoring_session",
    "tutoring_interaction",
    "tutoring_message",
    "tutoring_flag",
)
ENUMS = {
    "quiz_difficulty": ("easy", "medium", "hard"),
    "tutoring_message_role": ("student", "tutor"),
}


def _uuid(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=nullable)


def _pk(name: str) -> sa.Column:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        nullable=False,
        server_default=sa.text("gen_random_uuid()"),
    )


def _now(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )


def _fk(column: str, table: str, target: str, ondelete: str, source: str):
    return sa.ForeignKeyConstraint(
        [column],
        [f"{table}.{target}"],
        name=op.f(f"fk_{source}_{column}_{table}"),
        ondelete=ondelete,
    )


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def upgrade() -> None:
    for name, values in ENUMS.items():
        quoted = ", ".join(f"'{value}'" for value in values)
        op.execute(f"CREATE TYPE public.{name} AS ENUM ({quoted})")

    op.create_table(
        "learner_context",
        _pk("context_id"),
        _uuid("student_id"),
        _uuid("topic_id"),
        _uuid("class_id"),
        sa.Column(
            "quiz_difficulty",
            _enum("quiz_difficulty"),
            nullable=False,
            server_default="easy",
        ),
        sa.Column(
            "explanation_level", sa.SmallInteger(), nullable=False, server_default="1"
        ),
        sa.Column("tutoring_summary", sa.Text(), nullable=True),
        _now("updated_at"),
        sa.PrimaryKeyConstraint("context_id", name=op.f("pk_learner_context")),
        _fk("student_id", "user", "user_id", "CASCADE", "learner_context"),
        _fk("topic_id", "topic", "topic_id", "CASCADE", "learner_context"),
        _fk("class_id", "class", "class_id", "CASCADE", "learner_context"),
        sa.UniqueConstraint(
            "student_id",
            "topic_id",
            "class_id",
            name=op.f("uq_learner_context_student_id"),
        ),
        sa.CheckConstraint(
            "explanation_level BETWEEN 1 AND 3",
            name=op.f("ck_learner_context_level_range"),
        ),
    )

    op.create_table(
        "tutoring_session",
        _pk("tutoring_session_id"),
        _uuid("context_id"),
        _uuid("topic_id"),
        _uuid("class_session_id", nullable=True),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column(
            "correct_streak", sa.SmallInteger(), nullable=False, server_default="0"
        ),
        _now("started_at"),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint(
            "tutoring_session_id", name=op.f("pk_tutoring_session")
        ),
        _fk(
            "context_id", "learner_context", "context_id", "CASCADE", "tutoring_session"
        ),
        _fk("topic_id", "topic", "topic_id", "CASCADE", "tutoring_session"),
        _fk(
            "class_session_id",
            "learning_session",
            "session_id",
            "SET NULL",
            "tutoring_session",
        ),
        sa.CheckConstraint(
            "level BETWEEN 1 AND 3", name=op.f("ck_tutoring_session_level_range")
        ),
        sa.CheckConstraint(
            "correct_streak BETWEEN 0 AND 1",
            name=op.f("ck_tutoring_session_streak_range"),
        ),
    )

    op.create_table(
        "tutoring_interaction",
        _pk("interaction_id"),
        _uuid("context_id"),
        _uuid("tutoring_session_id"),
        _uuid("concept_id", nullable=True),
        sa.Column("explanation_level", sa.SmallInteger(), nullable=False),
        sa.Column("repeated_confusion", sa.Boolean(), nullable=False),
        sa.Column("check_question", postgresql.JSONB(), nullable=False),
        sa.Column("check_answer", sa.SmallInteger(), nullable=False),
        sa.Column("check_selected", sa.SmallInteger(), nullable=True),
        sa.Column("check_correct", sa.Boolean(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        _now("created_at"),
        sa.PrimaryKeyConstraint("interaction_id", name=op.f("pk_tutoring_interaction")),
        _fk(
            "context_id",
            "learner_context",
            "context_id",
            "CASCADE",
            "tutoring_interaction",
        ),
        _fk(
            "tutoring_session_id",
            "tutoring_session",
            "tutoring_session_id",
            "CASCADE",
            "tutoring_interaction",
        ),
        _fk("concept_id", "concept", "concept_id", "SET NULL", "tutoring_interaction"),
        sa.CheckConstraint(
            "explanation_level BETWEEN 1 AND 3",
            name=op.f("ck_tutoring_interaction_level_range"),
        ),
    )

    op.create_table(
        "tutoring_message",
        _pk("message_id"),
        _uuid("tutoring_session_id"),
        sa.Column("role", _enum("tutoring_message_role"), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("normalized_question", sa.Text(), nullable=True),
        _uuid("interaction_id", nullable=True),
        _now("created_at"),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_tutoring_message")),
        _fk(
            "tutoring_session_id",
            "tutoring_session",
            "tutoring_session_id",
            "CASCADE",
            "tutoring_message",
        ),
        _fk(
            "interaction_id",
            "tutoring_interaction",
            "interaction_id",
            "SET NULL",
            "tutoring_message",
        ),
    )

    op.create_table(
        "tutoring_flag",
        _pk("flag_id"),
        _uuid("class_id"),
        _uuid("topic_id"),
        _uuid("tutoring_session_id"),
        _uuid("student_id"),
        sa.Column("question", sa.Text(), nullable=False),
        _now("created_at"),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("flag_id", name=op.f("pk_tutoring_flag")),
        _fk("class_id", "class", "class_id", "CASCADE", "tutoring_flag"),
        _fk("topic_id", "topic", "topic_id", "CASCADE", "tutoring_flag"),
        _fk(
            "tutoring_session_id",
            "tutoring_session",
            "tutoring_session_id",
            "CASCADE",
            "tutoring_flag",
        ),
        _fk("student_id", "user", "user_id", "CASCADE", "tutoring_flag"),
    )

    for table, column in (
        ("tutoring_session", "context_id"),
        ("tutoring_interaction", "tutoring_session_id"),
        ("tutoring_message", "tutoring_session_id"),
        ("tutoring_flag", "class_id"),
    ):
        op.create_index(op.f(f"ix_{table}_{column}"), table, [column])

    names = ", ".join(f"public.{table}" for table in TABLES)
    execute_script(
        f"""
REVOKE ALL ON {names} FROM PUBLIC, anon, authenticated;
GRANT ALL ON {names} TO service_role;
"""
        + "".join(
            f"ALTER TABLE public.{t} ENABLE ROW LEVEL SECURITY;\n" for t in TABLES
        )
    )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE public.{name}")
