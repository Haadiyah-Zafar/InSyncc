"""Shared editing with server-enforced control (issue #20).

Endpoints (development only; never mounted in test or production):
- ``/ws/proof/yjs/{user}/{surface}``: Yjs sync and awareness for one surface, through pycrdt-websocket.
  Document writes are filtered by the control holder before they reach the document. Accepted
  updates are saved to a local SQLite store, so the document survives a server restart.
- ``/ws/proof/control``: JSON control requests (request, release, pass, take), broadcasts of the
  control state to every open window, and a ``rejected`` notice with a stable code to the user
  whose edit was refused.

Control state is temporary and lives in Redis; the durable document lives in SQLite. Awareness
(presence) is passed between clients and is never saved.

Identity comes from the ``user`` path or query parameter and teacher status from ``teacher=1``. Both
are placeholders until authentication (#21) exists, so this is not an authorization boundary.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pycrdt import Doc, read_message
from pycrdt.websocket import WebsocketServer, YRoom
from pycrdt.websocket.websocket import HttpxWebsocket

from app.services.yjs_channel import ControlledChannel
from app.services.yjs_control import SURFACES, ControlError, ControlRegistry

router = APIRouter()

_USER_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
DEFAULT_STORE = Path(__file__).resolve().parents[2] / ".yjs-store" / "proof.sqlite3"


class ProofStore:
    """Accepted Yjs updates for each surface, kept in one SQLite file.

    Writes are made by the channel, before the room applies the change, so an accepted change is
    saved even if the server stops straight after. (pycrdt's own store writes in a background task
    that a shutdown can cancel before it runs.)
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS proof_updates ("
                "seq INTEGER PRIMARY KEY AUTOINCREMENT, surface TEXT NOT NULL, yupdate BLOB NOT NULL)"
            )

    def load(self, surface: str) -> list[bytes]:
        with closing(sqlite3.connect(self._path)) as connection:
            rows = connection.execute(
                "SELECT yupdate FROM proof_updates WHERE surface = ? ORDER BY seq",
                (surface,),
            ).fetchall()
        return [row[0] for row in rows]

    def append(self, surface: str, update: bytes) -> None:
        with closing(sqlite3.connect(self._path)) as connection, connection:
            connection.execute(
                "INSERT INTO proof_updates (surface, yupdate) VALUES (?, ?)",
                (surface, update),
            )


def _restored_document(store: ProofStore, surface: str) -> Doc:
    doc = Doc()
    for update in store.load(surface):
        doc.apply_update(update)
    return doc


async def _persist_accepted(store: ProofStore, surface: str, message: bytes) -> None:
    """Save an accepted sync message's update, but only if it applies cleanly to an empty document."""
    update = read_message(
        message[2:]
    )  # the sync type bytes, then the length-prefixed update
    try:
        Doc().apply_update(update)
    except Exception:
        return  # a malformed update is never saved, so it can never break a restart
    store.append(surface, update)


class PersistentWebsocketServer(WebsocketServer):
    """A Yjs room server whose rooms start from the saved document of their surface."""

    def __init__(self, store: ProofStore, **kwargs) -> None:
        super().__init__(**kwargs)
        self.store = store

    async def get_room(self, name: str) -> YRoom:
        if name not in self.rooms:
            self.rooms[name] = YRoom(
                ready=self.rooms_ready,
                ydoc=_restored_document(self.store, name),
                exception_handler=self.exception_handler,
                log=self.log,
            )
        room = self.rooms[name]
        await self.start_room(room)
        return room


@dataclass
class CollaborationHub:
    """Per-application state: Yjs room server, control registry and open control windows.

    ``registry`` is set when the application starts, because its Redis connection must be opened
    on the application's event loop.
    """

    store_path: Path = DEFAULT_STORE
    server: PersistentWebsocketServer = field(init=False)
    registry: ControlRegistry | None = None
    subscribers: dict[WebSocket, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.server = PersistentWebsocketServer(
            ProofStore(self.store_path), auto_clean_rooms=False
        )

    def control(self) -> ControlRegistry:
        if self.registry is None:
            raise RuntimeError("the control registry is not started")
        return self.registry

    async def snapshot_message(self) -> dict[str, object]:
        return {"type": "control", "surfaces": await self.control().snapshot()}

    async def broadcast(self) -> None:
        await self._send_all(await self.snapshot_message())

    async def notify_user(self, user: str, payload: dict[str, object]) -> None:
        await self._send_all(payload, only_user=user)

    async def _send_all(
        self, payload: dict[str, object], only_user: str | None = None
    ) -> None:
        for socket, owner in list(self.subscribers.items()):
            if only_user is not None and owner != only_user:
                continue
            try:
                await socket.send_json(payload)
            except Exception:
                self.subscribers.pop(socket, None)


def _identity(websocket: WebSocket) -> tuple[str, bool] | None:
    user = websocket.query_params.get("user", "")
    if not _USER_PATTERN.match(user):
        return None
    return user, websocket.query_params.get("teacher") == "1"


@router.websocket("/ws/proof/yjs/{user}/{surface}")
async def yjs_surface(websocket: WebSocket, user: str, surface: str) -> None:
    # The user is in the path, not the query string, because y-websocket appends the room name to the URL.
    hub: CollaborationHub = websocket.app.state.collaboration
    if surface not in SURFACES or not _USER_PATTERN.match(user):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    registry = hub.control()

    async def on_reject(held_on_connection: bool) -> None:
        code = await registry.refusal_code(surface, user, held_on_connection)
        await hub.notify_user(
            user, {"type": "rejected", "surface": surface, "code": code}
        )
        await hub.broadcast()  # every open window shows the new rejected-write count

    channel = ControlledChannel(
        HttpxWebsocket(websocket, surface),
        user,
        surface,
        registry,
        on_reject=on_reject,
        on_accept=partial(_persist_accepted, hub.server.store, surface),
    )
    try:
        await hub.server.serve(channel)
    finally:
        await _release_on_disconnect(hub, user, only=surface)


@router.websocket("/ws/proof/control")
async def control(websocket: WebSocket) -> None:
    hub: CollaborationHub = websocket.app.state.collaboration
    identity = _identity(websocket)
    if identity is None:
        await websocket.close(code=1008)
        return
    user, is_teacher = identity
    await websocket.accept()
    hub.subscribers[websocket] = user
    try:
        await websocket.send_json(await hub.snapshot_message())
        while True:
            try:
                message = await websocket.receive_json()
            except ValueError:
                await websocket.send_json({"type": "error", "code": "bad_message"})
                continue
            await _apply(hub, websocket, message, user, is_teacher)
    except WebSocketDisconnect:
        pass
    finally:
        hub.subscribers.pop(websocket, None)
        await _release_on_disconnect(hub, user)


async def _release_on_disconnect(
    hub: CollaborationHub, user: str, only: str | None = None
) -> None:
    # Shielded: the connection is being torn down, and the release must still reach Redis.
    with anyio.CancelScope(shield=True):
        if await hub.control().release_for_user(user, only=only):
            await hub.broadcast()


async def _apply(
    hub: CollaborationHub,
    websocket: WebSocket,
    message: object,
    user: str,
    is_teacher: bool,
) -> None:
    if not isinstance(message, dict):
        await websocket.send_json({"type": "error", "code": "bad_message"})
        return
    op = message.get("op")
    surface = message.get("surface", "")
    revision = message.get("revision")
    if revision is not None and not isinstance(revision, int):
        await websocket.send_json({"type": "error", "code": "bad_message"})
        return
    registry = hub.control()
    try:
        if op == "request":
            await registry.request(surface, user, revision)
        elif op == "release":
            await registry.release(surface, user, revision)
        elif op == "pass":
            target = message.get("target", "")
            if not isinstance(target, str) or not _USER_PATTERN.match(target):
                raise ControlError("invalid_target")
            await registry.pass_to(surface, user, target, revision)
        elif op == "take":
            await registry.take(surface, user, is_teacher, revision)
        else:
            raise ControlError("unknown_operation")
    except ControlError as error:
        await websocket.send_json({"type": "error", "code": error.code})
        return
    await hub.broadcast()
