"""Background execution: job owner, input, retry timing and cancellation.

Revision ID: 0005_background_jobs
Revises: 0004_workflow_infrastructure
Create Date: 2026-12-09
Issue: #19 (P0-07 S7: Postgres job table and a worker inside the backend; S10:
job lease and idempotency key. User decisions of 9 Dec 2026, beyond the S16
columns: 3 automatic attempts then a manual retry, a ``cancelled`` state, owner
and class columns for the status API, and a payload column for the job input)

- ``job_status`` gains ``cancelled``.
- ``job.requested_by`` (the event's actor) and ``job.class_id``: the requester
  and the class teacher may see, cancel or retry the job.
- ``job.payload``: the event the job runs. Only the backend reads it; the API
  never returns it.
- ``job.run_after``: an automatic retry waits until then (1 minute, then 5).
- ``job.last_error_code``: the safe code of the latest failure, for diagnosis.
- ``ix_job_due`` on ``(status, run_after)`` for the worker's claim query.

``job`` keeps 0004's deny-by-default access: clients have no grants and RLS has
no policies. The new columns are NOT NULL where every job has a value, so the
upgrade needs an empty ``job`` table (jobs made before #19 have no owner); the
pilot has no hosted jobs yet. The downgrade turns cancelled jobs into failed
ones, because the older type has no ``cancelled``.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0005_background_jobs"
down_revision: str | None = "0004_workflow_infrastructure"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = ("pending", "running", "paused_for_review", "failed", "completed")

DOWNGRADE_STATUS_SQL = f"""
UPDATE public.job SET status = 'failed' WHERE status = 'cancelled';
ALTER TYPE public.job_status RENAME TO job_status_0005;
CREATE TYPE public.job_status AS ENUM ({", ".join(f"'{s}'" for s in OLD_STATUSES)});
ALTER TABLE public.job
  ALTER COLUMN status TYPE public.job_status USING status::text::public.job_status;
DROP TYPE public.job_status_0005;
"""


def upgrade() -> None:
    # Allowed in a transaction (PostgreSQL 12+); the value is not used here.
    op.execute("ALTER TYPE public.job_status ADD VALUE 'cancelled'")
    op.add_column(
        "job",
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=False),
    )
    op.add_column(
        "job", sa.Column("class_id", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.add_column("job", sa.Column("payload", postgresql.JSONB(), nullable=False))
    op.add_column(
        "job", sa.Column("run_after", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("job", sa.Column("last_error_code", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_job_requested_by_user"),
        "job",
        "user",
        ["requested_by"],
        ["user_id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_job_class_id_class"),
        "job",
        "class",
        ["class_id"],
        ["class_id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_job_requested_by"), "job", ["requested_by"])
    op.create_index(op.f("ix_job_class_id"), "job", ["class_id"])
    op.create_index("ix_job_due", "job", ["status", "run_after"])


def downgrade() -> None:
    op.drop_index("ix_job_due", table_name="job")
    op.drop_index(op.f("ix_job_class_id"), table_name="job")
    op.drop_index(op.f("ix_job_requested_by"), table_name="job")
    op.drop_constraint(op.f("fk_job_class_id_class"), "job", type_="foreignkey")
    op.drop_constraint(op.f("fk_job_requested_by_user"), "job", type_="foreignkey")
    for column in ("last_error_code", "run_after", "payload", "class_id"):
        op.drop_column("job", column)
    op.drop_column("job", "requested_by")
    execute_script(DOWNGRADE_STATUS_SQL)
