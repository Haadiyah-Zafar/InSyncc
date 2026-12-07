"""Grants and row-level security for the core tables.

Revision ID: 0002_core_access_policies
Revises: 0001_core_tables
Create Date: 2026-12-07
Issue: #16 (P0-03 Decision C matrix and Decision D2, approved 7 Nov 2026)

D2: FastAPI is the main check and RLS is the second layer for client-reachable
queries. The backend's owner/service credentials bypass RLS on purpose, so backend
code must enforce the matrix itself.

Rules applied here, all read-only for clients:
- ``anon`` has no access to any core table.
- ``authenticated`` may only SELECT; every insert, update and delete goes through
  the backend. A student therefore cannot change their own role (P0-03 A) or
  enrol themselves.
- A user reads their own ``user`` row. A teacher also reads the rows of students
  with a membership (any status) in one of their classes.
- A teacher reads their own classes, those classes' memberships, topics, concepts
  and learning sessions.
- A student reads their own membership rows (any status); the class row while the
  membership is pending or enrolled (to see an invitation); topics, concepts and
  learning sessions only while enrolled.
- Nothing grants a student another student's rows or another class's data. A
  client-supplied class or topic ID is only a filter, never authority.

``service_role`` (backend-only Supabase key) bypasses RLS and keeps full rights
(granted in 0001, as is the removal of client grants and RLS enablement).
Helper functions are SECURITY DEFINER in the unexposed ``insync_private`` schema,
which avoids recursive policy evaluation between ``class`` and ``class_member``.
"""

from collections.abc import Sequence

from alembic import op
from app.db.sql_script import execute_script

revision: str = "0002_core_access_policies"
down_revision: str | None = "0001_core_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ('"user"', "class", "class_member", "topic", "concept", "learning_session")

HELPERS = (
    "is_class_teacher(uuid)",
    "is_class_invitee_or_member(uuid)",
    "is_enrolled_student(uuid)",
    "can_read_class_content(uuid)",
    "topic_class_id(uuid)",
    "teaches_student(uuid)",
)

UPGRADE_SQL = """
CREATE FUNCTION insync_private.is_class_teacher(p_class_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.class c
    WHERE c.class_id = p_class_id AND c.teacher_id = auth.uid()
  );
$$;

CREATE FUNCTION insync_private.is_class_invitee_or_member(p_class_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.class_member m
    WHERE m.class_id = p_class_id AND m.student_id = auth.uid()
      AND m.status IN ('pending', 'enrolled')
  );
$$;

CREATE FUNCTION insync_private.is_enrolled_student(p_class_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.class_member m
    WHERE m.class_id = p_class_id AND m.student_id = auth.uid()
      AND m.status = 'enrolled'
  );
$$;

CREATE FUNCTION insync_private.can_read_class_content(p_class_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT insync_private.is_class_teacher(p_class_id)
      OR insync_private.is_enrolled_student(p_class_id);
$$;

CREATE FUNCTION insync_private.topic_class_id(p_topic_id uuid)
RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT t.class_id FROM public.topic t WHERE t.topic_id = p_topic_id;
$$;

CREATE FUNCTION insync_private.teaches_student(p_student_id uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.class_member m
    JOIN public.class c ON c.class_id = m.class_id
    WHERE m.student_id = p_student_id AND c.teacher_id = auth.uid()
  );
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA insync_private FROM PUBLIC;
GRANT USAGE ON SCHEMA insync_private TO authenticated;
GRANT EXECUTE ON FUNCTION
  insync_private.is_class_teacher(uuid),
  insync_private.is_class_invitee_or_member(uuid),
  insync_private.is_enrolled_student(uuid),
  insync_private.can_read_class_content(uuid),
  insync_private.topic_class_id(uuid),
  insync_private.teaches_student(uuid)
TO authenticated;

-- 0001 already revoked client grants and enabled RLS; clients get read access only.
GRANT SELECT ON public."user", public.class, public.class_member, public.topic,
  public.concept, public.learning_session TO authenticated;

CREATE POLICY user_select_self_or_taught ON public."user"
  FOR SELECT TO authenticated
  USING (user_id = auth.uid() OR insync_private.teaches_student(user_id));

CREATE POLICY class_select_teacher_or_member ON public.class
  FOR SELECT TO authenticated
  USING (teacher_id = auth.uid() OR insync_private.is_class_invitee_or_member(class_id));

CREATE POLICY class_member_select_self_or_teacher ON public.class_member
  FOR SELECT TO authenticated
  USING (student_id = auth.uid() OR insync_private.is_class_teacher(class_id));

CREATE POLICY topic_select_class_readers ON public.topic
  FOR SELECT TO authenticated
  USING (insync_private.can_read_class_content(class_id));

CREATE POLICY concept_select_class_readers ON public.concept
  FOR SELECT TO authenticated
  USING (insync_private.can_read_class_content(insync_private.topic_class_id(topic_id)));

CREATE POLICY learning_session_select_class_readers ON public.learning_session
  FOR SELECT TO authenticated
  USING (insync_private.can_read_class_content(insync_private.topic_class_id(topic_id)));
"""

POLICIES = (
    ("user_select_self_or_taught", '"user"'),
    ("class_select_teacher_or_member", "class"),
    ("class_member_select_self_or_teacher", "class_member"),
    ("topic_select_class_readers", "topic"),
    ("concept_select_class_readers", "concept"),
    ("learning_session_select_class_readers", "learning_session"),
)


def upgrade() -> None:
    execute_script(UPGRADE_SQL)


def downgrade() -> None:
    for policy, table in POLICIES:
        op.execute(f"DROP POLICY {policy} ON public.{table}")
    # Back to 0001's deny-by-default state: RLS stays enabled with no policies.
    tables = ", ".join(f"public.{table}" for table in TABLES)
    op.execute(f"REVOKE SELECT ON {tables} FROM authenticated")
    for helper in HELPERS:
        op.execute(f"DROP FUNCTION insync_private.{helper}")
    op.execute("REVOKE USAGE ON SCHEMA insync_private FROM authenticated")
