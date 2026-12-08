# FastAPI backend

This is one FastAPI application. `app/api/` owns HTTP routing/validation,
`app/services/` owns application services, and `agents/` is reserved for the five
agents and LangGraph modules in the same backend process. Clients will use
application routes, not individual agent endpoints. Domain APIs, database/auth,
agent execution, and external dependency checks remain in their owning issues.

## Install, configure, and run

From the repository root with the pinned tools in [CONTRIBUTING.md](../CONTRIBUTING.md):

```bash
uv sync --project backend --locked
# First setup only; do not overwrite an existing .env:
cp -n backend/.env.example backend/.env
npm run dev:backend
```

The equivalent Python command from the repository root is:

```bash
uv run --project backend --locked uvicorn app.main:create_app --factory \
  --app-dir backend --host 127.0.0.1 --port 8000 --no-access-log
```

The server runs in the foreground. Stop it with Ctrl+C. No database, Redis, or AI
credentials are required by this application foundation. For restricted cloud
cache directories, use the environment variables documented in the root README.

Local Redis and Supabase services are started with `npm run services:up` (see the
[root README](../README.md#local-services)). The `INSYNC_REDIS_URL` and `INSYNC_SUPABASE_*`
entries in `.env.example` are documentation only: the application does not read them yet.
`INSYNC_DATABASE_URL` is read (see [Database and migrations](#database-and-migrations)).
Keep real keys in your own `backend/.env`, never in this file.

`backend/.env` is resolved relative to the source directory, independent of the
shell's current directory. Process environment variables take precedence.
`INSYNC_ENVIRONMENT` is required and accepts only `development`, `test`, or
`production`. Missing/invalid configuration aborts before serving requests with
`Missing or invalid configuration: INSYNC_ENVIRONMENT`; rejected values are omitted.
A shell-only alternative is `INSYNC_ENVIRONMENT=development npm run dev:backend`.
The example contains no secrets; `.env` is ignored by Git.

## Operational endpoints

| Endpoint                 | Meaning                                                                                                                     |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| `GET /health`            | 200 `{"status":"alive"}`: the HTTP application responds                                                                     |
| `GET /ready`             | 200 after lifespan startup; 503 before startup/after shutdown; includes `scope: "application"` and application check status |
| `/docs`, `/openapi.json` | Available only in development; disabled for test/production                                                                 |

From another terminal, run `curl -i http://127.0.0.1:8000/health` and
`curl -i http://127.0.0.1:8000/ready`. Ready means application initialization
completed. It does **not** assert Supabase, Redis, providers, workers, or the Python
runner are available. Add real checks during those integrations before claiming
readiness for them. Readiness is set false on lifespan shutdown. `/ready` responses
are not cacheable.

These operational paths and the internal error envelope are foundation conventions,
not approval of pending domain API contracts in #10. Services receive domain inputs;
HTTP transport concerns stay in routes. Agent/state contracts remain pending in #3/#6.

## Errors, correlation, and logging

Each HTTP response carries `X-Request-ID`. A single UUID-form request ID is
normalized and reused; absent, malformed, oversized, or duplicate values are replaced
with a generated UUID. IDs are correlation hints, not identity/authorization tokens.
Request state is local to each ASGI request, including concurrent requests.

HTTP errors and validation errors use:

```json
{
  "error": {
    "code": "http_error",
    "message": "Not Found",
    "request_id": "<same UUID as X-Request-ID>"
  }
}
```

Validation errors return 422 with `validation_error`; unexpected failures return
500 with `internal_error`. Public responses omit exception details and submitted
values. Server-provided protocol headers (such as `Allow`/`WWW-Authenticate`) are
preserved. Do not put credentials in response headers. No production test-only
failure route exists.

The `insync` logger emits lifecycle events and request ID/status/duration at INFO;
failures emit an ERROR event with the ID. It excludes URLs, query strings, headers,
bodies, settings dumps, exception text, and traceback contents. The documented
server command disables Uvicorn access logs because they can contain query strings.
Keep debug disabled. Future dependencies must apply the same policy to their own
logging and use secret-aware settings types for credentials; this foundation does
not implement those integrations or promise to sanitize arbitrary third-party logs.
A failure after streaming headers were sent aborts with a sanitized exception;
it cannot change an already-sent status into a JSON 500 response.

## Database and migrations

Issue #16 adds SQLAlchemy 2 models (`app/db/models.py`), Alembic revisions
(`migrations/versions/`) and row-level security for the core tables approved in #9:
`user`, `class`, `class_member`, `topic`, `concept` and `learning_session`.
`user` is a reserved word in PostgreSQL: always write `public."user"` in raw SQL.

With the local stack running (`npm run services:up`) and `INSYNC_DATABASE_URL` set,
apply all revisions from the repository root:

```bash
npm run db:migrate
# Review the SQL without a database:
uv run --project backend --locked alembic -c backend/alembic.ini upgrade head --sql
```

`INSYNC_DATABASE_URL` accepts Supabase `postgres://`/`postgresql://` URIs; psycopg 3
is selected automatically. Without it the HTTP foundation still starts, and the
`get_db_session` dependency answers 503. The engine connects lazily, so `/ready`
makes no database claim. Errors name the setting, never its value.

**Access model (P0-03 D2).** The backend connects with owner/service rights, which
bypass RLS on purpose: route and service code must enforce the P0-03 matrix itself.
RLS is the second layer for client-reachable queries. `anon` has no access;
`authenticated` may only read, as follows. Users read their own profile; teachers
also read profiles of students they invited. Teachers read their own classes and
those classes' memberships, topics, concepts and sessions. Students read their own
membership rows, the class while pending or enrolled, and topics, concepts and
sessions only while enrolled. All writes go through the backend.
`app.db.access.act_as_user` runs statements under a user's database rights
inside the current transaction, for defence in depth. Pass only an ID from a
verified token (#21), never a client-supplied field.

**Integrity rules.** Class owners must be teachers and class members students; a
role cannot change while it would break that. `joined_at` is set exactly when a
membership is enrolled; `ended_at` exactly when a session has ended, never before
its start. Dissolving a class deletes its memberships, topics, concepts and
sessions and keeps the teacher (P0-07 S15). Deleting a user who still owns a class
or has a membership is refused until user deletion is specified.

**Conventions for feature migrations.**

- One linear history. Revision IDs are `NNNN_short_name` (next number, snake case),
  and the file name equals the ID. Create one with
  `npm run db:revision -- --rev-id 0003_short_name -m "..."` and write the
  operations by hand; autogenerate output must be reviewed, never committed as is.
- A revision belongs to the issue that owns its tables, named in the docstring.
  Never edit a revision that has been merged; add a new one. If two branches add
  the same number, the later one renumbers before merge. The test suite rejects
  parallel heads.
- Every new table starts deny-by-default in the revision that creates it: revoke
  client grants, `GRANT ALL ... TO service_role` and enable RLS. Add only the
  policies its approved access rule allows.
- Run SQL scripts with `app.db.sql_script.execute_script`: psycopg 3 accepts one
  statement per call. Use `CAST(x AS type)` or `::type`, never `:name` text.
- Keep models and revisions in step; `test_models_match_migrated_schema` compares
  them. Provide a working `downgrade()`.
- Database helpers that bypass RLS go in the unexposed `insync_private` schema
  with `SECURITY DEFINER` and `SET search_path = ''`.

User profiles are not yet linked to `auth.users` by a foreign key or a sign-up
trigger: that synchronization belongs to #21.

## Model gateway (issue #18)

Agents get text and embeddings from `app.state.llm` (`app/llm/`). They never call a
provider directly. There are two text gateways, OpenRouter and Groq (Groq added by
P0-07 section 10, approved 8 Dec 2026). Each is a separate account with its own
limits. Both sit behind the `ChatTransport` protocol in `app/llm/transport.py`.
Embeddings use OpenRouter only, because Groq has no embedding models.

**Configuration.** Routes and failover numbers are non-secret and live in
[`config/model_routes.toml`](config/model_routes.toml). They are validated at startup:
a broken file stops the app. Keys are read from `OPENROUTER_API_KEY` and
`GROQ_API_KEY` (P0-07 S17: no `INSYNC_` prefix). Set them in your Windows User
environment (preferred, P0-07 section 3) or in your own gitignored `backend/.env`.
Never put them in `.env.example` or any committed file.

- Each gateway is used only when its key is set. Routes of a gateway without a
  key are skipped.
- Embeddings need `OPENROUTER_API_KEY`.
- With no key at all the app still starts: `app.state.llm.configured` is false,
  and using `.text` or `.embeddings` raises `LLMConfigurationError`.

`EMBEDDING_MODEL` must stay `nvidia/nemotron-3.5-embed-1b:free` (P0-07 section
10; it replaced the withdrawn `nemotron-3-embed-1b`). Any other value stops
startup, because stored `vector(2048)` rows would no longer match.

**Calling it.**

```python
result = await request.app.state.llm.text.generate(
    operation=Operation.TUTOR_REPLY,
    request_id=idempotency_key,  # same key -> same result, no second call
    messages=[ChatMessage("system", ...), ChatMessage("user", ...)],
    schema=TutorReply,  # Pydantic model; extra fields rejected
    validator=no_quiz_answer_revealed,  # raises OutputRejected("reason")
    mode=Mode.INTERACTIVE,  # 45 s deadline; BACKGROUND is 5 min
)
result.value  # validated TutorReply; result.model, result.attempts, result.usage
```

Failures raise an `LLMError` subclass whose `learner_message` is the approved
S22 wording: `LLMUnavailable` (no healthy route, chain or deadline used up),
`LLMUnverified` (output failed validation after the one regeneration),
`LLMConfigurationError` (missing or rejected key) and `LLMRequestError` (the
request itself was rejected). Nothing is returned on failure, so unvalidated
output can never reach state or the database. Operation prompt templates and
validators belong to the owning agent's issue (for example #30 for the Tutor
Agent).

**Policy.** These numbers are approved in P0-07:

- Each attempt has a 20 s timeout (S8).
- A request tries at most 3 different models: the first try plus 2 retries.
- One regeneration after invalid output, counted inside those 3 attempts (S9).
- Deadlines are 45 s interactive and 5 min background (S8a).
- Streaming is off. Callers get only complete, validated results.

Retries go to the next eligible route on 429, timeout, connection failure, 5xx
(and Groq's 498 capacity error) or an empty reply. When Groq's JSON mode rejects a
model's invalid JSON, that counts as invalid output, so the one regeneration
applies. Other failures are handled separately:

- 401 blocks every route of that gateway's account, and the request moves to the
  other gateway. If every attempt was rejected for credentials, it fails as a
  configuration error.
- 400 stops it as a request error.
- 403/404 take that one route out until a recovery probe.
- The account-wide free limits (`free-models-per-day`/`-per-min`, 402) block
  every route on the shared OpenRouter account until reset.

Some numbers are provisional (#18 choice) and can be changed in the TOML file:

- 60 s cooldown when there is no `Retry-After`.
- A route's breaker opens after 3 consecutive failures.
- A 5-minute probe interval, after which one real request may test the route.
- The rank order. The gateways alternate, Groq first, so one request's 3 attempts
  normally reach both accounts.

Route health is per process and resets on restart.

**Pool** (P0-07 section 10). Eleven distinct free models are configured, which
meets the 10-15 requirement:

- **OpenRouter (6):** `nemotron-3-ultra-550b-a55b`, `nemotron-3.5-super-vl`,
  `nemotron-3-nano-omni-30b-a3b-reasoning`, `flint-v1.1`, `lfm-3-1.7b` and
  `nemotron-3.5-lightning` (last).
- **Groq (5):** `llama-3.3-70b-versatile`, `openai/gpt-oss-120b`,
  `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` (preview) and `llama-3.1-8b-instant`.

A model counts as verified only after it passes `npm run llm:smoke`. The two
Gemma models and `particle-1` join only after a re-test passes. Startup logs
`llm_pool_below_minimum` if the file ever drops below 10 routes.

**Logs** (`insync.llm`): one `llm_attempt` line per attempt and one
`llm_request` line per request. Each has the request ID, operation, model,
outcome, timing and token counts (S13: tokens, not money). They never contain
prompts, outputs, learner data or the key.

**Live check.** Deterministic doubles in `app/llm/testing.py` back every test. They
prove the logic only, not that a hosted model works. To check real routes:

```bash
npm run llm:smoke               # prints the plan; sends nothing
npm run llm:smoke -- --confirm  # 1 request per model + 1 embedding
npm run llm:smoke -- --confirm --model llama-3.3-70b-versatile
```

The check reports each model as PASSED or FAILED (with the failure kind), or as
not run (no key for its gateway). A full run uses about 7 of OpenRouter's 50 daily
requests and 5 Groq requests. Its exit code is 0 when everything passed, 1 on any
failure, and 2 when nothing was run (no key). Report its results separately from test results.

## Tests

From the repository root:

```bash
npm run test:backend
npm run check
```

Or from `backend/`: `uv run --locked pytest`.

Database tests in `tests/db/` (marker `db`) run only when
`INSYNC_TEST_DATABASE_URL` is set, and are otherwise reported as skipped. The URL's
database must be named `insync_test*`: it and `<name>_migrations` are dropped and
recreated on each run, then receive `tests/db/supabase_compat.sql` (test-only
Supabase roles and `auth.uid()`) and the real revisions. They cover integrity
rules, own versus foreign class/student reads, client write denial, `anon` and
`service_role`, model/migration agreement, step-wise upgrade/downgrade and
upgrading a database that already holds data. Run only them with
`npm run test:backend -- -m db`.

Model-gateway tests in `tests/llm/` use scripted transports and a fake clock (no
network, no quota). They cover failover, cooldowns, breakers, quota domains,
validation and regeneration, deadlines, cancellation, request identity, log
content, transport classification (OpenRouter and Groq), failover across the two
gateways and embedding compatibility.
Tests use an explicit test configuration and in-process HTTP fixtures with lifespan
startup/shutdown. They cover readiness, config validation, error redaction, protocol
headers, docs exposure, malformed input, request-ID validation/concurrency, and
streaming failures. They do not contact external services. Test-only routes are
registered only on fixture applications. Keep dependency changes and `uv.lock`
together; frozen installs use `uv sync --project backend --locked`.
