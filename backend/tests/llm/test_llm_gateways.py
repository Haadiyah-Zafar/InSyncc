"""Two independent gateways: Groq transport and cross-gateway failover (#18).

P0-07 section 10 (approved 8 Dec 2026) added Groq beside OpenRouter. Each gateway
is its own account and quota domain. Doubles only; no network, no quota.
"""

import asyncio
import json

import httpx
import pytest
from app.llm.client import LLMClient
from app.llm.errors import FailureKind, LLMConfigurationError, ProviderError
from app.llm.policy import Gateway, Operation, RouteRegistry
from app.llm.testing import FakeClock, ScriptedChatTransport, fail, ok
from app.llm.transport import ChatMessage, ChatRequest, GroqTransport
from llmsupport import POLICY
from pydantic import BaseModel, ConfigDict, SecretStr

GOOD = '{"explanation": "A list keeps items in order.", "check_question": "Why?"}'
KEY = "gsk-test-not-a-real-key"


class TutorReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    explanation: str
    check_question: str


def two_gateway_registry() -> RouteRegistry:
    routes = [
        ("g1", "groq", "groq"),
        ("o1", "openrouter", "openrouter"),
        ("g2", "groq", "groq"),
        ("o2", "openrouter", "openrouter"),
    ]
    return RouteRegistry.model_validate(
        {
            "policy": POLICY,
            "quota_domains": {
                "groq": {"description": "Groq account"},
                "openrouter": {"description": "OpenRouter account"},
            },
            "routes": [
                {
                    "model": model,
                    "rank": rank,
                    "gateway": gateway,
                    "quota_domain": domain,
                }
                for rank, (model, gateway, domain) in enumerate(routes, start=1)
            ],
            "operations": {
                operation.value: {"max_output_tokens": 100, "max_prompt_chars": 2000}
                for operation in Operation
            },
        }
    )


def generate(llm, request_id="r"):
    return asyncio.run(
        llm.generate(
            operation=Operation.TUTOR_REPLY,
            request_id=request_id,
            messages=(ChatMessage("user", "Explain lists as JSON."),),
            schema=TutorReply,
        )
    )


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def groq(clock):
    return ScriptedChatTransport(clock)


@pytest.fixture
def openrouter(clock):
    return ScriptedChatTransport(clock)


@pytest.fixture
def llm(clock, groq, openrouter):
    return LLMClient(
        two_gateway_registry(),
        {Gateway.GROQ: groq, Gateway.OPENROUTER: openrouter},
        clock=clock,
        sleep=clock.sleep,
    )


# --- routing across gateways ---------------------------------------------------


def test_each_route_uses_its_own_gateway(llm, groq, openrouter):
    groq.add("g1", fail(FailureKind.SERVER_ERROR, 503))
    openrouter.add("o1", ok(GOOD))
    result = generate(llm)
    assert result.model == "o1"
    assert groq.models_called == ["g1"]
    assert openrouter.models_called == ["o1"]


def test_rejected_groq_key_fails_over_to_openrouter(llm, groq, openrouter):
    groq.add("g1", fail(FailureKind.AUTHENTICATION, 401))
    openrouter.add("o1", ok(GOOD), ok(GOOD))
    first = generate(llm, "a")
    assert [(a.model, a.outcome) for a in first.attempts] == [
        ("g1", "authentication"),
        ("o1", "ok"),
    ]
    # The whole Groq account is blocked; the next request skips g1 and g2.
    generate(llm, "b")
    assert groq.models_called == ["g1"]
    states = {s.model: s.state for s in llm.health.status(llm.registry.routes)}
    assert states["g2"] == "quota_blocked" and states["o2"] == "closed"


def test_both_keys_rejected_is_a_configuration_error(llm, groq, openrouter):
    groq.add("g1", fail(FailureKind.AUTHENTICATION, 401))
    openrouter.add("o1", fail(FailureKind.AUTHENTICATION, 401))
    with pytest.raises(LLMConfigurationError):
        generate(llm)
    assert groq.models_called == ["g1"] and openrouter.models_called == ["o1"]


def test_exhausted_openrouter_account_leaves_groq_working(llm, groq, openrouter):
    groq.add("g1", fail(FailureKind.RATE_LIMITED, 429, retry_after_s=30))
    openrouter.add("o1", fail(FailureKind.QUOTA_EXHAUSTED, 429, retry_after_s=3600))
    groq.add("g2", ok(GOOD), ok(GOOD))
    result = generate(llm, "a")
    assert result.model == "g2"
    # Later: OpenRouter is still blocked and g1 is cooling, so g2 answers alone.
    assert generate(llm, "b").model == "g2"
    assert openrouter.models_called == ["o1"]


def test_gateway_without_a_key_is_skipped(clock, groq):
    llm = LLMClient(
        two_gateway_registry(), {Gateway.GROQ: groq}, clock=clock, sleep=clock.sleep
    )
    groq.add("g1", fail(FailureKind.SERVER_ERROR, 503))
    groq.add("g2", ok(GOOD))
    assert generate(llm).model == "g2"
    assert groq.models_called == ["g1", "g2"]


def test_no_gateway_key_at_all_is_a_configuration_error(clock):
    llm = LLMClient(two_gateway_registry(), {}, clock=clock, sleep=clock.sleep)
    with pytest.raises(LLMConfigurationError):
        generate(llm)


# --- Groq transport (httpx.MockTransport, no network) -------------------------

REQUEST = ChatRequest(
    model="llama-3.3-70b-versatile",
    messages=(ChatMessage("user", "Reply in JSON."),),
    max_output_tokens=50,
)


def complete(handler):
    async def run():
        transport = GroqTransport(
            SecretStr(KEY),
            http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        )
        try:
            return await transport.complete(REQUEST, timeout_s=20)
        finally:
            await transport.aclose()

    return asyncio.run(run())


def test_groq_request_shape():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"a": 1}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    result = complete(handler)
    assert result.content == '{"a": 1}'
    assert result.usage.prompt_tokens == 5
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    body = seen["body"]
    assert body["model"] == "llama-3.3-70b-versatile"
    assert body["max_completion_tokens"] == 50
    assert body["stream"] is False
    assert body["response_format"] == {"type": "json_object"}
    # OpenRouter-only fields are not sent to Groq.
    assert "provider" not in body and "max_tokens" not in body


def test_groq_invalid_json_is_treated_as_bad_output_not_bad_request():
    def handler(request):
        return httpx.Response(
            400,
            json={
                "error": {
                    "code": "json_validate_failed",
                    "message": "Failed to generate JSON",
                    "failed_generation": "Sure! lists are ordered",
                }
            },
        )

    # Returned as content so the client's validation and regeneration apply.
    assert complete(handler).content == "Sure! lists are ordered"


@pytest.mark.parametrize(
    "status,body,kind",
    [
        (429, {"error": {"code": "rate_limit_exceeded"}}, "rate_limited"),
        (498, {"error": {"message": "capacity exceeded"}}, "server_error"),
        (401, {"error": {"code": "invalid_api_key"}}, "authentication"),
        (404, {"error": {"code": "model_not_found"}}, "route_unavailable"),
        (400, {"error": {"code": "invalid_request_error"}}, "invalid_request"),
        (503, None, "server_error"),
    ],
)
def test_groq_failure_classification(status, body, kind):
    def handler(request):
        if body is None:
            return httpx.Response(status, text="unavailable")
        return httpx.Response(status, json=body, headers={"retry-after": "7"})

    with pytest.raises(ProviderError) as caught:
        complete(handler)
    assert caught.value.kind == kind
    assert KEY not in str(caught.value)
    if kind == "rate_limited":
        assert caught.value.retry_after_s == 7
