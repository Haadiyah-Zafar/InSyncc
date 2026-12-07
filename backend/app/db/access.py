"""Run statements under an authenticated user's database rights.

Supabase evaluates row-level security for the ``authenticated`` role, reading the
user from the request JWT claims through ``auth.uid()``. This helper reproduces
that context inside the current transaction only (``SET LOCAL``), so a pooled
connection never keeps another user's identity after commit or rollback.

The user ID must come from a verified token (issue #21), never from a client field.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

AUTHENTICATED_ROLE = "authenticated"


def user_context_statements(user_id: uuid.UUID) -> list[tuple[str, dict[str, str]]]:
    claims = json.dumps({"sub": str(user_id), "role": AUTHENTICATED_ROLE})
    return [
        (f"SET LOCAL ROLE {AUTHENTICATED_ROLE}", {}),
        ("SELECT set_config('request.jwt.claims', :claims, true)", {"claims": claims}),
    ]


@contextmanager
def act_as_user(bind: Connection | Session, user_id: uuid.UUID) -> Iterator[None]:
    """Apply the user's database rights until the block ends.

    Must run inside a transaction. After a normal exit the role and claims are
    reset, so the rest of the transaction runs with the backend's own rights. If
    the block raises, the database transaction is in a failed state: roll back the
    transaction, or a savepoint taken before this block, which also undoes the
    ``SET LOCAL`` role and claims.
    """
    for statement, params in user_context_statements(user_id):
        bind.execute(text(statement), params)
    yield
    bind.execute(text("RESET ROLE"))
    bind.execute(text("SELECT set_config('request.jwt.claims', '', true)"))
