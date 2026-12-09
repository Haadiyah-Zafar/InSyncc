"""Test doubles for the Tutor Agent (issue #30).

``ScriptedText`` stands in for the #18 ``LLMClient``: replies are scripted per
operation, parsed into the requested schema and checked with the caller's
validator. Like the real client (S9), a rejected output is regenerated once,
then ``LLMUnverified`` is raised. ``FixedEmbedder`` returns one question vector,
so retrieval scores are exact (see ``test_retrieval``).
"""

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from app.llm.errors import LLMError, LLMUnverified, OutputRejected

DIM = 2048


def at(similarity: float) -> list[float]:
    vector = [0.0] * DIM
    vector[0] = similarity
    vector[1] = math.sqrt(max(0.0, 1 - similarity**2))
    return vector


def vector_literal(similarity: float) -> str:
    return "[" + ",".join(map(str, at(similarity))) + "]"


@dataclass
class _Reply:
    vectors: tuple


class FixedEmbedder:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls = 0

    async def embed(self, texts, *, request_id, mode=None):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return _Reply((tuple(at(1.0)),))


@dataclass
class _Generation:
    value: Any


@dataclass
class ScriptedText:
    """``script[operation]`` is a queue of dicts (replies) or exceptions."""

    script: dict[str, deque] = field(default_factory=lambda: defaultdict(deque))
    calls: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)

    def add(self, operation: str, *replies: Any) -> "ScriptedText":
        self.script[operation].extend(replies)
        return self

    async def generate(
        self, *, operation, request_id, messages, schema, validator=None, mode=None
    ):
        for attempt in (1, 2):
            self.calls.append(operation.value)
            self.prompts.append(" ".join(m.content for m in messages))
            queue = self.script[operation.value]
            if not queue:
                raise AssertionError(f"no scripted reply for {operation.value}")
            reply = queue.popleft()
            if isinstance(reply, LLMError):
                raise reply
            value = schema.model_validate(reply)
            try:
                if validator is not None:
                    validator(value)
            except OutputRejected:
                if attempt == 2:
                    raise LLMUnverified("output rejected twice") from None
                continue
            return _Generation(value)
        raise AssertionError("unreachable")


def draft(
    sources=("S1",),
    answer=1,
    explanation=None,
    example=None,
    question=None,
    options=None,
) -> dict:
    return {
        "explanation": explanation
        or "range(a, b) counts from a up to, but not including, b.",
        "worked_example": example or "for i in range(1, 4): print(i)  # 1 2 3",
        "check_question": {
            "question": question or "What does range(1, 4) produce?",
            "options": options or ["1, 2, 3, 4", "1, 2, 3", "0, 1, 2, 3"],
            "correct_option": answer,
        },
        "sources": list(sources),
    }


ON_TOPIC = {"verdict": "on_topic"}
SUPPORTED = {"supported": True}
UNSUPPORTED = {"supported": False}


def answering(text: ScriptedText, *drafts: dict) -> ScriptedText:
    """Script one successful answer: topic check, draft(s), relevance check."""
    text.add("tutor_topic_check", ON_TOPIC)
    text.add("tutor_reply", *(drafts or (draft(),)))
    text.add("tutor_relevance_check", SUPPORTED)
    return text
