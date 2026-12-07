"""Route cooldowns, circuit breakers and quota-domain blocks (issue #18).

State is per process and temporary: a restart starts every route healthy, which
is safe because the first failure re-learns it. Numbers come from the
``[policy]`` table (cooldown and breaker values are provisional).

- Cooldown: a route that answered 429 (or sent Retry-After) is skipped until
  Retry-After, or ``cooldown_default_s`` when absent.
- Breaker: ``breaker_failure_threshold`` consecutive transient failures, or a
  withdrawn route (403/404), open the breaker for ``probe_interval_s``. After
  that one real request may use the route as a recovery probe (half-open):
  success closes the breaker, failure reopens it. No synthetic probe requests
  are sent, so recovery checks never spend the shared daily quota on their own.
- Quota domain: an account-wide limit (daily/minute cap, 402) or a rejected key
  blocks every route sharing that domain until its reset.
"""

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from app.llm.errors import TRANSIENT, FailureKind, ProviderError
from app.llm.policy import FailoverPolicy, Route


@dataclass
class _RouteState:
    cooldown_until: float = 0.0
    consecutive_failures: int = 0
    open_until: float | None = None  # breaker open while now < open_until
    probe_in_flight: bool = False


@dataclass(frozen=True)
class RouteStatus:
    model: str
    state: str  # "closed", "cooling", "open", "half_open", "quota_blocked"
    available_in_s: float
    consecutive_failures: int


class RouteHealth:
    def __init__(
        self,
        policy: FailoverPolicy,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._policy = policy
        self._clock = clock
        self._routes: dict[str, _RouteState] = {}
        self._domains: dict[str, float] = {}

    def now(self) -> float:
        return self._clock()

    def _state(self, route: Route) -> _RouteState:
        return self._routes.setdefault(route.model, _RouteState())

    def available_at(self, route: Route) -> float:
        """Earliest time the route may be tried (now or earlier means available)."""
        state = self._state(route)
        moments = [self._domains.get(route.quota_domain, 0.0), state.cooldown_until]
        if state.open_until is not None:
            moments.append(state.open_until)
        return max(moments)

    def is_available(self, route: Route) -> bool:
        state = self._state(route)
        if self.available_at(route) > self.now():
            return False
        # Half-open: allow exactly one concurrent recovery probe.
        return not (state.open_until is not None and state.probe_in_flight)

    def begin(self, route: Route) -> None:
        state = self._state(route)
        if state.open_until is not None:
            state.probe_in_flight = True

    def record_success(self, route: Route) -> None:
        """The route answered (even if its output later failed validation)."""
        state = self._state(route)
        state.consecutive_failures = 0
        state.open_until = None
        state.probe_in_flight = False

    def release(self, route: Route) -> None:
        """The attempt ended without evidence either way (cancelled, bad request)."""
        self._state(route).probe_in_flight = False

    def record_failure(self, route: Route, error: ProviderError) -> None:
        now = self.now()
        state = self._state(route)
        was_probe = state.probe_in_flight
        state.probe_in_flight = False
        default = self._policy.cooldown_default_s
        if error.kind is FailureKind.QUOTA_EXHAUSTED:
            wait = error.retry_after_s if error.retry_after_s is not None else default
            self._block_domain(route.quota_domain, now + wait)
            return
        if error.kind is FailureKind.AUTHENTICATION:
            self._block_domain(route.quota_domain, now + default)
            return
        if error.kind is FailureKind.ROUTE_UNAVAILABLE:
            state.open_until = now + self._policy.probe_interval_s
            return
        if error.kind not in TRANSIENT:
            return
        state.consecutive_failures += 1
        if error.retry_after_s is not None:
            state.cooldown_until = max(state.cooldown_until, now + error.retry_after_s)
        elif error.kind is FailureKind.RATE_LIMITED:
            state.cooldown_until = max(state.cooldown_until, now + default)
        if was_probe or state.consecutive_failures >= (
            self._policy.breaker_failure_threshold
        ):
            state.open_until = now + self._policy.probe_interval_s

    def _block_domain(self, domain: str, until: float) -> None:
        self._domains[domain] = max(self._domains.get(domain, 0.0), until)

    def next_available_at(self, routes: Iterable[Route]) -> float | None:
        moments = [self.available_at(route) for route in routes]
        return min(moments) if moments else None

    def status(self, routes: Iterable[Route]) -> list[RouteStatus]:
        """Observability snapshot; contains no request data."""
        now = self.now()
        result = []
        for route in routes:
            state = self._state(route)
            wait = max(0.0, self.available_at(route) - now)
            if self._domains.get(route.quota_domain, 0.0) > now:
                label = "quota_blocked"
            elif state.open_until is not None:
                label = "open" if state.open_until > now else "half_open"
            elif state.cooldown_until > now:
                label = "cooling"
            else:
                label = "closed"
            result.append(
                RouteStatus(route.model, label, wait, state.consecutive_failures)
            )
        return result
