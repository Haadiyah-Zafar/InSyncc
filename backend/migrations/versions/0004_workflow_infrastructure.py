"""Workflow runs, review pauses and LangGraph checkpoints.

Revision ID: 0004_workflow_infrastructure
Revises: 0003_profile_from_signup
Create Date: 2026-12-08
Issue: #17 (Q01 approved 9 Nov 2026: checkpoint after every graph step, in
Postgres; S16 job table approved in P0-07; decisions 8 Dec 2026: LangGraph's
Postgres saver, a review table, the S16 job table created in #17)

- ``public.job`` (S16): one row per workflow run; ``job_id`` is the LangGraph
  thread ID. A unique ``idempotency_key`` makes a repeated event find the same run.
- ``public.workflow_review``: a run paused for a human decision, with who may
  decide it (class teacher or learner) and the recorded decision.
- Schema ``insync_graph``: the tables of ``langgraph-checkpoint-postgres`` 3.2.1,
  frozen here (``CHECKPOINT_MIGRATIONS``). Its own migration counter is filled in,
  so the saver's ``setup()`` is never needed at runtime. A test compares this copy
  with the installed package, so an upgrade that changes the tables fails loudly.

Deny by default, like 0001: client grants are revoked, RLS is enabled with no
policies, and ``insync_graph`` is not usable by ``anon`` or ``authenticated``.
Only the backend reads or writes these tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0004_workflow_infrastructure"
down_revision: str | None = "0003_profile_from_signup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS = {
    "job_status": ("pending", "running", "paused_for_review", "failed", "completed"),
    "workflow_reviewer_role": ("teacher", "learner"),
    "workflow_review_status": ("pending", "decided"),
}

CHECKPOINT_SCHEMA = "insync_graph"

# langgraph-checkpoint-postgres 3.2.1 ``MIGRATIONS``, applied in order. The index
# statements drop CONCURRENTLY, which cannot run inside a migration transaction.
CHECKPOINT_MIGRATIONS = (
    """CREATE TABLE IF NOT EXISTS checkpoint_migrations (
    v INTEGER PRIMARY KEY
)""",
    """CREATE TABLE IF NOT EXISTS checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    type TEXT,
    checkpoint JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
)""",
    """CREATE TABLE IF NOT EXISTS checkpoint_blobs (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    blob BYTEA,
    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
)""",
    """CREATE TABLE IF NOT EXISTS checkpoint_writes (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    channel TEXT NOT NULL,
    type TEXT,
    blob BYTEA NOT NULL,
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
)""",
    "ALTER TABLE checkpoint_blobs ALTER COLUMN blob DROP not null",
    "SELECT 1",
    "CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints(thread_id)",
    "CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx "
    "ON checkpoint_blobs(thread_id)",
    "CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx "
    "ON checkpoint_writes(thread_id)",
    "ALTER TABLE checkpoint_writes ADD COLUMN IF NOT EXISTS task_path TEXT "
    "NOT NULL DEFAULT ''",
)

LOCKDOWN_SQL = f"""
REVOKE ALL ON public.job, public.workflow_review FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.job, public.workflow_review TO service_role;
ALTER TABLE public.job ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workflow_review ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON SCHEMA {CHECKPOINT_SCHEMA} FROM PUBLIC, anon, authenticated;
REVOKE ALL ON ALL TABLES IN SCHEMA {CHECKPOINT_SCHEMA} FROM PUBLIC, anon, authenticated;
"""


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _uuid(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=nullable)


def _timestamp(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    for name, values in ENUMS.items():
        quoted = ", ".join(f"'{value}'" for value in values)
        op.execute(f"CREATE TYPE public.{name} AS ENUM ({quoted})")

    op.create_table(
        "job",
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", _enum("job_status"), nullable=False),
        _timestamp("lease_expires_at"),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_job")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_job_idempotency_key")),
        sa.CheckConstraint("attempts >= 0", name=op.f("ck_job_attempts_not_negative")),
    )

    op.create_table(
        "workflow_review",
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        _uuid("job_id"),
        sa.Column("review_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("reviewer_role", _enum("workflow_reviewer_role"), nullable=False),
        _uuid("class_id", nullable=True),
        _uuid("learner_id", nullable=True),
        sa.Column("status", _enum("workflow_review_status"), nullable=False),
        sa.Column("decision", sa.Text(), nullable=True),
        sa.Column("decision_payload", postgresql.JSONB(), nullable=True),
        sa.Column("decision_key", sa.Text(), nullable=True),
        _uuid("decided_by", nullable=True),
        _timestamp("decided_at"),
        _created_at(),
        sa.PrimaryKeyConstraint("review_id", name=op.f("pk_workflow_review")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job.job_id"],
            name=op.f("fk_workflow_review_job_id_job"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["class_id"],
            ["class.class_id"],
            name=op.f("fk_workflow_review_class_id_class"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["learner_id"],
            ["user.user_id"],
            name=op.f("fk_workflow_review_learner_id_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["user.user_id"],
            name=op.f("fk_workflow_review_decided_by_user"),
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "job_id", "review_key", name=op.f("uq_workflow_review_job_id")
        ),
        sa.CheckConstraint(
            "reviewer_role <> 'teacher' OR class_id IS NOT NULL",
            name=op.f("ck_workflow_review_teacher_review_has_class"),
        ),
        sa.CheckConstraint(
            "reviewer_role <> 'learner' OR learner_id IS NOT NULL",
            name=op.f("ck_workflow_review_learner_review_has_learner"),
        ),
        sa.CheckConstraint(
            "(status = 'decided') = (decision IS NOT NULL AND decided_by IS NOT NULL "
            "AND decided_at IS NOT NULL AND decision_key IS NOT NULL)",
            name=op.f("ck_workflow_review_decision_matches_status"),
        ),
    )
    for column in ("job_id", "class_id", "learner_id"):
        op.create_index(
            op.f(f"ix_workflow_review_{column}"), "workflow_review", [column]
        )

    op.execute(f"CREATE SCHEMA {CHECKPOINT_SCHEMA}")
    # The saver's SQL names its tables without a schema, exactly as it will at
    # runtime (its connections use search_path = insync_graph).
    op.execute(f"SET LOCAL search_path TO {CHECKPOINT_SCHEMA}")
    for statement in CHECKPOINT_MIGRATIONS:
        op.execute(statement)
    # Record every saver migration as applied, as its setup() would.
    op.execute(
        "INSERT INTO checkpoint_migrations (v) "
        f"SELECT generate_series(0, {len(CHECKPOINT_MIGRATIONS) - 1})"
    )
    op.execute("RESET search_path")
    execute_script(LOCKDOWN_SQL)


def downgrade() -> None:
    op.execute(f"DROP SCHEMA {CHECKPOINT_SCHEMA} CASCADE")
    op.drop_table("workflow_review")
    op.drop_table("job")
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE public.{name}")
