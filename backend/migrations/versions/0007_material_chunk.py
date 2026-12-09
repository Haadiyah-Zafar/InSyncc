"""Material chunks and their embeddings (pgvector).

Revision ID: 0007_material_chunk
Revises: 0006_learning_material
Create Date: 2026-12-09
Issue: #28 (P0-07: S3 embedding model nvidia/nemotron-3.5-embed-1b:free at 2048
dimensions with no vector index for the pilot, amended 8 Dec 2026; S6 about
500-token chunks with 50 overlap. User decision of 9 Dec 2026: the candidate
fields plus a unique (material_id, chunk_index) rule, nothing else)

- ``vector`` is installed in Supabase's ``extensions`` schema (created here when
  it is missing, as in a plain test database). The column type is written as
  ``extensions.vector(2048)``, so it does not depend on ``search_path``.
- ``material_chunk`` has exactly the candidate fields
  (``INSYNC_SCHEMA_INVENTORY.md`` §7) and ``uq_material_chunk_material_id``
  on ``(material_id, chunk_index)``. No vector index (S3, option B).
- Access: the approved matrix lets the class teacher and enrolled students read
  "class materials and extracted text", so clients may SELECT chunks with the
  same rule as their material. Every change goes through the backend.

The downgrade drops the table but keeps the ``vector`` extension, which other
objects in a Supabase project may use.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.db.sql_script import execute_script
from sqlalchemy.dialects import postgresql

revision: str = "0007_material_chunk"
down_revision: str | None = "0006_learning_material"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIMENSION = 2048

EXTENSION_SQL = """
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
"""

ACCESS_SQL = """
CREATE FUNCTION insync_private.material_class_id(p_material_id uuid)
RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT t.class_id
  FROM public.learning_material m JOIN public.topic t ON t.topic_id = m.topic_id
  WHERE m.material_id = p_material_id;
$$;
REVOKE ALL ON FUNCTION insync_private.material_class_id(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION insync_private.material_class_id(uuid) TO authenticated;

REVOKE ALL ON public.material_chunk FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.material_chunk TO service_role;
ALTER TABLE public.material_chunk ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON public.material_chunk TO authenticated;
CREATE POLICY material_chunk_select_class_readers ON public.material_chunk
  FOR SELECT TO authenticated
  USING (insync_private.can_read_class_content(
    insync_private.material_class_id(material_id)));
"""


def upgrade() -> None:
    execute_script(EXTENSION_SQL)
    op.create_table(
        "material_chunk",
        sa.Column(
            "chunk_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("material_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("chunk_id", name=op.f("pk_material_chunk")),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["learning_material.material_id"],
            name=op.f("fk_material_chunk_material_id_learning_material"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "material_id", "chunk_index", name=op.f("uq_material_chunk_material_id")
        ),
        sa.CheckConstraint(
            "chunk_index >= 0", name=op.f("ck_material_chunk_chunk_index_not_negative")
        ),
    )
    op.execute(
        "ALTER TABLE public.material_chunk "
        f"ADD COLUMN embedding extensions.vector({DIMENSION}) NOT NULL"
    )
    execute_script(ACCESS_SQL)


def downgrade() -> None:
    op.drop_table("material_chunk")
    op.execute("DROP FUNCTION insync_private.material_class_id(uuid)")
