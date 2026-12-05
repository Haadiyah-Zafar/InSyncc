"""Server-side control enforcement for Yjs messages (issue #20).

A Yjs client sends document changes as sync step 2 (its state diff after connecting) or sync
updates. Those messages are the only ones that change the authoritative document. This channel
wrapper drops them unless the connection's user holds control of the surface, so a rejected change
never reaches the Yjs room, is never applied, never broadcast and never persisted.

Sync step 1 (state-vector request) and awareness (presence) messages are passed through, so
read-only clients still receive the document and see who is present.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

from pycrdt.websocket.websocket import Channel

from app.services.yjs_control import ControlRegistry

MESSAGE_SYNC = 0
SYNC_STEP2 = 1
SYNC_UPDATE = 2
WRITE_SUBTYPES = frozenset({SYNC_STEP2, SYNC_UPDATE})


def is_document_write(message: bytes) -> bool:
    """True for Yjs messages that change the document (sync step 2 or sync update)."""
    return (
        len(message) >= 2
        and message[0] == MESSAGE_SYNC
        and message[1] in WRITE_SUBTYPES
    )


# An empty Yjs update is a length-prefixed 2-byte payload: no structs, no deletions. Clients send one
# on connect when they have nothing to share; it changes nothing, so it is not a rejected write.
EMPTY_UPDATE_PAYLOAD = b"\x02\x00\x00"


def is_empty_write(message: bytes) -> bool:
    return is_document_write(message) and message[2:] == EMPTY_UPDATE_PAYLOAD


class _Inner(Protocol):
    @property
    def path(self) -> str: ...

    async def send(self, message: bytes) -> None: ...

    async def recv(self) -> bytes: ...


class ControlledChannel:
    """Wraps a transport channel and filters document writes by control holder.

    ``on_reject(held_on_connection)`` is called for each refused write. ``held_on_connection`` says
    whether this connection has ever held control, which decides between ``stale_control`` and
    ``reconnect_required``. ``on_accept(message)`` is awaited for each accepted write, before the
    message is returned to the room.
    """

    def __init__(
        self,
        inner: _Inner | Channel,
        user: str,
        surface: str,
        registry: ControlRegistry,
        on_reject: Callable[[bool], Awaitable[None]] | None = None,
        on_accept: Callable[[bytes], Awaitable[None]] | None = None,
    ) -> None:
        self._inner = inner
        self._user = user
        self._surface = surface
        self._registry = registry
        self._on_reject = on_reject
        self._on_accept = on_accept
        self._held_on_connection = False

    @property
    def path(self) -> str:
        return self._inner.path

    def __aiter__(self) -> ControlledChannel:
        return self

    async def __anext__(self) -> bytes:
        try:
            return await self.recv()
        except Exception:
            raise StopAsyncIteration() from None

    async def send(self, message: bytes) -> None:
        await self._inner.send(message)

    async def recv(self) -> bytes:
        while True:
            message = await self._inner.recv()
            holds = await self._registry.holds(self._surface, self._user)
            if holds:
                self._held_on_connection = True
            is_write = is_document_write(message) and not is_empty_write(message)
            if is_write and not holds:
                await self._registry.record_rejected_write(self._surface)
                if self._on_reject is not None:
                    await self._on_reject(self._held_on_connection)
                continue
            if is_write and self._on_accept is not None:
                await self._on_accept(message)
            return message
