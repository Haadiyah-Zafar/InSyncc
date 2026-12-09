"""Database foundation checks that need no database server (issue #16).

Behaviour against PostgreSQL is tested in ``tests/db`` (marker ``db``).
"""

import io
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.config import ConfigurationError, Settings
from app.db.base import Base
from app.db.session import get_db_session, to_sqlalchemy_url
from app.db.sql_script import split_sql
from app.main import create_app
from fastapi import Depends
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
CORE_TABLES = {"user", "class", "class_member", "topic", "concept", "learning_session"}
SECRET = "private-credential-should-never-appear"


def alembic_config(**kwargs) -> Config:
    return Config(str(BACKEND / "alembic.ini"), **kwargs)


def test_models_define_only_tables_with_a_revision():
    # Feature issues own their tables; extending this set needs their own revision.
    # #16: core tables. #17 (0004): workflow runs and review pauses.
    # #27 (0006): learning materials. #28 (0007): material chunks.
    assert set(Base.metadata.tables) == CORE_TABLES | {
        "job",
        "workflow_review",
        "learning_material",
        "material_chunk",
        # #30 (0008): tutoring.
        "learner_context",
        "tutoring_session",
        "tutoring_interaction",
        "tutoring_message",
        "tutoring_flag",
    }


def test_revision_history_is_linear_and_named_by_convention():
    script = ScriptDirectory.from_config(alembic_config())
    assert len(script.get_heads()) == 1, "parallel migration heads: rebase ordering"
    revisions = list(script.walk_revisions())  # head first
    assert revisions[-1].down_revision is None
    numbers = []
    for revision in revisions:
        assert re.fullmatch(r"\d{4}_[a-z0-9_]+", revision.revision), revision.revision
        assert Path(revision.path).stem == revision.revision
        assert not revision.is_merge_point
        numbers.append(int(revision.revision[:4]))
    assert sorted(numbers) == list(range(1, len(numbers) + 1))


def test_offline_sql_locks_down_every_core_table():
    buffer = io.StringIO()
    command.upgrade(alembic_config(output_buffer=buffer), "head", sql=True)
    sql = buffer.getvalue()
    # Client-readable tables: the core tables and, from #27, learning materials.
    readable = CORE_TABLES | {"learning_material", "material_chunk"}
    for table in readable:
        quoted = '"user"' if table == "user" else table
        assert f"ALTER TABLE public.{quoted} ENABLE ROW LEVEL SECURITY" in sql
    assert sql.count("CREATE POLICY") == len(readable)
    assert sql.count("FOR SELECT TO authenticated") == len(readable)
    assert "FROM PUBLIC, anon, authenticated" in sql
    assert "TO anon" not in sql


@pytest.mark.parametrize(
    ("script", "expected"),
    [
        ("select 1; select 2;", ["select 1", "select 2"]),
        ("select 'a;b'; select 'it''s;'", ["select 'a;b'", "select 'it''s;'"]),
        ('select "odd;name" from t', ['select "odd;name" from t']),
        (
            "create function f() returns int as $$ select 1; $$ language sql; select 2",
            [
                "create function f() returns int as $$ select 1; $$ language sql",
                "select 2",
            ],
        ),
        ("do $body$ begin null; end $body$;", ["do $body$ begin null; end $body$"]),
        ("-- only a comment;\n/* and; another */\n", []),
        ("-- note\nselect 1; -- trailing; comment", ["-- note\nselect 1"]),
    ],
)
def test_split_sql(script, expected):
    assert split_sql(script) == expected


@pytest.mark.parametrize("script", ["select 'open", "select $$ open", "/* open"])
def test_split_sql_rejects_unterminated_text(script):
    with pytest.raises(ValueError):
        split_sql(script)


def test_database_url_selects_psycopg_for_supabase_uris():
    for raw in ("postgres://u:p@db.local:5432/app", "postgresql://u:p@db.local/app"):
        url = to_sqlalchemy_url(raw)
        assert url.drivername == "postgresql+psycopg"
        assert url.database == "app"


@pytest.mark.parametrize(
    "raw", [f"mysql://user:{SECRET}@host/db", f"not a url {SECRET}", ""]
)
def test_invalid_database_url_error_omits_the_value(raw):
    with pytest.raises(ConfigurationError) as raised:
        to_sqlalchemy_url(raw)
    assert str(raised.value) == "Missing or invalid configuration: INSYNC_DATABASE_URL"
    assert SECRET not in repr(raised.value)
    assert raised.value.__cause__ is None


def _probe(app):
    @app.get("/test-db-probe")
    def probe(session=Depends(get_db_session)):
        return {"session": type(session).__name__}

    return app


def test_database_dependency_reports_503_without_configuration():
    app = _probe(create_app(Settings(environment="test", _env_file=None)))
    with TestClient(app) as client:
        response = client.get("/test-db-probe")
    assert response.status_code == 503
    assert response.json()["error"]["message"] == "Service Unavailable"
    assert app.state.database is None


def test_configured_database_is_lazy_and_does_not_block_startup():
    # Port 9 is unused; startup must not connect, and readiness makes no DB claim.
    settings = Settings(
        environment="test",
        database_url=f"postgresql://user:{SECRET}@127.0.0.1:9/insync",
        _env_file=None,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
    assert app.state.database is not None
    assert SECRET not in repr(settings)
