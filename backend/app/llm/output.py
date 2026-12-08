"""Strict parsing of model output into an operation's Pydantic schema.

Every route's output goes through the same checks (P1-08): JSON only, the
operation's schema, then the operation's own content validator (for example "no
quiz answer revealed"). Only a fully validated object leaves the client, so
unvalidated output can never reach state or the database.

Leniency is limited to wrappers models commonly add: surrounding whitespace, one
Markdown code fence, and a leading reasoning block (``<think>...</think>``).
Anything else, including a second JSON object after the first, is rejected.
"""

import re
from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from app.llm.errors import OutputRejected

_FENCE = re.compile(r"^```(?:json)?\s*\n(?P<body>.*)\n```$", re.DOTALL)
_THINK = re.compile(r"^<think>.*?</think>\s*", re.DOTALL)


def unwrap(text: str) -> str:
    text = _THINK.sub("", text.strip()).strip()
    match = _FENCE.match(text)
    return match.group("body").strip() if match else text


def parse_output[T: BaseModel](
    text: str,
    schema: type[T],
    validator: Callable[[T], None] | None = None,
) -> T:
    """Return the validated object or raise OutputRejected with a reason code."""
    body = unwrap(text)
    if not body.startswith("{"):
        raise OutputRejected("not_json_object")
    try:
        value = schema.model_validate_json(body, strict=False)
    except ValidationError as error:
        kinds = {item["type"] for item in error.errors(include_input=False)}
        reason = "not_json" if "json_invalid" in kinds else "schema_mismatch"
        raise OutputRejected(reason) from None
    if validator is not None:
        validator(value)
    return value
