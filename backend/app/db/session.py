"""Engine and session access.

The backend connects with the database owner/service credentials, which bypass
row-level security on purpose (P0-03 Decision D2). Route and service code must
therefore enforce the P0-03 access matrix itself; RLS is the second layer for
client-reachable queries. Use :func:`app.db.access.act_as_user` to run a query
under a learner's or teacher's database rights as an extra check.

Sessions are synchronous: FastAPI runs sync dependencies in its threadpool, and
psycopg's async mode cannot use the Windows default (Proactor) event loop.
"""

from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy import URL, Engine, create_engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.config import ConfigurationError

DRIVER = "postgresql+psycopg"


def to_sqlalchemy_url(raw: str) -> URL:
    """Accept a Supabase ``postgres://``/``postgresql://`` URI and select psycopg 3.

    Errors name the setting only: the rejected value can contain a password.
    """
    try:
        if raw.startswith("postgres://"):
            raw = "postgresql://" + raw.removeprefix("postgres://")
        url = make_url(raw)
        backend = url.get_backend_name()
    except Exception:
        backend = None
    if backend != "postgresql":
        raise ConfigurationError(
            "Missing or invalid configuration: INSYNC_DATABASE_URL"
        )
    return url.set(drivername=DRIVER)


def create_database_engine(raw_url: str) -> Engine:
    # Engines connect lazily: creating one does not prove the database is reachable.
    return create_engine(to_sqlalchemy_url(raw_url), pool_pre_ping=True)


class Database:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.sessions = sessionmaker(engine, expire_on_commit=False)

    def dispose(self) -> None:
        self.engine.dispose()


def get_db_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards.

    Callers commit explicitly. Without ``INSYNC_DATABASE_URL`` the dependency
    reports 503 instead of failing at import or startup.
    """
    database: Database | None = getattr(request.app.state, "database", None)
    if database is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    with database.sessions() as session:
        yield session
