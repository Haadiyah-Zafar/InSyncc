"""Postgres checkpoints for workflow runs (Q01 C1, decision 8 Dec 2026).

LangGraph's ``PostgresSaver`` stores a checkpoint after every graph step in the
private ``insync_graph`` schema, created by migration 0004. Its ``setup()`` is
never called: the migration owns the tables.

- Connections use ``search_path = insync_graph`` and the settings the saver
  requires (autocommit, no prepared statements, dict rows).
- The serializer is strict: only LangGraph's built-in safe types are restored
  from a checkpoint, never arbitrary Python objects. ``InSyncState`` holds plain
  JSON values, so nothing else is needed.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import URL

CHECKPOINT_SCHEMA = "insync_graph"


def libpq_conninfo(url: URL) -> str:
    """psycopg connection string for a SQLAlchemy URL (contains the password)."""
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def connection_kwargs() -> dict[str, object]:
    return {
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
        "options": f"-c search_path={CHECKPOINT_SCHEMA}",
    }


def saver(conn: Connection | ConnectionPool) -> PostgresSaver:
    return PostgresSaver(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=None))  # type: ignore[arg-type]


@contextmanager
def checkpointer_pool(url: URL, *, max_size: int = 4) -> Iterator[PostgresSaver]:
    """A pooled saver for the application; closes the pool on exit."""
    with ConnectionPool(
        libpq_conninfo(url),
        min_size=1,
        max_size=max_size,
        kwargs=connection_kwargs(),
        open=True,
    ) as pool:
        yield saver(pool)


@contextmanager
def checkpointer_connection(url: URL) -> Iterator[PostgresSaver]:
    """A single-connection saver (scripts and tests)."""
    with Connection.connect(libpq_conninfo(url), **connection_kwargs()) as conn:  # type: ignore[arg-type]
        yield saver(conn)
