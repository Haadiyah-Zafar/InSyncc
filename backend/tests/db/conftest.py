"""Disposable PostgreSQL fixtures for database tests (issue #16).

Set ``INSYNC_TEST_DATABASE_URL`` (process environment or ``backend/.env``) to a
database whose name starts with ``insync_test``, for the local Supabase stack:
``postgresql://postgres:postgres@127.0.0.1:54322/insync_test``. That database, and
``<name>_migrations`` for the migration tests, is DROPPED and recreated on every
run. Without the setting, these tests are skipped with a visible reason.

Each fresh database gets ``supabase_compat.sql`` (roles and ``auth.uid()``) and
then the real Alembic revisions. Tests never depend on manually edited tables.
"""

from collections.abc import Iterator

import pytest
from app.db.session import to_sqlalchemy_url
from dbsupport import (
    DatabaseTestSettings,
    World,
    insert_world,
    recreate_database,
    run_alembic,
)
from sqlalchemy import URL, Connection, Engine, text
from workflowsupport import SUPPORT_SQL, running_router


@pytest.fixture(scope="session")
def test_database_url() -> URL:
    raw = DatabaseTestSettings().test_database_url
    if raw is None:
        pytest.skip("INSYNC_TEST_DATABASE_URL is not set; database tests not run")
    return to_sqlalchemy_url(raw.get_secret_value())


@pytest.fixture(scope="session")
def migrated_engine(test_database_url: URL) -> Iterator[Engine]:
    engine = recreate_database(test_database_url)
    run_alembic(engine, "upgrade", "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Connection]:
    """A connection with the backend's (owner) rights; everything is rolled back."""
    with migrated_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def fresh_engine(test_database_url: URL) -> Iterator[Engine]:
    """An empty database (shim only, no revisions) for migration tests."""
    url = test_database_url.set(database=f"{test_database_url.database}_migrations")
    engine = recreate_database(url)
    yield engine
    engine.dispose()


@pytest.fixture
def world(db: Connection) -> World:
    """Class A (teacher A): enrolled, pending and declined students.
    Class B (teacher B): one enrolled student. One student has no class."""
    return insert_world(db)


# --- Workflow runtimes (issues #17, #19) ----------------------------------


@pytest.fixture(scope="session")
def support(migrated_engine: Engine) -> Engine:
    """The migrated database plus the test-only node-run log."""
    with migrated_engine.begin() as connection:
        for statement in SUPPORT_SQL.split(";"):
            if statement.strip():
                connection.execute(text(statement))
    return migrated_engine


@pytest.fixture
def committed_world(support: Engine) -> World:
    # Workflows commit in their own transactions, so their world must be
    # committed too. IDs are random, so worlds never collide.
    with support.begin() as connection:
        return insert_world(connection)


@pytest.fixture
def runtime(test_database_url: URL, support: Engine):
    """An independent runtime: router, review service and engine."""
    with running_router(test_database_url) as parts:
        yield parts


@pytest.fixture
def quiet_queue(support: Engine) -> Iterator[None]:
    """A worker claims any due job in the test database, so worker tests start
    and end with none: leftover pending or running jobs are cancelled."""

    def clear() -> None:
        with support.begin() as connection:
            connection.execute(
                text(
                    "UPDATE public.job SET status = 'cancelled' "
                    "WHERE status IN ('pending', 'running')"
                )
            )

    clear()
    yield
    clear()
