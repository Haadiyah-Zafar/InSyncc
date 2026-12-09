"""Idempotency keys on every change (P0-09 C2, approved 9 Nov 2026).

Every changing request carries an ``Idempotency-Key`` header. Most changes here
are safe to repeat by their nature (set a name, accept an invitation). A create
uses the key to choose the new record's ID: the ID is a UUIDv5 of the record
kind, the caller and the key, so a repeated create finds the record it already
made instead of making a second one. No key table is needed, and two callers
can never collide.
"""

import uuid
from typing import Annotated

from fastapi import Header

IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=200)
]

_NAMESPACE = uuid.UUID("0d8f0c3e-3b6a-4f0e-9a51-6c1e2b7d4a90")


def record_id(kind: str, actor_id: uuid.UUID, key: str) -> uuid.UUID:
    """The ID a create with this key gives its new record."""
    return uuid.uuid5(_NAMESPACE, f"{kind}\x00{actor_id}\x00{key}")
