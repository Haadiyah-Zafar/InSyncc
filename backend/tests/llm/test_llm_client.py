"""LLMClient failover, validation and request identity (issue #18).

All provider behaviour is scripted (deterministic doubles, fault injection);
nothing here proves a hosted model works. See ``app.llm.smoke`` for that.
"""

import asyncio
import logging

import pytest
from app.llm.client import LLMClient
from app.llm.errors import (
    LEARNER_MESSAGES,
    FailureKind,
    IdempotencyConflict,
    LLMConfigurationError,
    LLMRequestError,
    LLMUnavailable,
    LLMUnverified,
    Outcome,
    OutputRejected,
)
from app.llm.policy import Mode, Operation, RouteRegistry
from app.llm.testing import Step, fail, ok
from app.llm.transport import ChatMessage, ChatReply
from llmsupport import registry_data
from pydantic import BaseModel, ConfigDict

GOOD = '{"explanation": "A list keeps items in order.", "check_question": "Why?"}'
MESSAGES = (
    ChatMessage("system", "You are the InSync tutor."),
    ChatMessage("user", "Explain lists."),
)


class TutorReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str
    check_question: str


def generate(llm: LLMClient, request_id="req-1", **overrides):
    arguments = {
        "operation": Operation.TUTOR_REPLY,
        "request_id": request_id,
        "messages": MESSAGES,
        "schema": TutorReply,
    }
    arguments.update(overrides)
    return asyncio.run(llm.generate(**arguments))


def outcomes(error_or_generation) -> list[tuple[str, str]]:
    return [(item.model, item.outcome) for item in error_or_generation.attempts]


# --- normal path ---------------------------------------------------------------


def test_primary_route_answers(llm, transport):
    transport.add("m1", ok(GOOD))
    result = generate(llm)
    assert result.value == TutorReply(
        explanation="A list keeps items in order.", check_question="Why?"
    )
    assert result.model == "m1"
    assert transport.models_called == ["m1"]
    assert result.ai_generated and not result.fell_back
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (100, 50)
    request = transport.calls[0]
    assert request.max_output_tokens == 100
    assert request.allow_provider_fallbacks is False


def test_operation_preference_orders_routes(make_registry, transport, clock):
    data = registry_data()
    data["operations"]["quiz_draft"]["prefer"] = ["m3"]
    data["operations"]["quiz_draft"]["exclude"] = ["m1"]
    registry = RouteRegistry.model_validate(data)
    assert [route.model for route in registry.eligible(Operation.QUIZ_DRAFT)] == [
        "m3",
        "m2",
        "m4",
        "m5",
    ]
    llm = LLMClient(registry, transport, clock=clock, sleep=clock.sleep)
    transport.add("m3", fail(FailureKind.SERVER_ERROR, 502))
    transport.add("m2", ok(GOOD))
    generate(llm, operation=Operation.QUIZ_DRAFT)
    assert transport.models_called == ["m3", "m2"]


# --- transient failures and failover -------------------------------------------


def test_rate_limited_primary_fails_over_and_cools_down(llm, transport, clock):
    transport.add("m1", fail(FailureKind.RATE_LIMITED, 429, retry_after_s=30))
    transport.add("m2", ok(GOOD), ok(GOOD))
    first = generate(llm, "a")
    assert outcomes(first) == [("m1", "rate_limited"), ("m2", "ok")]
    assert first.fell_back

    # While m1 cools down, the next request starts at m2 without calling m1.
    generate(llm, "b")
    assert transport.models_called == ["m1", "m2", "m2"]

    # After Retry-After, m1 is tried first again (recovered route).
    clock.advance(31)
    transport.add("m1", ok(GOOD))
    assert generate(llm, "c").model == "m1"


def test_rate_limit_without_retry_after_uses_default_cooldown(llm, transport, clock):
    transport.add("m1", fail(FailureKind.RATE_LIMITED, 429))
    transport.add("m2", ok(GOOD), ok(GOOD), ok(GOOD))
    generate(llm, "a")
    clock.advance(59)
    generate(llm, "b")
    assert transport.models_called == ["m1", "m2", "m2"]
    clock.advance(2)
    transport.add("m1", ok(GOOD))
    assert generate(llm, "c").model == "m1"


def test_successive_failures_stop_at_three_models(llm, transport):
    transport.add("m1", fail(FailureKind.SERVER_ERROR, 503))
    transport.add("m2", fail(FailureKind.CONNECTION))
    transport.add("m3", Step(reply=GOOD, latency_s=25))  # slower than 20 s
    transport.add("m4", ok(GOOD))
    with pytest.raises(LLMUnavailable) as caught:
        generate(llm)
    # S8: first try plus two retries; m4 is never reached by this request.
    assert transport.models_called == ["m1", "m2", "m3"]
    assert outcomes(caught.value) == [
        ("m1", "server_error"),
        ("m2", "connection"),
        ("m3", "timeout"),
    ]
    assert caught.value.outcome is Outcome.UNAVAILABLE
    assert caught.value.learner_message == (
        "The tutor is not active right now. Please wait a few minutes and try again."
    )


def test_attempt_timeout_is_twenty_seconds(llm, transport, clock):
    transport.add("m1", Step(reply=GOOD, latency_s=60))
    transport.add("m2", ok(GOOD))
    start = clock.now
    result = generate(llm)
    assert outcomes(result)[0] == ("m1", "timeout")
    assert result.attempts[0].elapsed_ms == 20_000
    assert clock.now - start == pytest.approx(20.5)


def test_interactive_deadline_caps_the_last_attempt(llm, transport, clock):
    for model in ("m1", "m2", "m3"):
        transport.add(model, Step(reply=GOOD, latency_s=21))
    start = clock.now
    with pytest.raises(LLMUnavailable) as caught:
        generate(llm)
    # 20 s + 20 s, then only 5 s are left of the 45 s deadline.
    assert [item.elapsed_ms for item in caught.value.attempts] == [
        20_000,
        20_000,
        5_000,
    ]
    assert clock.now - start == pytest.approx(45.0)


def test_deadline_stops_before_attempt_cap(make_registry, transport, clock):
    llm = LLMClient(
        make_registry(interactive_deadline_s=30.0),
        transport,
        clock=clock,
        sleep=clock.sleep,
    )
    transport.add("m1", Step(reply=GOOD, latency_s=21))
    transport.add("m2", Step(reply=GOOD, latency_s=21))
    with pytest.raises(LLMUnavailable) as caught:
        generate(llm)
    assert transport.models_called == ["m1", "m2"]
    assert caught.value.detail == "deadline"


def test_background_mode_has_the_longer_deadline(make_registry, transport, clock):
    llm = LLMClient(
        make_registry(("m1",), max_models_per_operation=1),
        transport,
        clock=clock,
        sleep=clock.sleep,
    )
    # The only route is cooling for 90 s: interactive gives up, background waits.
    transport.add("m1", fail(FailureKind.RATE_LIMITED, 429, retry_after_s=90))
    with pytest.raises(LLMUnavailable):
        generate(llm, "a")
    with pytest.raises(LLMUnavailable) as caught:
        generate(llm, "b")
    assert caught.value.detail == "no_eligible_route"
    transport.add("m1", ok(GOOD))
    result = generate(llm, "c", mode=Mode.BACKGROUND)
    assert result.model == "m1"
    assert transport.models_called == ["m1", "m1"]


# --- account-wide and non-transient failures -----------------------------------


def test_exhausted_quota_domain_skips_every_shared_route(llm, transport, clock):
    transport.add("m1", fail(FailureKind.QUOTA_EXHAUSTED, 429, retry_after_s=3600))
    with pytest.raises(LLMUnavailable) as caught:
        generate(llm, "a")
    assert outcomes(caught.value) == [("m1", "quota_exhausted")]
    # Every route shares the account: later requests send nothing.
    with pytest.raises(LLMUnavailable):
        generate(llm, "b")
    assert transport.models_called == ["m1"]
    assert {status.state for status in llm.health.status(llm.registry.routes)} == {
        "quota_blocked"
    }
    clock.advance(3601)
    transport.add("m1", ok(GOOD))
    assert generate(llm, "c").model == "m1"


def test_authentication_failure_is_distinct_and_does_not_walk_the_chain(llm, transport):
    transport.add("m1", fail(FailureKind.AUTHENTICATION, 401))
    with pytest.raises(LLMConfigurationError) as caught:
        generate(llm)
    assert transport.models_called == ["m1"]
    assert caught.value.outcome is Outcome.CONFIGURATION
    assert caught.value.learner_message.startswith("InSync is temporarily down.")


def test_invalid_request_is_distinct_and_does_not_walk_the_chain(llm, transport):
    transport.add("m1", fail(FailureKind.INVALID_REQUEST, 400))
    with pytest.raises(LLMRequestError):
        generate(llm)
    assert transport.models_called == ["m1"]
    # A rejected request says nothing about route health.
    assert llm.health.status(llm.registry.routes)[0].state == "closed"


def test_withdrawn_route_is_skipped_until_probe(llm, transport, clock):
    transport.add("m1", fail(FailureKind.ROUTE_UNAVAILABLE, 404))
    transport.add("m2", ok(GOOD), ok(GOOD))
    generate(llm, "a")
    generate(llm, "b")
    assert transport.models_called == ["m1", "m2", "m2"]
    assert llm.health.status(llm.registry.routes)[0].state == "open"


# --- circuit breaker and recovery probes ---------------------------------------


def test_breaker_opens_after_three_failures_and_probe_recovers(llm, transport, clock):
    for index in range(3):
        transport.add("m1", fail(FailureKind.SERVER_ERROR, 502))
        transport.add("m2", ok(GOOD))
        generate(llm, f"fail-{index}")
    assert llm.health.status(llm.registry.routes)[0].state == "open"

    transport.add("m2", ok(GOOD))
    generate(llm, "while-open")
    assert transport.models_called[-1] == "m2"

    clock.advance(301)
    assert llm.health.status(llm.registry.routes)[0].state == "half_open"
    transport.add("m1", ok(GOOD))
    assert generate(llm, "probe").model == "m1"
    assert llm.health.status(llm.registry.routes)[0].state == "closed"


def test_failed_probe_reopens_the_breaker(llm, transport, clock):
    for index in range(3):
        transport.add("m1", fail(FailureKind.TIMEOUT))
        transport.add("m2", ok(GOOD))
        generate(llm, f"fail-{index}")
    clock.advance(301)
    transport.add("m1", fail(FailureKind.SERVER_ERROR, 503))
    transport.add("m2", ok(GOOD))
    assert generate(llm, "probe").model == "m2"
    status = llm.health.status(llm.registry.routes)[0]
    assert status.state == "open"
    assert status.available_in_s == pytest.approx(300 - 0.5)


# --- output validation and regeneration ----------------------------------------


def test_malformed_output_regenerates_once_on_the_next_route(llm, transport):
    transport.add("m1", ok("Sure! Here is your answer: lists are ordered."))
    transport.add("m2", ok(GOOD))
    result = generate(llm)
    assert outcomes(result) == [("m1", "invalid_output:not_json_object"), ("m2", "ok")]
    # The invalid reply still used tokens; they are counted.
    assert result.usage.prompt_tokens == 200


def test_second_invalid_output_stops_as_unverified(llm, transport):
    transport.add("m1", ok('{"explanation": "x"}'))  # missing check_question
    transport.add("m2", ok('{"explanation": "x", "check_question": "y", "extra": 1}'))
    transport.add("m3", ok(GOOD))
    with pytest.raises(LLMUnverified) as caught:
        generate(llm)
    assert transport.models_called == ["m1", "m2"]
    assert outcomes(caught.value) == [
        ("m1", "invalid_output:schema_mismatch"),
        ("m2", "invalid_output:schema_mismatch"),
    ]
    assert caught.value.learner_message == LEARNER_MESSAGES[Outcome.UNVERIFIED]


def test_operation_validator_rejects_content(llm, transport):
    def no_answer_reveal(reply: TutorReply) -> None:
        if "answer is" in reply.explanation.lower():
            raise OutputRejected("reveals_answer")

    transport.add(
        "m1", ok('{"explanation": "The answer is B.", "check_question": "?"}')
    )
    transport.add("m2", ok(GOOD))
    result = generate(llm, validator=no_answer_reveal)
    assert outcomes(result)[0] == ("m1", "invalid_output:reveals_answer")
    assert result.model == "m2"


def test_last_attempt_invalid_reports_unverified(llm, transport):
    transport.add("m1", fail(FailureKind.SERVER_ERROR, 503))
    transport.add("m2", fail(FailureKind.SERVER_ERROR, 503))
    transport.add("m3", ok("not json"))
    with pytest.raises(LLMUnverified):
        generate(llm)


def test_validation_failure_does_not_count_against_route_health(llm, transport):
    for index in range(4):
        transport.add("m1", ok("not json"))
        transport.add("m2", ok(GOOD))
        generate(llm, f"r{index}")
    assert llm.health.status(llm.registry.routes)[0].state == "closed"


# --- logical request identity --------------------------------------------------


def test_repeated_request_id_returns_the_first_result(llm, transport):
    transport.add("m1", ok(GOOD))
    first = generate(llm, "same")
    second = generate(llm, "same")
    assert second is first
    assert transport.models_called == ["m1"]


def test_request_id_reuse_for_different_request_is_rejected(llm, transport):
    transport.add("m1", ok(GOOD))
    generate(llm, "same")
    with pytest.raises(IdempotencyConflict):
        generate(llm, "same", messages=(ChatMessage("user", "Explain loops."),))


def test_failures_are_not_cached(llm, transport, clock):
    transport.add("m1", fail(FailureKind.QUOTA_EXHAUSTED, 429, retry_after_s=10))
    with pytest.raises(LLMUnavailable):
        generate(llm, "same")
    clock.advance(11)
    transport.add("m1", ok(GOOD))
    assert generate(llm, "same").model == "m1"


def test_concurrent_duplicates_share_one_provider_call(make_registry, clock):
    calls = []

    class Slow:
        async def complete(self, request, *, timeout_s):
            calls.append(request.model)
            await asyncio.sleep(0.01)
            return ChatReply(GOOD)

    llm = LLMClient(make_registry(), Slow(), clock=clock, sleep=clock.sleep)

    async def both():
        arguments = dict(
            operation=Operation.TUTOR_REPLY,
            request_id="dup",
            messages=MESSAGES,
            schema=TutorReply,
        )
        return await asyncio.gather(
            llm.generate(**arguments), llm.generate(**arguments)
        )

    first, second = asyncio.run(both())
    assert first is second
    assert calls == ["m1"]


def test_cancellation_stops_the_call_and_caches_nothing(make_registry, clock):
    seen = []

    class Hanging:
        async def complete(self, request, *, timeout_s):
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                seen.append("cancelled")
                raise

    llm = LLMClient(make_registry(), Hanging(), clock=clock, sleep=clock.sleep)

    async def cancel_it():
        task = asyncio.create_task(
            llm.generate(
                operation=Operation.TUTOR_REPLY,
                request_id="c",
                messages=MESSAGES,
                schema=TutorReply,
            )
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)

    asyncio.run(cancel_it())
    assert seen == ["cancelled"]
    assert llm._results == {} and llm._in_flight == {}
    # Cancellation is not evidence against the route.
    assert llm.health.status(llm.registry.routes)[0].state == "closed"


# --- request checks and logging ------------------------------------------------


@pytest.mark.parametrize("request_id", ["", "has space", "x" * 129, "a\nb"])
def test_request_id_must_be_safe(llm, transport, request_id):
    with pytest.raises(LLMRequestError):
        generate(llm, request_id)
    assert transport.calls == []


def test_oversized_prompt_is_rejected_before_any_call(llm, transport):
    with pytest.raises(LLMRequestError):
        generate(llm, messages=(ChatMessage("user", "x" * 2001),))
    assert transport.calls == []


def test_logs_hold_no_prompt_output_or_learner_content(llm, transport, caplog):
    secret_prompt = "Learner Ayesha got question 4 wrong twice"
    transport.add("m1", ok("not json; private draft text"))
    transport.add("m2", ok(GOOD))
    with caplog.at_level(logging.INFO, logger="insync.llm"):
        generate(llm, messages=(ChatMessage("user", secret_prompt),))
    text = caplog.text
    assert "llm_attempt" in text and "llm_request" in text
    assert "fallback=yes" in text and "model=m2" in text
    for private in ("Ayesha", "question 4", "private draft", "A list keeps"):
        assert private not in text
