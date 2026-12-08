"""OpenRouter transport: request shape and failure classification (issue #18).

Uses httpx.MockTransport; no request leaves the machine.
"""

import asyncio
import json

import httpx
import pytest
from app.llm.errors import FailureKind, ProviderError
from app.llm.transport import (
    ChatMessage,
    ChatRequest,
    OpenRouterTransport,
    classify_failure,
    parse_retry_after,
)
from pydantic import SecretStr

KEY = "sk-or-test-not-a-real-key"
REQUEST = ChatRequest(
    model="vendor/model:free",
    messages=(ChatMessage("user", "hi"),),
    max_output_tokens=50,
)


def transport_for(handler) -> OpenRouterTransport:
    return OpenRouterTransport(
        SecretStr(KEY), http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


def complete(handler):
    async def run():
        transport = transport_for(handler)
        try:
            return await transport.complete(REQUEST, timeout_s=20)
        finally:
            await transport.aclose()

    return asyncio.run(run())


def reply(content, usage=None):
    body = {"choices": [{"message": {"role": "assistant", "content": content}}]}
    if usage is not None:
        body["usage"] = usage
    return body


def test_request_shape_is_non_streaming_single_route_json():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json=reply('{"a": 1}', {"prompt_tokens": 7, "completion_tokens": 3})
        )

    result = complete(handler)
    assert result.content == '{"a": 1}'
    assert (result.usage.prompt_tokens, result.usage.completion_tokens) == (7, 3)
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    body = seen["body"]
    assert body["model"] == "vendor/model:free"
    assert body["stream"] is False
    assert body["max_tokens"] == 50
    assert body["provider"] == {"allow_fallbacks": False}
    assert body["response_format"] == {"type": "json_object"}
    assert "models" not in body  # no hidden OpenRouter model fallback


@pytest.mark.parametrize(
    "status,body,headers,kind",
    [
        (429, {"error": {"message": "upstream rate-limited"}}, {}, "rate_limited"),
        (
            429,
            {"error": {"message": "Rate limit exceeded: free-models-per-day"}},
            {},
            "quota_exhausted",
        ),
        (
            429,
            {"error": {"message": "Rate limit exceeded: free-models-per-min"}},
            {},
            "quota_exhausted",
        ),
        (402, {"error": {"message": "Insufficient credits"}}, {}, "quota_exhausted"),
        (
            401,
            {"error": {"message": "No auth credentials found"}},
            {},
            "authentication",
        ),
        (
            403,
            {"error": {"message": "only on agentic harnesses"}},
            {},
            "route_unavailable",
        ),
        (404, {"error": {"message": "No endpoints found"}}, {}, "route_unavailable"),
        (400, {"error": {"message": "bad"}}, {}, "invalid_request"),
        (413, None, {}, "invalid_request"),
        (408, None, {}, "timeout"),
        (500, None, {}, "server_error"),
        (502, None, {}, "server_error"),
        (503, {"error": {"message": "no upstreams available"}}, {}, "server_error"),
    ],
)
def test_status_classification(status, body, headers, kind):
    def handler(request):
        if body is None:
            return httpx.Response(status, text="<html>oops</html>")
        return httpx.Response(status, json=body, headers=headers)

    with pytest.raises(ProviderError) as caught:
        complete(handler)
    assert caught.value.kind == kind
    assert caught.value.status == status


def test_error_object_inside_a_200_reply():
    def handler(request):
        return httpx.Response(200, json={"error": {"code": 429, "message": "busy"}})

    with pytest.raises(ProviderError) as caught:
        complete(handler)
    assert caught.value.kind is FailureKind.RATE_LIMITED


@pytest.mark.parametrize(
    "body",
    [reply(""), reply("   "), reply(None), {"choices": []}, {"unexpected": 1}],
)
def test_empty_or_malformed_reply(body):
    with pytest.raises(ProviderError) as caught:
        complete(lambda request: httpx.Response(200, json=body))
    assert caught.value.kind in (FailureKind.EMPTY_REPLY, FailureKind.SERVER_ERROR)


def test_network_failures():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def refused(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError) as caught:
        complete(timeout)
    assert caught.value.kind is FailureKind.TIMEOUT
    with pytest.raises(ProviderError) as caught:
        complete(refused)
    assert caught.value.kind is FailureKind.CONNECTION


def test_retry_after_and_reset_headers():
    now = 1_700_000_000.0
    assert parse_retry_after("30") == 30
    assert parse_retry_after("Tue, 14 Nov 2023 22:13:40 GMT", now) == pytest.approx(
        20, abs=1
    )
    assert parse_retry_after("soon") is None
    assert parse_retry_after(None) is None
    error = classify_failure(429, {"Retry-After": "12"}, {}, now)
    assert (error.kind, error.retry_after_s) == (FailureKind.RATE_LIMITED, 12)
    daily = classify_failure(
        429,
        {"X-RateLimit-Reset": str(int((now + 3600) * 1000))},
        {"error": {"message": "free-models-per-day"}},
        now,
    )
    assert daily.kind is FailureKind.QUOTA_EXHAUSTED
    assert daily.retry_after_s == pytest.approx(3600)


def test_errors_never_carry_the_key_or_body():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}})

    with pytest.raises(ProviderError) as caught:
        complete(handler)
    assert KEY not in str(caught.value)
    assert KEY not in repr(caught.value)
    assert caught.value.__cause__ is None
