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

**Credentialed live check, 8 Dec 2026** (`npm run llm:smoke -- --confirm`, key
from the local gitignored `backend/.env`, 10 requests). This is separate from the
double-based tests above:

| #   | Model                                                | Result                                               |
| --- | ---------------------------------------------------- | ---------------------------------------------------- |
| 1   | `nvidia/nemotron-3.5-super-vl:free`                  | PASSED, 2.2 s                                        |
| 2   | `nvidia/nemotron-3-ultra-550b-a55b:free`             | PASSED, 1.7 s                                        |
| 3   | `cohere/north-mini-code:free`                        | FAILED, 404: no longer in the free catalogue         |
| 4   | `liquid/lfm-2.5-2.6b:free`                           | FAILED, 404: no longer in the free catalogue         |
| 5   | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` | PASSED, 0.8 s                                        |
| 6   | `dots-studio/dots-3-note-preview:free`               | FAILED, 404: no longer in the free catalogue         |
| 7   | `xingchen-agi/xing4.0-29b-a4b:free`                  | FAILED, 404: no longer in the free catalogue         |
| 8   | `recursive/flint-v1.0:free`                          | FAILED, 404: replaced by `recursive/flint-v1.1:free` |
| 9   | `nvidia/nemotron-3.5-lightning:free`                 | FAILED, reply was not JSON                           |
| —   | Embedding `nvidia/nemotron-3-embed-1b:free`          | FAILED: no longer listed                             |

The causes were confirmed against OpenRouter's public `/models` and
`/embeddings/models` lists the same day. Of the 9 configured routes, **3 work**.
The adapter classified each failure correctly: the 404s as `route_unavailable`
and the non-JSON reply as invalid output.

Models now listed as free that P0-07 never tested:

- `liquid/lfm-3-1.7b:free`
- `particle-ai/particle-1:free`
- `recursive/flint-v1.1:free`
- `scaledown/toolcall:free`

The two Gemma models are still listed. `~recursive/flint-latest:free` is an alias
and does not count as a separate model. The embedding catalogue now lists
`nvidia/nemotron-3.5-embed-1b:free` and `nvidia/nemotron-3.5-embed-8b:free`.

**Candidate re-test, 8 Dec 2026** (8 more requests; 18 of the 50 daily requests
used in total). Same JSON check as the smoke test:

| Model                                         | Result                                                  |
| --------------------------------------------- | ------------------------------------------------------- |
| `liquid/lfm-3-1.7b:free`                      | PASSED, 1.0 s                                           |
| `recursive/flint-v1.1:free`                   | PASSED, 3.0 s                                           |
| `google/gemma-4-31b-it:free`                  | FAILED, 429 upstream busy (as on 3 and 5 Nov)           |
| `google/gemma-4-26b-a4b-it:free`              | FAILED, 429 upstream busy (as on 3 and 5 Nov)           |
| `particle-ai/particle-1:free`                 | FAILED, 429 upstream busy                               |
| `scaledown/toolcall:free`                     | FAILED, 400: a tool-calling model, not a text generator |
| Embedding `nvidia/nemotron-3.5-embed-1b:free` | OK, **2048** dimensions                                 |
| Embedding `nvidia/nemotron-3.5-embed-8b:free` | OK, 4096 dimensions                                     |

**Working text models today: 5.** These are the 3 that still work from the
configured pool plus `liquid/lfm-3-1.7b` and `recursive/flint-v1.1`. If the 3 busy
models recover, the pool reaches 8. That is still below 10, and no other free text
model is listed.

## Amendment implemented (P0-07 section 10, approved by Anum on 8 Dec 2026)

Anum approved the proposal below, with option B. The approval was relayed in
this session on 8 Dec 2026 and is recorded in P0-07 section 10. `AGENTS.md`, the
context, review and schema documents now name the new embedding model and the
second gateway.

- **Groq gateway.**
  - `GroqTransport` (`https://api.groq.com/openai/v1`, `max_completion_tokens`,
    no OpenRouter-only fields) sits behind the existing `ChatTransport`.
  - Groq's `json_validate_failed` 400 counts as invalid output, so the S9
    regeneration applies.
  - Groq's 498 (capacity) is transient.
- **Routing by gateway.**
  - Each route now has a `gateway`, and a quota domain cannot span two gateways.
  - `LLMClient` takes one transport per gateway and skips routes of a gateway
    with no key.
  - A rejected key blocks only that gateway's account, and the request moves to
    the other gateway. It is a configuration error only when every attempt was
    rejected for credentials.
- **Pool (S2a).** 11 distinct models with alternating ranks, Groq first, so one
  request's 3 attempts normally reach both accounts:
  - 6 OpenRouter: `nemotron-3-ultra`, `nemotron-3.5-super-vl`,
    `nemotron-3-nano-omni`, `flint-v1.1`, `lfm-3-1.7b`, and
    `nemotron-3.5-lightning` last;
  - 5 Groq: `llama-3.3-70b-versatile`, `gpt-oss-120b`, `gpt-oss-20b`,
    `qwen3.8-27b` (preview), `llama-3.1-8b-instant`.

  The withdrawn models and the `cohere` preference are removed, and
  `pool_shortfall` is 0.

- **Embedding (S3a).** `nvidia/nemotron-3.5-embed-1b:free` (2048 dimensions) is
  now `APPROVED_EMBEDDING_SPACE` and the `EMBEDDING_MODEL` default. The withdrawn
  model and the 8b model are refused at startup.
- **Configuration.**
  - `GROQ_API_KEY` setting.
  - `LLMServices` builds one transport per configured gateway, and embeddings
    require OpenRouter.
  - The smoke check runs each route on its own gateway and reports the routes of
    a gateway with no key as not run.
- **Checks after the amendment (8 Dec 2026):**
  - `npm run test:backend`: **360 passed**, including 121 `tests/llm/` tests,
    among them the new `test_llm_gateways.py`.
  - lint and format: passed.
  - `npm run llm:smoke` dry run: 6 OpenRouter routes ready; 5 Groq routes not
    run (`GROQ_API_KEY` not set yet).
  - The Groq live check is still to run.

## Proposal for Anum (P0-07 S2, S3, and the 10-15 requirement), approved with option B

1. **Text pool.**
   - Remove the 5 withdrawn models.
   - Add `liquid/lfm-3-1.7b:free` and `recursive/flint-v1.1:free`, which pass
     today.
   - Keep `nemotron-3.5-lightning` last, because its reply was not JSON on
     8 Dec.
   - Add the 3 busy models (2 Gemma, `particle-1`) only after they pass a re-test.
2. **10-15 requirement.** OpenRouter's free catalogue cannot reach 10 working
   models: 5 work now and at most 8 could. With a $0 budget, choose one option:
   - **Option A: lower the minimum for the pilot.** For example, require 5
     working models, with failover still capped at 3 per request. No new
     provider, no code change beyond the route file. The risk stays: every route
     shares one OpenRouter account and its 50-requests/day cap, so when that cap
     runs out, all text generation stops.
   - **Option B (recommended): add Groq's free plan as a second text gateway.**
     It is a scope change to the 9 Oct gateway decision, which said a second
     gateway was "not required". Groq pages checked 8 Dec 2026:
     - **Models:** about 5 text models that are not in the OpenRouter pool.
       `llama-3.1-8b-instant`, `llama-3.3-70b-versatile`, `openai/gpt-oss-120b`
       and `openai/gpt-oss-20b` are production models; `qwen/qwen3.8-27b` is a
       preview. OpenRouter's 5 plus these 5 make **10 distinct models**, which
       meets the minimum. Each must still pass a live check before it is
       counted.
     - **Independent availability:** a separate account with its own limits, so
       the 50-requests/day OpenRouter cap no longer stops all text generation.
     - **Limits:** about 30 requests/min and 1,000/day per main text model.
       Groq's page may be showing Developer-plan figures here, so the free-plan
       numbers must be confirmed in the signed-in console before relying on
       them.
     - **Data:** Groq says it does not keep inference request data by default.
       It always keeps usage metadata, and may keep logs for up to 30 days for
       troubleshooting or abuse checks. The page does not say whether Groq
       trains on API data.
     - **Not covered:** Groq offers no embedding models, so embeddings stay on
       OpenRouter.
     - **Code impact (small, on this branch):**
       - a Groq transport behind the existing `ChatTransport` protocol;
       - a `gateway` field and a Groq quota domain per route;
       - a `GROQ_API_KEY` secret, set by its owner outside the project like
         `OPENROUTER_API_KEY`;
       - tests, and a smoke check per Groq model.

       Failover, the S8 caps, validation and request identity are unchanged.

     - **Prerequisites:** someone creates the Groq account and accepts Groq's
       terms (a human step), and the free-plan limits are confirmed.
   - Rejected: the Kimi (Moonshot) API is pay-as-you-go with no free tier, so the
     $0 budget rules it out. Its K2 models also close to new users after
     31 Oct 2026. No Kimi model is on Groq or in OpenRouter's free list.
3. **Embedding (S3).** `nvidia/nemotron-3-embed-1b:free` has been withdrawn.
   Replace it with `nvidia/nemotron-3.5-embed-1b:free`, which returns 2048
   dimensions, so `vector(2048)` without an index (option B) is unchanged. No
   vectors are stored yet, so nothing needs re-embedding. In code, only the
   `APPROVED_EMBEDDING_SPACE` model ID and the `EMBEDDING_MODEL` default change.
   The 8b model (4096 dimensions) would need a schema change and is not
   recommended.

## Open

- **Groq live check.** Set `GROQ_API_KEY` and run `npm run llm:smoke -- --confirm`.
  Record each Groq model's result here and in #18. A Groq model counts as verified
  only once it passes.
- **Groq free-plan limits.** Confirm them in the signed-in Groq console.
- The provisional numbers in `model_routes.toml` (cooldown, breaker, probe
  interval and rank order) need review.
- A peer review is needed.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
