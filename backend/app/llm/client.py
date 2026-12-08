"""LLMClient: bounded failover across ranked free routes on OpenRouter and Groq (#18).

One logical request (``request_id``) makes at most ``max_models_per_operation``
attempts (P0-07 S8: one first try plus two retries, each on a different model),
each limited to ``attempt_timeout_s`` and all inside the mode's total deadline
(S8a). One validation regeneration (S9) is allowed inside the same cap. Routes
cooling down, with an open breaker, or on a blocked quota domain are skipped;
the next request continues down the pool. No streaming: callers only
ever see a complete, validated object or an ``LLMError``.

Logical identity: a repeated ``request_id`` with the same request returns the
first result (or joins the in-flight call) without a new provider call, so a
retry by the caller cannot create a second quiz draft, hint or recommendation.
Reusing an ID for a different request raises ``IdempotencyConflict``. Failures
are not cached, so the learner can try again with the same ID.

Logs: one line per attempt and one per request, with request ID, operation,
model, outcome, timing and token counts (S13: tokens, not money). Never prompts,
outputs, learner data or credentials.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.llm.errors import (
    FailureKind,
    IdempotencyConflict,
    LLMConfigurationError,
    LLMError,
    LLMRequestError,
    LLMUnavailable,
    LLMUnverified,
    OutputRejected,
    ProviderError,
)
from app.llm.health import RouteHealth
from app.llm.output import parse_output
from app.llm.policy import Gateway, Mode, Operation, Route, RouteRegistry
from app.llm.transport import ChatMessage, ChatRequest, ChatTransport, Usage

logger = logging.getLogger("insync.llm")

REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
# Do not start an attempt with less time than this left before the deadline.
MIN_ATTEMPT_S = 1.0


@dataclass(frozen=True)
class AttemptRecord:
    model: str
    # "ok", a FailureKind value, "invalid_output:<reason>" or "cancelled".
    outcome: str
    elapsed_ms: int
    usage: Usage = field(default_factory=Usage)


@dataclass(frozen=True)
class Generation[T: BaseModel]:
    request_id: str
    operation: Operation
    value: T
    model: str
    attempts: tuple[AttemptRecord, ...]
    usage: Usage
    # Labels for the UI (P0-05 Decision A): every LLM output is AI-generated.
    ai_generated: bool = True

    @property
    def fell_back(self) -> bool:
        return len(self.attempts) > 1


@dataclass
class _InFlight:
    task: asyncio.Task
    fingerprint: str
    waiters: int = 0


def _fingerprint(
    operation: Operation,
    messages: Sequence[ChatMessage],
    schema: type[BaseModel],
    mode: Mode,
) -> str:
    material = json.dumps(
        {
            "operation": operation.value,
            "mode": mode.value,
            "schema": f"{schema.__module__}.{schema.__qualname__}",
            "messages": [[message.role, message.content] for message in messages],
        },
        sort_keys=True,
    )
    return hashlib.sha256(material.encode()).hexdigest()


class LLMClient:
    def __init__(
        self,
        registry: RouteRegistry,
        transport: ChatTransport | Mapping[Gateway, ChatTransport],
        *,
        health: RouteHealth | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        result_ttl_s: float = 900.0,
        max_cached_results: int = 1024,
    ):
        self.registry = registry
        # One transport per gateway. A single transport serves every gateway
        # (used by tests). Routes whose gateway has no transport (no key) are
        # skipped.
        if isinstance(transport, Mapping):
            self._transports = dict(transport)
        else:
            self._transports = {gateway: transport for gateway in Gateway}
        self._clock = clock
        self._sleep = sleep
        self.health = health or RouteHealth(registry.policy, clock)
        self._result_ttl_s = result_ttl_s
        self._max_cached = max_cached_results
        self._results: OrderedDict[tuple[str, str], tuple[str, float, Generation]] = (
            OrderedDict()
        )
        self._in_flight: dict[tuple[str, str], _InFlight] = {}

    async def generate[T: BaseModel](
        self,
        *,
        operation: Operation,
        request_id: str,
        messages: Sequence[ChatMessage],
        schema: type[T],
        validator: Callable[[T], None] | None = None,
        mode: Mode = Mode.INTERACTIVE,
    ) -> Generation[T]:
        """Return a validated result or raise an LLMError subclass."""
        if not REQUEST_ID.fullmatch(request_id):
            raise LLMRequestError("request_id must be 1-128 of [A-Za-z0-9._:-]")
        messages = tuple(messages)
        fingerprint = _fingerprint(operation, messages, schema, mode)
        key = (operation.value, request_id)

        cached = self._cached(key)
        if cached is not None:
            if cached[0] != fingerprint:
                raise IdempotencyConflict("request_id reused for a different request")
            logger.info(
                "llm_request_replayed request_id=%s operation=%s",
                request_id,
                operation.value,
            )
            return cached[1]

        entry = self._in_flight.get(key)
        if entry is not None and entry.fingerprint != fingerprint:
            raise IdempotencyConflict("request_id reused for a different request")
        if entry is None:
            task = asyncio.create_task(
                self._run(operation, request_id, messages, schema, validator, mode)
            )
            entry = _InFlight(task, fingerprint)
            self._in_flight[key] = entry
            task.add_done_callback(
                lambda done: self._finish(key, fingerprint, entry, done)
            )
        entry.waiters += 1
        try:
            return await asyncio.shield(entry.task)
        except asyncio.CancelledError:
            # The provider call stops only when every caller has gone.
            if entry.waiters == 1 and not entry.task.done():
                entry.task.cancel()
            raise
        finally:
            entry.waiters -= 1

    def _cached(self, key: tuple[str, str]) -> tuple[str, Generation] | None:
        item = self._results.get(key)
        if item is None:
            return None
        fingerprint, expires, generation = item
        if expires <= self._clock():
            del self._results[key]
            return None
        return fingerprint, generation

    def _finish(
        self,
        key: tuple[str, str],
        fingerprint: str,
        entry: _InFlight,
        task: asyncio.Task,
    ) -> None:
        if self._in_flight.get(key) is entry:
            del self._in_flight[key]
        if task.cancelled() or task.exception() is not None:
            return
        self._results[key] = (
            fingerprint,
            self._clock() + self._result_ttl_s,
            task.result(),
        )
        self._results.move_to_end(key)
        while len(self._results) > self._max_cached:
            self._results.popitem(last=False)

    def _pick(self, candidates: Sequence[Route], tried: set[str]) -> Route | None:
        for route in candidates:
            if route.model not in tried and self.health.is_available(route):
                return route
        return None

    def _usable(self, operation: Operation) -> tuple[Route, ...]:
        return tuple(
            route
            for route in self.registry.eligible(operation)
            if route.gateway in self._transports
        )

    async def _run[T: BaseModel](
        self,
        operation: Operation,
        request_id: str,
        messages: tuple[ChatMessage, ...],
        schema: type[T],
        validator: Callable[[T], None] | None,
        mode: Mode,
    ) -> Generation[T]:
        routing = self.registry.operations[operation]
        policy = self.registry.policy
        if not messages:
            raise LLMRequestError("no messages")
        if sum(len(message.content) for message in messages) > routing.max_prompt_chars:
            raise LLMRequestError("prompt exceeds the operation's max_prompt_chars")

        started = self._clock()
        deadline = started + policy.deadline_s(mode)
        candidates = self._usable(operation)
        if not candidates:
            raise LLMConfigurationError("no gateway key is set for this operation")
        tried: set[str] = set()
        attempts: list[AttemptRecord] = []
        usage = Usage()
        invalid_outputs = 0
        stop = "attempts_exhausted"

        def fail(error_type: type[LLMError], detail: str) -> LLMError:
            self._log_result(request_id, operation, detail, None, attempts, usage)
            return error_type(detail, tuple(attempts))

        while len(attempts) < policy.max_models_per_operation:
            if deadline - self._clock() < MIN_ATTEMPT_S:
                stop = "deadline"
                break
            route = self._pick(candidates, tried)
            if route is None:
                waiting = [route for route in candidates if route.model not in tried]
                ready_at = self.health.next_available_at(waiting)
                now = self._clock()
                if (
                    ready_at is None
                    or ready_at <= now
                    or ready_at + MIN_ATTEMPT_S > deadline
                ):
                    stop = "no_eligible_route"
                    break
                await self._sleep(ready_at - now)
                continue

            tried.add(route.model)
            self.health.begin(route)
            timeout_s = min(policy.attempt_timeout_s, deadline - self._clock())
            attempt_start = self._clock()
            request = ChatRequest(
                model=route.model,
                messages=messages,
                max_output_tokens=routing.max_output_tokens,
                allow_provider_fallbacks=route.allow_provider_fallbacks,
            )
            try:
                async with asyncio.timeout(timeout_s):
                    transport = self._transports[route.gateway]
                    reply = await transport.complete(request, timeout_s=timeout_s)
            except asyncio.CancelledError:
                self.health.release(route)
                attempts.append(self._attempt(route, "cancelled", attempt_start))
                self._log_result(
                    request_id, operation, "cancelled", None, attempts, usage
                )
                raise
            except (ProviderError, TimeoutError) as caught:
                error = (
                    caught
                    if isinstance(caught, ProviderError)
                    else ProviderError(FailureKind.TIMEOUT)
                )
                record = self._attempt(route, error.kind.value, attempt_start)
                attempts.append(record)
                self._log_attempt(request_id, operation, route, record, error.status)
                if error.kind is FailureKind.INVALID_REQUEST:
                    self.health.release(route)
                    raise fail(LLMRequestError, "provider rejected the request")
                # A rejected key blocks that gateway's quota domain; other
                # gateways may still answer (P0-07 §10: independent accounts).
                self.health.record_failure(route, error)
                continue

            self.health.record_success(route)
            usage = usage + reply.usage
            try:
                value = parse_output(reply.content, schema, validator)
            except OutputRejected as rejected:
                invalid_outputs += 1
                record = self._attempt(
                    route,
                    f"invalid_output:{rejected.reason}",
                    attempt_start,
                    reply.usage,
                )
                attempts.append(record)
                self._log_attempt(request_id, operation, route, record, None)
                if invalid_outputs > policy.max_regenerations:
                    raise fail(LLMUnverified, "output failed validation") from None
                continue

            record = self._attempt(route, "ok", attempt_start, reply.usage)
            attempts.append(record)
            self._log_attempt(request_id, operation, route, record, None)
            self._log_result(request_id, operation, "ok", route.model, attempts, usage)
            return Generation(
                request_id=request_id,
                operation=operation,
                value=value,
                model=route.model,
                attempts=tuple(attempts),
                usage=usage,
            )

        if attempts and attempts[-1].outcome.startswith("invalid_output:"):
            raise fail(LLMUnverified, "output failed validation")
        if attempts and all(
            attempt.outcome == FailureKind.AUTHENTICATION.value for attempt in attempts
        ):
            raise fail(LLMConfigurationError, "provider rejected credentials")
        raise fail(LLMUnavailable, stop)

    def _attempt(
        self, route: Route, outcome: str, started: float, usage: Usage | None = None
    ) -> AttemptRecord:
        elapsed_ms = int((self._clock() - started) * 1000)
        return AttemptRecord(route.model, outcome, elapsed_ms, usage or Usage())

    @staticmethod
    def _log_attempt(
        request_id: str,
        operation: Operation,
        route: Route,
        record: AttemptRecord,
        status: int | None,
    ) -> None:
        logger.info(
            "llm_attempt request_id=%s operation=%s gateway=%s model=%s rank=%d "
            "outcome=%s status=%s elapsed_ms=%d prompt_tokens=%d completion_tokens=%d",
            request_id,
            operation.value,
            route.gateway.value,
            route.model,
            route.rank,
            record.outcome,
            status if status is not None else "-",
            record.elapsed_ms,
            record.usage.prompt_tokens,
            record.usage.completion_tokens,
        )

    @staticmethod
    def _log_result(
        request_id: str,
        operation: Operation,
        outcome: str,
        model: str | None,
        attempts: Sequence[AttemptRecord],
        usage: Usage,
    ) -> None:
        logger.info(
            "llm_request request_id=%s operation=%s outcome=%s model=%s attempts=%d "
            "fallback=%s prompt_tokens=%d completion_tokens=%d",
            request_id,
            operation.value,
            outcome,
            model or "-",
            len(attempts),
            "yes" if len(attempts) > 1 else "no",
            usage.prompt_tokens,
            usage.completion_tokens,
        )
