# [P1-08] Model-provider wrappers and validated outputs (#18)

Refs #18. Do not close it yet. The issue's own acceptance needs a peer review, a
credentialed live check, and 10 verified models (see "Open" below).

## Sources

- Gateway: OpenRouter, approved 9 Oct 2026 (#18 provider decision). The adapter
  boundary stays provider-independent.
- Numbers come from P0-07 (#8):
  - S8: 20 s per attempt, 2 retries, max 3 models per operation.
  - S8a: 45 s interactive and 5 min background deadlines.
  - S9: 1 regeneration, inside the S8 cap.
  - S13: log tokens, not money.
  - S17: secret names.
  - S18: budget $0.
  - S22: failure messages.
  - S3: embeddings use `nvidia/nemotron-3-embed-1b:free` at 2048 dimensions.
  - Section 4: free model pool.
- Operations: P0-05 Decision A (A1). The LLM writes words only; every result
  carries `ai_generated`.

## Decisions taken before implementation (confirmed on 8 Dec 2026)

1. **Pool:** only the 9 verified models are configured. The 2 busy Gemma models
   are not. The 10-15 requirement stays open: startup logs
   `llm_pool_below_minimum`, and a test asserts the shortfall of 1.
2. **Per request:** at most 3 models (1 + 2 retries), as S8 says. The 9-route
   pool is used across requests: routes that are cooling or have an open breaker
   are skipped, so the next request reaches the next healthy ones.
3. **No streaming** in the pilot. Callers only receive complete, validated
   results, so a partial reply never has to be replaced by another model's.
4. **Provisional defaults**, kept in `backend/config/model_routes.toml` and
   listed for review:
   - 60 s cooldown when there is no `Retry-After`.
   - The breaker opens after 3 consecutive transient failures.
   - A 5-minute probe interval.
   - The global rank order.
   - `cohere/north-mini-code:free` first for `quiz_draft` and `discussion_hint`.
   - The env names `OPENROUTER_API_KEY` and `EMBEDDING_MODEL` (S17, no `INSYNC_`
     prefix).

## Changes

- `app/llm/` (new):
  - `policy.py`: validated registry with the operations enum, ranked routes,
    per-operation `prefer`/`exclude`, quota domains and policy numbers.
    It rejects duplicate models or ranks, unknown references, operations with
    no eligible route, and more than 15 models.
  - `transport.py`: the `ChatTransport` and `EmbeddingTransport` protocols and
    `OpenRouterTransport` (non-streaming, `provider.allow_fallbacks=false`, so
    one attempt is one upstream call). Failure classification:
    - 429 is per-route; `free-models-per-*` and 402 block the whole quota domain.
    - 401 is an authentication failure.
    - 403/404 mean the route is unavailable.
    - 400/413/other 4xx mean an invalid request.
    - 408, timeouts, connection failures, 5xx, empty replies and in-body
      errors are transient.
    - Retry-After is read as seconds or an HTTP date, and X-RateLimit-Reset is
      also read.
  - `health.py`: per-route cooldowns, circuit breaker with half-open recovery
    probes (one real request, so probes spend no quota on their own), and
    quota-domain blocks.
  - `client.py`: `LLMClient.generate()` runs the bounded failover loop:
    - per-attempt timeout and the mode's deadline (an attempt gets only the time
      left);
    - one regeneration on invalid output;
    - waits for a cooldown only if it ends inside the deadline;
    - distinct exceptions with S22 learner messages;
    - logical request identity: a repeated `request_id` returns the first result
      or joins the call in flight, reuse for a different request is rejected,
      and failures are not cached;
    - cancellation stops the provider call once every caller has gone.
  - `output.py`: strict JSON-object parsing into the operation's Pydantic schema,
    then the operation's validator. It strips only whitespace, one code fence and
    a leading `<think>` block.
  - `embeddings.py`: one approved embedding space. Another configured model,
    another reply model or another dimension is rejected. Retries stay on the
    same model, and there is no cross-model fallback.
  - `testing.py`: deterministic doubles (`FakeClock`, `ScriptedChatTransport`,
    `ScriptedEmbeddingTransport`) for this and later agent tests.
  - `smoke.py`: credentialed per-model check. It needs `--confirm` before it
    sends anything.
- `app/config.py`: `OPENROUTER_API_KEY` (secret, optional), `EMBEDDING_MODEL`
  and `INSYNC_LLM_ROUTES_FILE`. Configuration errors now name aliased settings
  correctly.
- `app/main.py`: `app.state.llm` (`LLMServices`). The route file is validated at
  startup, and a changed `EMBEDDING_MODEL` stops startup. The provider client is
  created on first use and closed on shutdown. Without a key the app still
  starts and LLM use raises `LLMConfigurationError`. `/ready` makes no LLM
  claim.
- `httpx==0.28.1` moved from dev to runtime dependencies (same pinned version;
  `uv.lock` adds no package).
- `npm run llm:smoke`, README "Model gateway" section, `.env.example` notes. No
  key is written anywhere.

## Not in this PR

- Operation prompt templates and content validators belong to the owning agent
  issues (Tutor #30 and others). #18 provides the schema/validator hooks they
  plug into.
- Route health is per process and in memory. Sharing it across several workers
  (for example through Redis) is not needed for the single-process pilot.

## Checks

Run on 8 Dec 2026 (Windows, local Supabase stack running):

- `npm run test:backend`: **340 passed**, including 101 new `tests/llm/` tests
  and the 42 `db` tests. These ran with `--basetemp` because this machine's
  default pytest temp folder is unreadable (the same issue as in #16).
- The `tests/llm/` tests use deterministic doubles and fault injection only.
  They cover:
  - primary success, and failure of the primary plus several successive
    candidates;
  - the 3-model cap, 20 s timeout, 45 s deadline, background wait for a
    cooldown, and deadline before the cap;
  - Retry-After and default cooldowns, and the recovered route;
  - shared quota-domain exhaustion and recovery;
  - distinct 401 and 400 outcomes, and withdrawn routes;
  - breaker open, probe success and probe failure;
  - malformed output, regeneration and the unverified outcome, plus validator
    rejection;
  - duplicate and concurrent request IDs, ID conflicts and uncached failures;
  - cancellation;
  - oversized prompts and unsafe IDs;
  - logs holding no prompt, output or learner text;
  - transport request shape and status classification, with the key absent from
    errors;
  - registry validation and the shipped file;
  - embedding model and dimension rejection, retries and bad input;
  - settings aliases and app wiring.
- `npm run lint:python`, `npm run format:python:check`, `npm run check:toolchain`:
  passed. Prettier passes on the changed files with `--end-of-line auto`. Without
  that flag it reports CRLF, from the clone's `core.autocrlf=true` (unrelated).

**Credentialed live check: NOT RUN.** `OPENROUTER_API_KEY` is not set on this
machine, and `npm run llm:smoke` reports "NOT RUN". Run
`npm run llm:smoke -- --confirm` where the key is set (about 10 of the 50 free
daily requests). Record each model's PASSED/FAILED result and the embedding
dimension in #18. Passing doubles do not show that hosted inference works.

## Open

- The pool has 9 verified models against the 10-15 requirement. This needs a
  re-test of the Gemma models or Anum's decision to change the requirement.
- The live check above has not been run.
- The provisional numbers in `model_routes.toml` need review.
- A peer review is needed.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
