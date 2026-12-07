"""Credentialed smoke check of every configured route (issue #18).

    npm run llm:smoke                 # shows the plan; sends nothing
    npm run llm:smoke -- --confirm    # one request per model plus one embedding

Each model is called on its own (no failover), with one small JSON request, so a
pass or failure belongs to that model. The embedding check confirms the approved
model and its 2048 dimensions. This spends real free quota (about 10 of the 50
daily requests), so it never runs in the test suite, and its results are
reported separately from the deterministic tests. It prints model IDs, outcomes
and timings only: never the key or the model's text.
"""

import argparse
import asyncio
import sys
import time

from pydantic import BaseModel, ConfigDict

from app.config import ConfigurationError, load_settings
from app.llm.embeddings import APPROVED_EMBEDDING_SPACE, EmbeddingClient
from app.llm.errors import EmbeddingError, OutputRejected, ProviderError
from app.llm.output import parse_output
from app.llm.policy import DEFAULT_ROUTES_FILE, Mode, load_registry
from app.llm.transport import ChatMessage, ChatRequest, OpenRouterTransport

PROMPT = (
    ChatMessage("system", "Reply with one JSON object and nothing else."),
    ChatMessage("user", 'What is 2 + 2? Reply exactly as {"ok": true, "answer": 4}.'),
)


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
    print(
        f"Routes: {len(registry.routes)} configured "
        f"(minimum {registry.policy.minimum_pool_size}); checking {len(routes)} "
        "plus 1 embedding request."
    )
    if settings.openrouter_api_key is None:
        print("NOT RUN: OPENROUTER_API_KEY is not set in this environment.")
        return 2
    if not confirm:
        for route in routes:
            print(f"  would check {route.model}")
        print("Nothing sent. Re-run with --confirm to spend this free quota.")
        return 0

    transport = OpenRouterTransport(settings.openrouter_api_key)
    failures = 0
    try:
        for route in sorted(routes, key=lambda route: route.rank):
            started = time.monotonic()
            try:
                reply = await transport.complete(
                    ChatRequest(route.model, PROMPT, max_output_tokens=200),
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
            print(f"  {result:<34} {elapsed:5.1f} s  #{route.rank} {route.model}")

        embeddings = EmbeddingClient(
            transport, registry.policy, configured_model=settings.embedding_model
        )
        started = time.monotonic()
        try:
            result_set = await embeddings.embed(
                ["A list stores items in order."],
                request_id="smoke-embedding",
                mode=Mode.INTERACTIVE,
            )
            dimension = len(result_set.vectors[0])
            result = f"PASSED dimension={dimension}"
        except EmbeddingError as error:
            result = f"FAILED {error}"
        failures += not result.startswith("PASSED")
        elapsed = time.monotonic() - started
        print(
            f"  {result:<34} {elapsed:5.1f} s  embedding {APPROVED_EMBEDDING_SPACE.model}"
        )
    finally:
        await transport.aclose()
    unrun = len(registry.routes) - len(routes)
    print(f"Done: {failures} failed, {unrun} not run (use no --model to run all).")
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
