"""Credentialed smoke check of every configured route (issue #18).

    npm run llm:smoke                 # shows the plan; sends nothing
    npm run llm:smoke -- --confirm    # one request per model plus one embedding

Each model is called on its own (no failover), with one small JSON request, so a
pass or failure belongs to that model. The embedding check confirms the approved
model and its 2048 dimensions. Routes of a gateway without a key are reported as
not run. This spends real free quota (about 7 of OpenRouter's 50 daily requests
and 5 Groq requests), so it never runs in the test suite, and its results are
reported separately from the deterministic tests. It prints model IDs, outcomes
and timings only: never the key or the model's text.
"""

import argparse
import asyncio
import sys
import time

from pydantic import BaseModel, ConfigDict

from app.config import ConfigurationError, load_settings
from app.llm import KEY_NAMES, TRANSPORTS
from app.llm.embeddings import APPROVED_EMBEDDING_SPACE, EmbeddingClient
from app.llm.errors import EmbeddingError, OutputRejected, ProviderError
from app.llm.output import parse_output
from app.llm.policy import DEFAULT_ROUTES_FILE, Gateway, Mode, load_registry
from app.llm.transport import ChatMessage, ChatRequest

PROMPT = (
    ChatMessage("system", "Reply with one JSON object and nothing else."),
    ChatMessage("user", 'What is 2 + 2? Reply exactly as {"ok": true, "answer": 4}.'),
)


# Reasoning models (gpt-oss, nemotron reasoning) spend tokens before answering.
SMOKE_TOKENS = 400


class SmokeReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    answer: int


def _check(reply: SmokeReply) -> None:
    if not reply.ok or reply.answer != 4:
        raise OutputRejected("wrong_answer")


async def run(confirm: bool, only: str | None, timeout_s: float) -> int:
    try:
        settings = load_settings()
    except ConfigurationError as error:
        print(f"NOT RUN: {error}")
        return 2
    registry = load_registry(settings.llm_routes_file or DEFAULT_ROUTES_FILE)
    routes = [route for route in registry.routes if only in (None, route.model)]
    if not routes:
        print(f"NOT RUN: {only} is not a configured route")
        return 2
    keys = {
        Gateway.OPENROUTER: settings.openrouter_api_key,
        Gateway.GROQ: settings.groq_api_key,
    }
    with_key = [route for route in routes if keys[route.gateway] is not None]
    embedding = keys[Gateway.OPENROUTER] is not None and only is None
    print(
        f"Routes: {len(registry.routes)} configured "
        f"(minimum {registry.policy.minimum_pool_size}); checking {len(with_key)}"
        f"{' plus 1 embedding request' if embedding else ''}."
    )
    for gateway, key in keys.items():
        if key is None:
            print(f"  {KEY_NAMES[gateway]} is not set: {gateway} routes not run.")
    if not with_key and not embedding:
        print("NOT RUN: no gateway key is set in this environment.")
        return 2
    if not confirm:
        for route in with_key:
            print(f"  would check [{route.gateway}] {route.model}")
        print("Nothing sent. Re-run with --confirm to spend this free quota.")
        return 0

    transports = {
        gateway: TRANSPORTS[gateway](key)
        for gateway, key in keys.items()
        if key is not None
    }
    failures = 0
    try:
        for route in sorted(routes, key=lambda route: route.rank):
            label = f"#{route.rank} [{route.gateway}] {route.model}"
            transport = transports.get(route.gateway)
            if transport is None:
                print(f"  {'NOT RUN (no key)':<34}        {label}")
                continue
            started = time.monotonic()
            try:
                reply = await transport.complete(
                    ChatRequest(route.model, PROMPT, max_output_tokens=SMOKE_TOKENS),
                    timeout_s=timeout_s,
                )
                parse_output(reply.content, SmokeReply, _check)
                result = "PASSED"
            except ProviderError as error:
                result = f"FAILED {error}"
            except OutputRejected as rejected:
                result = f"FAILED invalid_output:{rejected.reason}"
            failures += not result.startswith("PASSED")
            elapsed = time.monotonic() - started
            print(f"  {result:<34} {elapsed:5.1f} s  {label}")

        if embedding:
            embeddings = EmbeddingClient(
                transports[Gateway.OPENROUTER],
                registry.policy,
                configured_model=settings.embedding_model,
            )
            started = time.monotonic()
            try:
                result_set = await embeddings.embed(
                    ["A list stores items in order."],
                    request_id="smoke-embedding",
                    mode=Mode.INTERACTIVE,
                )
                result = f"PASSED dimension={len(result_set.vectors[0])}"
            except EmbeddingError as error:
                result = f"FAILED {error}"
            failures += not result.startswith("PASSED")
            elapsed = time.monotonic() - started
            print(
                f"  {result:<34} {elapsed:5.1f} s  embedding "
                f"{APPROVED_EMBEDDING_SPACE.model}"
            )
    finally:
        for transport in transports.values():
            await transport.aclose()
    unrun = len(registry.routes) - len(with_key)
    print(f"Done: {failures} failed, {unrun} not run.")
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--confirm", action="store_true", help="send the requests")
    parser.add_argument("--model", help="check one configured model only")
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    sys.exit(asyncio.run(run(args.confirm, args.model, args.timeout)))


if __name__ == "__main__":
    main()
