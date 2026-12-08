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

    run_alembic(fresh_engine, "upgrade", "head")
    head = snapshot(fresh_engine)
    assert head["version"] == "0004_workflow_infrastructure"
    assert head["tables"] == CORE_TABLES | WORKFLOW_TABLES
    assert head["types"] == CORE_TYPES | WORKFLOW_TYPES
    # Deny by default: RLS on, no policies and no client grants on the new tables.
    assert head["rls"] == CORE_TABLES | WORKFLOW_TABLES
    assert head["policies"] == third["policies"]
    assert head["authenticated_select"] == CORE_TABLES
    assert head["anon_grants"] == set()
    assert head["graph_tables"] == {
        "checkpoint_migrations",
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
    }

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
