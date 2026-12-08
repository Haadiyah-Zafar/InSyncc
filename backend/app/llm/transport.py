"""Provider-independent transport interface and the OpenRouter implementation.

``ChatTransport`` and ``EmbeddingTransport`` are the only provider-facing seams:
``LLMClient``/``EmbeddingClient`` never import a provider SDK, so another gateway
can be added by implementing these two protocols. One ``complete`` call is one
upstream attempt; OpenRouter's own provider fallbacks are switched off per
route (``allow_provider_fallbacks``) so the application's attempt count is real.

Nothing here logs. Exceptions carry a failure kind and status only, never the
request, the response body or the key.
"""

import email.utils
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

import httpx
from pydantic import SecretStr

from app.llm.errors import FailureKind, ProviderError

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
APP_TITLE = "InSync"


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: tuple[ChatMessage, ...]
    max_output_tokens: int
    allow_provider_fallbacks: bool = False
    json_output: bool = True
    temperature: float = 0.2


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
        )


@dataclass(frozen=True)
class ChatReply:
    content: str
    usage: Usage = field(default_factory=Usage)


@dataclass(frozen=True)
class EmbeddingReply:
    model: str
    vectors: tuple[tuple[float, ...], ...]
    usage: Usage = field(default_factory=Usage)


class ChatTransport(Protocol):
    async def complete(self, request: ChatRequest, *, timeout_s: float) -> ChatReply:
        """One upstream attempt. Raises ProviderError on any failure."""
        ...


class EmbeddingTransport(Protocol):
    async def embed(
        self, model: str, texts: Sequence[str], *, timeout_s: float
    ) -> EmbeddingReply:
        """One upstream attempt. Raises ProviderError on any failure."""
        ...


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    """Retry-After as seconds: delta-seconds or an HTTP date (RFC 9110)."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        moment = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    now = time.time() if now is None else now
    return max(0.0, moment.timestamp() - now)


def _reset_after(headers: Mapping[str, str], now: float) -> float | None:
    """OpenRouter's X-RateLimit-Reset is a Unix time in milliseconds."""
    raw = headers.get("x-ratelimit-reset")
    if not raw:
        return None
    try:
        return max(0.0, float(raw) / 1000.0 - now)
    except ValueError:
        return None


def _error_message(body: object) -> str:
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("message", ""))
    return ""


def classify_failure(
    status: int,
    headers: Mapping[str, str],
    body: object,
    now: float | None = None,
) -> ProviderError:
    """Map an OpenRouter error status (or in-body error code) to a failure kind."""
    now = time.time() if now is None else now
    headers = {key.lower(): value for key, value in headers.items()}
    retry_after = parse_retry_after(headers.get("retry-after"), now)
    message = _error_message(body).lower()
    if status == 429:
        # Account-wide free limits (per minute and per day) block every route on
        # the account; an upstream provider's 429 affects that model only.
        if "free-models-per" in message:
            wait = (
                retry_after if retry_after is not None else _reset_after(headers, now)
            )
            return ProviderError(FailureKind.QUOTA_EXHAUSTED, status, wait)
        return ProviderError(FailureKind.RATE_LIMITED, status, retry_after)
    if status == 402:
        return ProviderError(
            FailureKind.QUOTA_EXHAUSTED, status, _reset_after(headers, now)
        )
    if status == 401:
        return ProviderError(FailureKind.AUTHENTICATION, status)
    if status in (403, 404):
        return ProviderError(FailureKind.ROUTE_UNAVAILABLE, status)
    if status == 408:
        return ProviderError(FailureKind.TIMEOUT, status, retry_after)
    if status >= 500:
        return ProviderError(FailureKind.SERVER_ERROR, status, retry_after)
    return ProviderError(FailureKind.INVALID_REQUEST, status)


def _status_of(body: object) -> int | None:
    """OpenRouter may answer 200 with an error object instead of choices."""
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        code = body["error"].get("code")
        if isinstance(code, int):
            return code
        return 502
    return None


def _usage(body: dict) -> Usage:
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return Usage()
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    return Usage(
        prompt if isinstance(prompt, int) else 0,
        completion if isinstance(completion, int) else 0,
    )


class OpenRouterTransport:
    """OpenRouter chat completions and embeddings over HTTPS (no streaming)."""

    def __init__(
        self,
        api_key: SecretStr,
        *,
        base_url: str = OPENROUTER_BASE_URL,
        http: httpx.AsyncClient | None = None,
    ):
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._http = http or httpx.AsyncClient()

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "X-Title": APP_TITLE,
        }

    async def _post(self, path: str, payload: dict, timeout_s: float) -> dict:
        try:
            response = await self._http.post(
                self._base_url + path,
                json=payload,
                headers=self._headers(),
                timeout=httpx.Timeout(timeout_s),
            )
        except httpx.TimeoutException:
            raise ProviderError(FailureKind.TIMEOUT) from None
        except httpx.TransportError:
            raise ProviderError(FailureKind.CONNECTION) from None
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code != 200:
            raise classify_failure(response.status_code, response.headers, body)
        in_body = _status_of(body)
        if in_body is not None:
            raise classify_failure(in_body, response.headers, body)
        if not isinstance(body, dict):
            raise ProviderError(FailureKind.SERVER_ERROR, response.status_code)
        return body

    async def complete(self, request: ChatRequest, *, timeout_s: float) -> ChatReply:
        payload: dict = {
            "model": request.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
            "stream": False,
            "provider": {"allow_fallbacks": request.allow_provider_fallbacks},
        }
        if request.json_output:
            payload["response_format"] = {"type": "json_object"}
        body = await self._post("/chat/completions", payload, timeout_s)
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(FailureKind.SERVER_ERROR, 200) from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(FailureKind.EMPTY_REPLY, 200)
        return ChatReply(content=content, usage=_usage(body))

    async def embed(
        self, model: str, texts: Sequence[str], *, timeout_s: float
    ) -> EmbeddingReply:
        body = await self._post(
            "/embeddings", {"model": model, "input": list(texts)}, timeout_s
        )
        try:
            rows = sorted(body["data"], key=lambda row: row.get("index", 0))
            vectors = tuple(
                tuple(float(value) for value in row["embedding"]) for row in rows
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ProviderError(FailureKind.SERVER_ERROR, 200) from None
        returned_model = body.get("model")
        return EmbeddingReply(
            model=returned_model if isinstance(returned_model, str) else model,
            vectors=vectors,
            usage=_usage(body),
        )
