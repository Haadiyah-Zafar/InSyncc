"""Alembic revisions on a fresh database: apply, step, downgrade and re-apply."""

import uuid

import pytest
from dbsupport import insert_world, read_ids, run_alembic
from sqlalchemy import Connection, Engine, text

pytestmark = pytest.mark.db

CORE_TABLES = {"user", "class", "class_member", "topic", "concept", "learning_session"}
AUTH_TRIGGERS = {"insync_create_profile", "insync_sync_profile_email"}
WORKFLOW_TABLES = {"job", "workflow_review"}
WORKFLOW_TYPES = {"job_status", "workflow_reviewer_role", "workflow_review_status"}
S16_JOB_COLUMNS = {
    "job_id",
    "kind",
    "status",
    "lease_expires_at",
    "idempotency_key",
    "attempts",
    "created_at",
}
S16_JOB_STATUSES = {"pending", "running", "paused_for_review", "failed", "completed"}
BACKGROUND_JOB_COLUMNS = {
    "requested_by",
    "class_id",
    "payload",
    "run_after",
    "last_error_code",
}
CORE_TYPES = {
    "user_role",
    "class_status",
    "class_member_status",
    "learning_session_status",
}


def current_revision(connection: Connection) -> str | None:
    exists = connection.execute(
        text("SELECT to_regclass('public.alembic_version') IS NOT NULL")
    ).scalar_one()
    if not exists:
        return None
    version = connection.execute(text("SELECT version_num FROM alembic_version"))
    return version.scalar_one_or_none()


def snapshot(engine: Engine) -> dict[str, object]:
    with engine.connect() as connection:

        def names(sql: str) -> set[str]:
            return set(connection.execute(text(sql)).scalars())

        return {
            "version": current_revision(connection),
            "tables": names(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'alembic_version'"
            ),
            "rls": names(
                "SELECT relname FROM pg_class WHERE relrowsecurity "
                "AND relnamespace = 'public'::regnamespace"
            ),
            "policies": names("SELECT policyname FROM pg_policies"),
            "types": names(
                "SELECT typname FROM pg_type "
                "WHERE typnamespace = 'public'::regnamespace AND typtype = 'e'"
            ),
            "private_schema": names(
                "SELECT nspname FROM pg_namespace WHERE nspname = 'insync_private'"
            ),
            "graph_tables": names(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'insync_graph'"
            ),
            "authenticated_select": names(
                "SELECT table_name FROM information_schema.role_table_grants "
                "WHERE grantee = 'authenticated' AND privilege_type = 'SELECT' "
                "AND table_schema = 'public'"
            ),
            "anon_grants": names(
                "SELECT table_name FROM information_schema.role_table_grants "
                "WHERE grantee = 'anon' AND table_schema = 'public'"
            ),
            "job_columns": names(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'job'"
            ),
            "job_statuses": names(
                "SELECT enumlabel FROM pg_enum "
                "WHERE enumtypid = to_regtype('public.job_status')"
            ),
            "auth_triggers": names(
                "SELECT tgname FROM pg_trigger "
                "WHERE tgrelid = 'auth.users'::regclass AND NOT tgisinternal"
            ),
        }


def test_revisions_apply_step_by_step_and_downgrade_cleanly(fresh_engine: Engine):
    assert snapshot(fresh_engine)["tables"] == set()

    run_alembic(fresh_engine, "upgrade", "0001_core_tables")
    first = snapshot(fresh_engine)
    assert first["version"] == "0001_core_tables"
    assert first["tables"] == CORE_TABLES
    assert first["types"] == CORE_TYPES
    # Deny by default from the first revision: RLS on, no policies, no client grants.
    assert first["rls"] == CORE_TABLES
    assert first["policies"] == set()
    assert first["authenticated_select"] == set()
    assert first["anon_grants"] == set()
    assert first["auth_triggers"] == set()

    run_alembic(fresh_engine, "upgrade", "0002_core_access_policies")
    second = snapshot(fresh_engine)
    assert second["version"] == "0002_core_access_policies"
    assert second["rls"] == CORE_TABLES
    assert len(second["policies"]) == len(CORE_TABLES)
    assert second["authenticated_select"] == CORE_TABLES
    assert second["anon_grants"] == set()
    assert second["auth_triggers"] == set()

    run_alembic(fresh_engine, "upgrade", "0003_profile_from_signup")
    third = snapshot(fresh_engine)
    assert third["version"] == "0003_profile_from_signup"
    assert third["auth_triggers"] == AUTH_TRIGGERS
    assert third["graph_tables"] == set()

    run_alembic(fresh_engine, "upgrade", "0004_workflow_infrastructure")
    fourth = snapshot(fresh_engine)
    assert fourth["version"] == "0004_workflow_infrastructure"
    assert fourth["tables"] == CORE_TABLES | WORKFLOW_TABLES
    assert fourth["types"] == CORE_TYPES | WORKFLOW_TYPES
    # Deny by default: RLS on, no policies and no client grants on the new tables.
    assert fourth["rls"] == CORE_TABLES | WORKFLOW_TABLES
    assert fourth["policies"] == third["policies"]
    assert fourth["authenticated_select"] == CORE_TABLES
    assert fourth["anon_grants"] == set()
    assert fourth["graph_tables"] == {
        "checkpoint_migrations",
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
    }
    assert fourth["job_columns"] == S16_JOB_COLUMNS
    assert fourth["job_statuses"] == S16_JOB_STATUSES

    run_alembic(fresh_engine, "upgrade", "0005_background_jobs")
    fifth = snapshot(fresh_engine)
    assert fifth["version"] == "0005_background_jobs"
    assert fifth["job_columns"] == S16_JOB_COLUMNS | BACKGROUND_JOB_COLUMNS
    assert fifth["job_statuses"] == S16_JOB_STATUSES | {"cancelled"}
    # 0005 changes only the job table: access stays deny by default.
    unchanged = ("version", "job_columns", "job_statuses")
    assert {k: v for k, v in fifth.items() if k not in unchanged} == {
        k: v for k, v in fourth.items() if k not in unchanged
    }

    run_alembic(fresh_engine, "upgrade", "0006_learning_material")
    sixth = snapshot(fresh_engine)
    assert sixth["version"] == "0006_learning_material"
    assert sixth["tables"] == fifth["tables"] | {"learning_material"}
    assert sixth["types"] == fifth["types"] | {"material_status"}
    # Read-only for clients, like topics: RLS on, one SELECT policy.
    assert sixth["rls"] == fifth["rls"] | {"learning_material"}
    assert sixth["policies"] == fifth["policies"] | {
        "learning_material_select_class_readers"
    }
    assert sixth["authenticated_select"] == CORE_TABLES | {"learning_material"}
    assert sixth["anon_grants"] == set()

    run_alembic(fresh_engine, "upgrade", "0007_material_chunk")
    seventh = snapshot(fresh_engine)
    assert seventh["version"] == "0007_material_chunk"
    assert seventh["tables"] == sixth["tables"] | {"material_chunk"}
    assert seventh["rls"] == sixth["rls"] | {"material_chunk"}
    assert seventh["policies"] == sixth["policies"] | {
        "material_chunk_select_class_readers"
    }
    assert seventh["authenticated_select"] == sixth["authenticated_select"] | {
        "material_chunk"
    }
    assert seventh["anon_grants"] == set()

    run_alembic(fresh_engine, "upgrade", "head")
    head = snapshot(fresh_engine)
    tutoring = {
        "learner_context",
        "tutoring_session",
        "tutoring_interaction",
        "tutoring_message",
        "tutoring_flag",
    }
    assert head["version"] == "0008_tutoring"
    assert head["tables"] == seventh["tables"] | tutoring
    assert head["types"] == seventh["types"] | {
        "quiz_difficulty",
        "tutoring_message_role",
    }
    # Backend-only: RLS on, no policies, no client grants.
    assert head["rls"] == seventh["rls"] | tutoring
    assert head["policies"] == seventh["policies"]
    assert head["authenticated_select"] == seventh["authenticated_select"]
    assert head["anon_grants"] == set()

    run_alembic(fresh_engine, "downgrade", "0007_material_chunk")
    assert snapshot(fresh_engine) == seventh

    run_alembic(fresh_engine, "downgrade", "0006_learning_material")
    assert snapshot(fresh_engine) == sixth

    run_alembic(fresh_engine, "downgrade", "0005_background_jobs")
    assert snapshot(fresh_engine) == fifth

    run_alembic(fresh_engine, "downgrade", "0004_workflow_infrastructure")
    assert snapshot(fresh_engine) == fourth

    run_alembic(fresh_engine, "downgrade", "0003_profile_from_signup")
    assert snapshot(fresh_engine) == third
    assert {
        k: v for k, v in third.items() if k not in ("version", "auth_triggers")
    } == {k: v for k, v in second.items() if k not in ("version", "auth_triggers")}

    run_alembic(fresh_engine, "downgrade", "0002_core_access_policies")
    assert snapshot(fresh_engine) == second

    run_alembic(fresh_engine, "downgrade", "0001_core_tables")
    assert snapshot(fresh_engine) == first

    run_alembic(fresh_engine, "downgrade", "base")
    empty = snapshot(fresh_engine)
    assert empty["tables"] == set()
    assert empty["types"] == set()
    assert empty["private_schema"] == set()
    assert empty["version"] is None

    # Re-applying from scratch gives the same head state.
    run_alembic(fresh_engine, "upgrade", "head")
    assert snapshot(fresh_engine) == head


def test_upgrade_keeps_data_from_the_earlier_revision(fresh_engine: Engine):
    run_alembic(fresh_engine, "upgrade", "0001_core_tables")
    with fresh_engine.begin() as connection:
        world = insert_world(connection)

    run_alembic(fresh_engine, "upgrade", "head")

    with fresh_engine.connect() as connection, connection.begin():
        total = connection.execute(text("SELECT count(*) FROM public.class_member"))
        assert total.scalar_one() == 4
        # The new policies apply to rows written before the upgrade.
        assert read_ids(connection, world.teacher_a, "class", "class_id") == {
            world.class_a
        }
        assert read_ids(connection, uuid.uuid4(), "class", "class_id") == set()


def test_downgrade_keeps_cancelled_jobs_as_failed(fresh_engine: Engine):
    run_alembic(fresh_engine, "upgrade", "head")
    with fresh_engine.begin() as connection:
        world = insert_world(connection)
        connection.execute(
            text(
                "INSERT INTO public.job (kind, status, idempotency_key, attempts, "
                "requested_by, payload) VALUES ('test', 'cancelled', 'k', 1, :u, '{}')"
            ),
            {"u": world.teacher_a},
        )

    run_alembic(fresh_engine, "downgrade", "0004_workflow_infrastructure")

    with fresh_engine.connect() as connection:
        status = connection.execute(text("SELECT status::text FROM public.job"))
        assert status.scalar_one() == "failed"
