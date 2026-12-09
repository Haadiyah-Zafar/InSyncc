"""Learning materials: one row per uploaded file.

Revision ID: 0006_learning_material
Revises: 0005_background_jobs
Create Date: 2026-12-09
Issue: #27 (P0-07 S4 Supabase Storage and S5 formats/size, approved 3 Nov 2026;
user decisions of 9 Dec 2026: only the candidate-schema fields; an identical
re-upload to the same topic is the same material; delete to replace; the
teacher and enrolled students may read and download)

``learning_material`` has exactly the fields of the candidate schema
(``INSYNC_SCHEMA_INVENTORY.md`` §6): ``material_id``, ``topic_id``, ``title``,
``file_path``, ``status`` (processing, ready, failed) and ``uploaded_at``.

``file_path`` is the object's path in the private ``materials`` bucket:
``<class_id>/<topic_id>/<sha256 of the content>/<file name>``. The content hash
in the path lets the backend find an identical file already uploaded to the
topic without another column, and the path itself is unique.

Access follows topics (0002): clients may only SELECT, and only the class
teacher and enrolled students see a class's materials. Every change goes through
the backend. Deleting a topic deletes its materials (the stored files are removed
by the backend, not by the database).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0006_learning_material"
down_revision: str | None = "0005_background_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = ("processing", "ready", "failed")

ACCESS_SQL = """
REVOKE ALL ON public.learning_material FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.learning_material TO service_role;
ALTER TABLE public.learning_material ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON public.learning_material TO authenticated;
CREATE POLICY learning_material_select_class_readers ON public.learning_material
  FOR SELECT TO authenticated
  USING (insync_private.can_read_class_content(insync_private.topic_class_id(topic_id)));
"""


def upgrade() -> None:
    quoted = ", ".join(f"'{value}'" for value in STATUSES)
    op.execute(f"CREATE TYPE public.material_status AS ENUM ({quoted})")
    op.create_table(
        "learning_material",
        sa.Column(
            "material_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("topic_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*STATUSES, name="material_status", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("material_id", name=op.f("pk_learning_material")),
        sa.ForeignKeyConstraint(
            ["topic_id"],
            ["topic.topic_id"],
            name=op.f("fk_learning_material_topic_id_topic"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("file_path", name=op.f("uq_learning_material_file_path")),
    )
    op.create_index(
        op.f("ix_learning_material_topic_id"), "learning_material", ["topic_id"]
    )
    execute_script(ACCESS_SQL)


def downgrade() -> None:
    op.drop_table("learning_material")
    op.execute("DROP TYPE public.material_status")
