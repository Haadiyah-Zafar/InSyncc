"""Control holders for shared surfaces (issue #20 technical proof).

Rules, from the approved decisions:
- Each surface (Python editor, whiteboard) has its own holder. Control on one surface does not
  grant control on another (issue #20 amendment, 10 Oct 2026).
- The holder can pass control on or release it. Control is released when the holder disconnects
  (P0-06 H1, approved by Anum; confirmed by Haadiyah Zafar on 9 Nov 2026).
- A teacher can always take control (P0-06 H1).
- Every change to a holder increments the surface revision, so a request with an old revision is
  stale and rejected.

Identity here is a placeholder taken from the connection query string. Authentication is issue #21,
so this module is a mechanism proof, not an authorization boundary.
"""

from __future__ import annotations

from dataclasses import dataclass

SURFACES: tuple[str, ...] = ("python-editor", "whiteboard")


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


class ControlRegistry:
    def __init__(self, surfaces: tuple[str, ...] = SURFACES) -> None:
        self._surfaces: dict[str, SurfaceControl] = {
            name: SurfaceControl() for name in surfaces
        }

    def _get(self, surface: str) -> SurfaceControl:
        try:
            return self._surfaces[surface]
        except KeyError:
            raise ControlError("unknown_surface") from None

    def snapshot(self) -> dict[str, dict[str, object]]:
        return {
            name: {
                "holder": state.holder,
                "revision": state.revision,
                "rejected_writes": state.rejected_writes,
            }
            for name, state in self._surfaces.items()
        }

    def holds(self, surface: str, user: str) -> bool:
        state = self._surfaces.get(surface)
        return state is not None and state.holder is not None and state.holder == user

    def request(self, surface: str, user: str, revision: int | None = None) -> None:
        state = self._get(surface)
        self._check_revision(state, revision)
        if state.holder == user:
            return
        if state.holder is not None:
            raise ControlError("control_held")
        state.holder = user
        state.revision += 1

    def pass_to(
        self, surface: str, user: str, target: str, revision: int | None = None
    ) -> None:
        state = self._get(surface)
        self._check_revision(state, revision)
        if state.holder != user:
            raise ControlError("not_holder")
        if not target:
            raise ControlError("invalid_target")
        state.holder = target
        state.revision += 1

    def release(self, surface: str, user: str, revision: int | None = None) -> None:
        state = self._get(surface)
        self._check_revision(state, revision)
        if state.holder != user:
            raise ControlError("not_holder")
        state.holder = None
        state.revision += 1

    def take(
        self, surface: str, user: str, is_teacher: bool, revision: int | None = None
    ) -> None:
        state = self._get(surface)
        self._check_revision(state, revision)
        if not is_teacher:
            raise ControlError("teacher_only")
        if state.holder == user:
            return
        state.holder = user
        state.revision += 1

    def release_for_user(self, user: str) -> list[str]:
        """Release every surface held by ``user`` (used on disconnect). Returns released surfaces."""
        released = []
        for name, state in self._surfaces.items():
            if state.holder == user:
                state.holder = None
                state.revision += 1
                released.append(name)
        return released

    def record_rejected_write(self, surface: str) -> None:
        self._get(surface).rejected_writes += 1

    @staticmethod
    def _check_revision(state: SurfaceControl, revision: int | None) -> None:
        if revision is not None and revision != state.revision:
            raise ControlError("stale_control")
