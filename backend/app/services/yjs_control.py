"""Control holders for shared surfaces (issue #20).

Rules, from the approved decisions:
- Each surface (Python editor, whiteboard) has its own holder. Control on one surface does not
  grant control on another (issue #20 amendment, 10 Oct 2026).
- The holder can pass control on or release it. Control is released when the holder disconnects
  (P0-06 H1, approved by Anum; confirmed by Haadiyah Zafar on 9 Nov 2026). Time-limited control
  (H3) was not chosen, so control does not expire on idle time.
- A teacher can always take control (P0-06 H1).
- Every change to a holder increments the surface revision, so a request with an old revision is
  stale and rejected.
- Refused edits carry one of the stable codes from the approved contract (P0-09 C3):
  ``unauthorized``, ``stale_control`` or ``reconnect_required``.

Temporary control state lives in Redis (AGENTS.md; docker-compose Redis from #14). It is not a
system of record: the durable document is saved separately (``app/api/yjs_proof.py``), and
control state is cleared when the server starts, because no connection survives a restart.

Identity here is a placeholder taken from the connection path. Authentication is issue #21, so
this module is a mechanism proof, not an authorization boundary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import WatchError

SURFACES: tuple[str, ...] = ("python-editor", "whiteboard")
KEY_PREFIX = "insync:proof:control:"


class ControlError(Exception):
    """A control request was refused. ``code`` is a stable error code for clients."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class SurfaceControl:
    holder: str | None = None
    revision: int = 0
    rejected_writes: int = 0


def document_id(surface: str) -> str:
    """The Yjs document that a surface edits. Control messages carry it (P0-09 C3)."""
    return f"proof/{surface}"


class ControlRegistry:
    """Control state for each surface, held in Redis and changed atomically."""

    def __init__(self, redis: Redis, surfaces: tuple[str, ...] = SURFACES) -> None:
        self._redis = redis
        self._surfaces = surfaces

    def _check_surface(self, surface: str) -> None:
        if surface not in self._surfaces:
            raise ControlError("unknown_surface")

    @staticmethod
    def _key(surface: str) -> str:
        return f"{KEY_PREFIX}{surface}"

    @staticmethod
    def _former_key(surface: str) -> str:
        return f"{KEY_PREFIX}{surface}:former"

    async def reset(self) -> None:
        """Clear all temporary control state. Called when the server starts."""
        keys = []
        for surface in self._surfaces:
            keys += [self._key(surface), self._former_key(surface)]
        await self._redis.delete(*keys)

    async def _read(self, surface: str) -> SurfaceControl:
        raw = await self._redis.hgetall(self._key(surface))
        return SurfaceControl(
            holder=raw.get("holder") or None,
            revision=int(raw.get("revision", 0)),
            rejected_writes=int(raw.get("rejected_writes", 0)),
        )

    async def _mutate(
        self, surface: str, rule: Callable[[SurfaceControl], bool]
    ) -> bool:
        """Apply ``rule`` to the surface state atomically. Returns True if state was written.

        ``rule`` may raise ControlError (nothing is written) or return False for a no-op.
        """
        self._check_surface(surface)
        key = self._key(surface)
        async with self._redis.pipeline(transaction=True) as pipe:
            while True:
                try:
                    await pipe.watch(key)
                    raw = await pipe.hgetall(key)
                    state = SurfaceControl(
                        holder=raw.get("holder") or None,
                        revision=int(raw.get("revision", 0)),
                        rejected_writes=int(raw.get("rejected_writes", 0)),
                    )
                    if not rule(state):
                        await pipe.unwatch()
                        return False
                    pipe.multi()
                    pipe.hset(
                        key,
                        mapping={
                            "holder": state.holder or "",
                            "revision": state.revision,
                        },
                    )
                    if state.holder is not None:
                        pipe.sadd(self._former_key(surface), state.holder)
                    await pipe.execute()
                    return True
                except WatchError:
                    continue  # another change landed first: read again and re-apply the rule

    async def snapshot(self) -> dict[str, dict[str, object]]:
        result: dict[str, dict[str, object]] = {}
        for surface in self._surfaces:
            state = await self._read(surface)
            result[surface] = {
                "document": document_id(surface),
                "holder": state.holder,
                "revision": state.revision,
                "rejected_writes": state.rejected_writes,
            }
        return result

    async def holds(self, surface: str, user: str) -> bool:
        if surface not in self._surfaces:
            return False
        return (await self._read(surface)).holder == user

    async def request(
        self, surface: str, user: str, revision: int | None = None
    ) -> None:
        def rule(state: SurfaceControl) -> bool:
            _check_revision(state, revision)
            if state.holder == user:
                return False
            if state.holder is not None:
                raise ControlError("control_held")
            state.holder = user
            state.revision += 1
            return True

        await self._mutate(surface, rule)

    async def pass_to(
        self, surface: str, user: str, target: str, revision: int | None = None
    ) -> None:
        def rule(state: SurfaceControl) -> bool:
            _check_revision(state, revision)
            if state.holder != user:
                raise ControlError("not_holder")
            if not target:
                raise ControlError("invalid_target")
            state.holder = target
            state.revision += 1
            return True

        await self._mutate(surface, rule)

    async def release(
        self, surface: str, user: str, revision: int | None = None
    ) -> None:
        def rule(state: SurfaceControl) -> bool:
            _check_revision(state, revision)
            if state.holder != user:
                raise ControlError("not_holder")
            state.holder = None
            state.revision += 1
            return True

        await self._mutate(surface, rule)

    async def take(
        self, surface: str, user: str, is_teacher: bool, revision: int | None = None
    ) -> None:
        def rule(state: SurfaceControl) -> bool:
            _check_revision(state, revision)
            if not is_teacher:
                raise ControlError("teacher_only")
            if state.holder == user:
                return False
            state.holder = user
            state.revision += 1
            return True

        await self._mutate(surface, rule)

    async def release_for_user(self, user: str, only: str | None = None) -> list[str]:
        """Release the surfaces held by ``user`` (used on disconnect). Returns released surfaces.

        ``only`` limits the release to one surface, for the editor window that closed.
        """
        released = []
        for surface in [only] if only is not None else self._surfaces:

            def rule(state: SurfaceControl) -> bool:
                if state.holder != user:
                    return False
                state.holder = None
                state.revision += 1
                return True

            if await self._mutate(surface, rule):
                released.append(surface)
        return released

    async def record_rejected_write(self, surface: str) -> None:
        self._check_surface(surface)
        await self._redis.hincrby(self._key(surface), "rejected_writes", 1)

    async def refusal_code(
        self, surface: str, user: str, held_on_connection: bool
    ) -> str:
        """The stable code for a refused edit.

        ``unauthorized``: the user has never held this surface.
        ``stale_control``: this connection held control and has since lost it.
        ``reconnect_required``: the user held control earlier, and this is a new connection
        (for example after a disconnect), so offline edits cannot be kept.
        """
        self._check_surface(surface)
        if not await self._redis.sismember(self._former_key(surface), user):
            return "unauthorized"
        return "stale_control" if held_on_connection else "reconnect_required"


def _check_revision(state: SurfaceControl, revision: int | None) -> None:
    if revision is not None and revision != state.revision:
        raise ControlError("stale_control")
