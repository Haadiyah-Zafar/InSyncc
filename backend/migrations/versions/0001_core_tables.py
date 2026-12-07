"""Core identity, class, topic, concept and learning-session tables.

Revision ID: 0001_core_tables
Revises:
Create Date: 2026-12-07
Issue: #16 (schema approved in #9, P0-08 S1, S2, S19; enrollment P0-03 B3;
class dissolution P0-07 S15)

Integrity rules beyond the dictionary columns:
- ``joined_at`` is set exactly when a membership is ``enrolled`` ("set once enrolled").
- ``ended_at`` is set exactly when a session is ``ended`` and is not before the start.
- A class owner must have the teacher role and a class member the student role
  (P0-03 A: roles come from seeded accounts and cannot be self-granted). A user's
  role cannot change while it would break either rule.
- Deny by default: Supabase grants new public tables to ``anon`` and
  ``authenticated``. This revision revokes those grants (including on Alembic's
  ``alembic_version`` table) and enables row-level security with no policies, so
  no revision state exposes a table to clients.
  0002 adds the approved read policies.
- Deleting a class deletes its memberships, topics, concepts and sessions (S15).
  Deleting a user who owns a class or has a membership is refused: user deletion
  is not specified yet.

``user.user_id`` equals the Supabase Auth user ID (S1). There is deliberately no
foreign key to ``auth.users``: the same migrations must run on a plain test
database, and profile synchronization belongs to #21.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0001_core_tables"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS = {
    "user_role": ("student", "teacher"),
    "class_status": ("active", "archived"),
    "class_member_status": ("pending", "enrolled", "declined"),
    "learning_session_status": ("active", "ended"),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _uuid_pk(name: str) -> sa.Column:
    return sa.Column(
        name,
        postgresql.UUID(as_uuid=True),
        nullable=False,
        server_default=sa.text("gen_random_uuid()"),
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


ROLE_INTEGRITY_SQL = """
CREATE SCHEMA insync_private;
REVOKE ALL ON SCHEMA insync_private FROM PUBLIC;

CREATE FUNCTION insync_private.require_user_role(p_user_id uuid, p_role public.user_role,
                                                 p_column text)
RETURNS void
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public."user" u WHERE u.user_id = p_user_id AND u.role = p_role
  ) THEN
    RAISE EXCEPTION '% must reference a user with role %', p_column, p_role
      USING ERRCODE = 'check_violation';
  END IF;
END;
$$;

CREATE FUNCTION insync_private.class_owner_is_teacher()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  PERFORM insync_private.require_user_role(NEW.teacher_id, 'teacher', 'class.teacher_id');
  RETURN NEW;
END;
$$;

CREATE FUNCTION insync_private.class_member_is_student()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  PERFORM insync_private.require_user_role(NEW.student_id, 'student',
                                           'class_member.student_id');
  RETURN NEW;
END;
$$;

CREATE FUNCTION insync_private.role_change_keeps_integrity()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
  IF NEW.role <> 'teacher' AND EXISTS (
    SELECT 1 FROM public.class c WHERE c.teacher_id = NEW.user_id
  ) THEN
    RAISE EXCEPTION 'user.role cannot leave teacher while the user owns a class'
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.role <> 'student' AND EXISTS (
    SELECT 1 FROM public.class_member m WHERE m.student_id = NEW.user_id
  ) THEN
    RAISE EXCEPTION 'user.role cannot leave student while the user has a class membership'
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END;
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA insync_private FROM PUBLIC;

CREATE TRIGGER class_owner_is_teacher
  BEFORE INSERT OR UPDATE OF teacher_id ON public.class
  FOR EACH ROW EXECUTE FUNCTION insync_private.class_owner_is_teacher();

CREATE TRIGGER class_member_is_student
  BEFORE INSERT OR UPDATE OF student_id ON public.class_member
  FOR EACH ROW EXECUTE FUNCTION insync_private.class_member_is_student();

CREATE TRIGGER role_change_keeps_integrity
  BEFORE UPDATE OF role ON public."user"
  FOR EACH ROW WHEN (OLD.role IS DISTINCT FROM NEW.role)
  EXECUTE FUNCTION insync_private.role_change_keeps_integrity();
"""


CORE_TABLES = ", ".join(
    f"public.{table}"
    for table in (
        '"user"',
        "class",
        "class_member",
        "topic",
        "concept",
        "learning_session",
    )
)

# Alembic creates its version table in public before the first revision runs, so it
# also receives Supabase's default client grants. Clients must not read or change it.
LOCKDOWN_SQL = f"""
REVOKE ALL ON public.alembic_version FROM PUBLIC, anon, authenticated;
REVOKE ALL ON {CORE_TABLES} FROM PUBLIC, anon, authenticated;
GRANT ALL ON {CORE_TABLES} TO service_role;
ALTER TABLE public."user" ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.class ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.class_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.topic ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.concept ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.learning_session ENABLE ROW LEVEL SECURITY;
"""


def upgrade() -> None:
    for name, values in ENUMS.items():
        quoted = ", ".join(f"'{value}'" for value in values)
        op.execute(f"CREATE TYPE public.{name} AS ENUM ({quoted})")

    op.create_table(
        "user",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("role", _enum("user_role"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user")),
        sa.UniqueConstraint("email", name=op.f("uq_user_email")),
    )

    op.create_table(
        "class",
        _uuid_pk("class_id"),
        sa.Column("teacher_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("join_code", sa.Text(), nullable=False),
        sa.Column("status", _enum("class_status"), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("class_id", name=op.f("pk_class")),
        sa.ForeignKeyConstraint(
            ["teacher_id"],
            ["user.user_id"],
            name=op.f("fk_class_teacher_id_user"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("join_code", name=op.f("uq_class_join_code")),
    )
    op.create_index(op.f("ix_class_teacher_id"), "class", ["teacher_id"])

    op.create_table(
        "class_member",
        sa.Column("class_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", _enum("class_member_status"), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("class_id", "student_id", name=op.f("pk_class_member")),
        sa.ForeignKeyConstraint(
            ["class_id"],
            ["class.class_id"],
            name=op.f("fk_class_member_class_id_class"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["user.user_id"],
            name=op.f("fk_class_member_student_id_user"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "(status = 'enrolled') = (joined_at IS NOT NULL)",
            name=op.f("ck_class_member_joined_at_matches_status"),
        ),
    )
    op.create_index(op.f("ix_class_member_student_id"), "class_member", ["student_id"])

    op.create_table(
        "topic",
        _uuid_pk("topic_id"),
        sa.Column("class_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("topic_id", name=op.f("pk_topic")),
        sa.ForeignKeyConstraint(
            ["class_id"],
            ["class.class_id"],
            name=op.f("fk_topic_class_id_class"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_topic_class_id"), "topic", ["class_id"])

    op.create_table(
        "concept",
        _uuid_pk("concept_id"),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("concept_id", name=op.f("pk_concept")),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topic.topic_id"],
            name=op.f("fk_concept_topic_id_topic"),
            ondelete="CASCADE",
        ),
    )
    op.create_index(op.f("ix_concept_topic_id"), "concept", ["topic_id"])

    op.create_table(
        "learning_session",
        _uuid_pk("session_id"),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", _enum("learning_session_status"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("session_id", name=op.f("pk_learning_session")),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topic.topic_id"],
            name=op.f("fk_learning_session_topic_id_topic"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "(status = 'ended') = (ended_at IS NOT NULL)",
            name=op.f("ck_learning_session_ended_at_matches_status"),
        ),
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= started_at",
            name=op.f("ck_learning_session_ended_after_start"),
        ),
    )
    op.create_index(
        op.f("ix_learning_session_topic_id"), "learning_session", ["topic_id"]
    )

    execute_script(ROLE_INTEGRITY_SQL)
    execute_script(LOCKDOWN_SQL)


def downgrade() -> None:
    # Dropping the tables drops their triggers; the schema holds only #16 functions.
    for table in ("learning_session", "concept", "topic", "class_member", "class"):
        op.drop_table(table)
    op.drop_table("user")
    op.execute("DROP SCHEMA insync_private CASCADE")
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE public.{name}")
