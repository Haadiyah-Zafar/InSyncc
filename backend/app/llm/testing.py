"""Deterministic provider doubles for tests and fault injection (issue #18).

Use these instead of real providers in routine tests: they never touch the
network or spend quota. A fake clock makes cooldowns, breakers and deadlines
testable without waiting. Results from these doubles are not evidence that a
hosted model works; that is what ``app.llm.smoke`` is for.
"""

from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.llm.errors import FailureKind, ProviderError
from app.llm.transport import ChatReply, ChatRequest, EmbeddingReply, Usage


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    async def sleep(self, seconds: float) -> None:
        self.advance(max(0.0, seconds))


@dataclass(frozen=True)
class Step:
    """One scripted upstream attempt: a reply or a failure after some latency."""

    reply: str | None = None
    error: ProviderError | None = None
    latency_s: float = 0.5
    usage: Usage = field(default_factory=lambda: Usage(100, 50))


def ok(content: str, latency_s: float = 0.5) -> Step:
    return Step(reply=content, latency_s=latency_s)


def fail(
    kind: FailureKind,
    status: int | None = None,
    retry_after_s: float | None = None,
    latency_s: float = 0.5,
) -> Step:
    return Step(error=ProviderError(kind, status, retry_after_s), latency_s=latency_s)


class ScriptedChatTransport:
    """Replies per model from a script; unscripted models raise SERVER_ERROR.

    Latency advances the fake clock. A step slower than the attempt's timeout
    becomes a TIMEOUT after exactly ``timeout_s``, as a real client would see.
    """

    def __init__(
        self, clock: FakeClock, script: dict[str, Sequence[Step]] | None = None
    ):
        self.clock = clock
        self.script: dict[str, deque[Step]] = defaultdict(deque)
        self.calls: list[ChatRequest] = []
        for model, steps in (script or {}).items():
            self.add(model, *steps)

    def add(self, model: str, *steps: Step) -> None:
        self.script[model].extend(steps)

    @property
    def models_called(self) -> list[str]:
        return [request.model for request in self.calls]

    async def complete(self, request: ChatRequest, *, timeout_s: float) -> ChatReply:
        self.calls.append(request)
        queue = self.script[request.model]
        step = queue.popleft() if queue else fail(FailureKind.SERVER_ERROR, 503)
        if step.latency_s > timeout_s:
            self.clock.advance(timeout_s)
            raise ProviderError(FailureKind.TIMEOUT)
        self.clock.advance(step.latency_s)
        if step.error is not None:
            raise step.error
        return ChatReply(content=step.reply or "", usage=step.usage)


class ScriptedEmbeddingTransport:
    def __init__(self, clock: FakeClock, steps: Sequence[object] = ()):
        """Steps are ProviderError instances or (model, dimension) tuples."""
        self.clock = clock
        self.steps = deque(steps)
        self.calls: list[tuple[str, int]] = []

    async def embed(
        self, model: str, texts: Sequence[str], *, timeout_s: float
    ) -> EmbeddingReply:
        self.calls.append((model, len(texts)))
        self.clock.advance(0.2)
        step = self.steps.popleft() if self.steps else (model, 2048)
        if isinstance(step, ProviderError):
            raise step
        reply_model, dimension = step
        vectors = tuple(
            tuple(0.001 * (index + 1) for _ in range(dimension))
            for index in range(len(texts))
        )
        return EmbeddingReply(reply_model, vectors, Usage(10 * len(texts), 0))
