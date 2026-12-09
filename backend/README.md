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

Every error uses the P0-09 C1 envelope (approved 9 Nov 2026, applied in #21):
a stable `code` and a fixed, non-sensitive `message`, nothing else. The request ID
travels only in the `X-Request-ID` header.

```json
{ "error": { "code": "not_found", "message": "Not Found" } }
```

Plain HTTP errors map to `not_authenticated` (401), `forbidden` (403), `not_found`
(404), `method_not_allowed` (405) and `service_unavailable` (503), otherwise
`http_error`. Domain errors raise `app.errors.AppError` with their own code (for
example `teacher_only`, `class_not_found`). Validation errors return 422 with
`validation_error`; unexpected failures return 500 with `internal_error`. Error
responses are `Cache-Control: no-store`. Public responses omit exception details and submitted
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

## Authentication and access (issue #21)

The browser signs in with Supabase Auth and sends `Authorization: Bearer <access
token>`. The backend verifies the token **locally** (decision 8 Dec 2026): it
fetches the project's signing keys from `<INSYNC_SUPABASE_URL>/auth/v1/.well-known/jwks.json`
on first use, caches them for 10 minutes, and refetches early (at most every 30 s)
when a new key ID appears after a rotation. If Supabase is unreachable, cached keys
keep working. Projects still on the legacy shared secret also set
`INSYNC_SUPABASE_JWT_SECRET` (HS256); without it, HS256 tokens are refused.

A token is accepted only with a valid signature from a published key, an allowed
algorithm for that key (never `none`), `exp` not passed (10 s leeway),
`aud = authenticated`, `iss = <url>/auth/v1`, `role = authenticated` (the anon and
service-role keys are refused) and a UUID `sub`. Any failure gives the same 401
`not_authenticated` with `WWW-Authenticate: Bearer`; only a short reason code is
logged with the request ID, never the token or its claims. Unreachable keys with
no cache, or no `INSYNC_SUPABASE_URL`, give 503 `auth_unavailable`.

**Roles come from the database.** `public."user".role` is the only role the API
trusts; token claims (`app_metadata`, `user_metadata`) never grant one. A valid
user without a profile row gets 403 `profile_missing`.

| Endpoint  | Meaning                                                                    |
| --------- | -------------------------------------------------------------------------- |
| `GET /me` | The caller's profile: `user_id`, `role`, `full_name`, `email` (`no-store`) |

Reusable dependencies, for routes added by later issues:

- `app.auth.dependencies`: `CurrentUser` (any signed-in user with a profile) and
  `TeacherUser` (403 `teacher_only` otherwise).
- `app.auth.access`, for a `class_id` path parameter, matching the #16 RLS
  helpers: `ClassReader` (owning teacher, enrolled or invited student),
  `ClassContentReader` (owning teacher or enrolled student; an invitee gets 403
  `not_enrolled`) and `ClassTeacher` (owning teacher; 403 `teacher_only`). A class
  the caller has no relation to (including after declining, or another teacher's
  class) is 404 `class_not_found`, so its existence is not revealed. Membership is
  read on every request, so removal takes effect on the next one (P0-03 E). Group
  checks arrive with the group tables.

**Sign-up creates a student profile.** Migration `0003_profile_from_signup` adds a
trigger on `auth.users`: each new account gets a `public."user"` row with role
`student`, the name from the sign-up form (`display_name`; the email's local part
if blank) and the email. A confirmed email change is copied. A sign-up without an
email, or with an email another profile already uses, gets no row (403
`profile_missing`) rather than failing.

**Teachers are seeded** (P0-03 A1) with the service-role key, which stays on the
server:

```bash
npm run auth:seed-teacher -- --email teacher@example.test --name "Ms Example"
npm run auth:seed-teacher -- --email teacher@example.test --name "Ms Example" --password-prompt
```

It creates the user with a confirmed email (or finds the existing one), sets
`app_metadata.role = teacher` (which the frontend reads to choose screens) and sets
the database role to `teacher`. Without `--password-prompt` (hidden input), the
teacher chooses a password with "Forgot password". An account with a class
membership as a student cannot be promoted. It needs `INSYNC_SUPABASE_URL`,
`INSYNC_SUPABASE_SERVICE_ROLE_KEY` and `INSYNC_DATABASE_URL` in `backend/.env`; for
the local stack, copy `SERVICE_ROLE_KEY` from `npx --no-install supabase status -o env`.

## Classes, invitations, topics and concepts (issue #23)

All endpoints need a signed-in user. Every change needs an `Idempotency-Key`
header (P0-09 C2); a create with a key already used returns the record it made
(200) instead of a second one.

| Method and path                             | Who                                         | What                                                             |
| ------------------------------------------- | ------------------------------------------- | ---------------------------------------------------------------- |
| `POST /classes`                             | Teacher                                     | Create a class `{name}`                                          |
| `GET /classes`                              | Anyone                                      | Own classes (teacher), or enrolled and invited classes (student) |
| `GET /classes/{id}`                         | Class teacher, enrolled student, invitee    | The class and the caller's relation                              |
| `PATCH /classes/{id}`                       | Class teacher                               | Rename                                                           |
| `POST /classes/{id}/archive`                | Class teacher                               | Archive; `{confirm_name}` must repeat the class name             |
| `GET /classes/{id}/members`                 | Class teacher                               | Invited, enrolled and declined students                          |
| `POST /classes/{id}/invitations`            | Class teacher                               | Invite an existing student account `{email}`                     |
| `DELETE /classes/{id}/members/{student_id}` | Class teacher                               | Withdraw an invitation or remove a student                       |
| `GET /invitations`                          | Student                                     | Own open invitations                                             |
| `POST /classes/{id}/invitation/accept`      | Invited student                             | Join the class                                                   |
| `POST /classes/{id}/invitation/decline`     | Invited student                             | Decline; the record is kept as `declined`                        |
| `GET`, `POST /classes/{id}/topics`          | Read: teacher and enrolled; create: teacher | Topics `{name, description?}`                                    |
| `GET`, `PATCH /topics/{id}`                 | Read: teacher and enrolled; change: teacher | One topic                                                        |
| `GET`, `POST /topics/{id}/concepts`         | Read: teacher and enrolled; create: teacher | Concepts `{name}`                                                |
| `PATCH /concepts/{id}`                      | Class teacher                               | Rename a concept                                                 |

- **Enrollment** is P0-03 B3: the teacher invites by email, the student accepts
  or declines. Only existing student accounts can be invited (404
  `student_not_found`); a declined student can be invited again (user decisions,
  9 Dec 2026). Removing a student ends their access at once.
- **Archiving** keeps every record. The class is then read-only: changes get 409
  `class_archived`.
- **Access** matches #21: a class with no relation is 404, a class you can see but
  not act on is 403 (`teacher_only`, `not_enrolled`).
- Topic and concept names are unique within their parent, ignoring case (409
  `topic_exists`, `concept_exists`). Lists are sorted by name; empty lists are
  `[]`. There is no delete for topics or concepts.

## Learning materials (issue #27)

Teachers upload PDF, DOCX, Markdown or TXT files up to 10 MB (P0-07 S5) to a
topic. Files go to the private `materials` bucket in Supabase Storage (S4),
which the backend creates on first use. Only the backend reaches Storage, with
`INSYNC_SUPABASE_SERVICE_ROLE_KEY`; without it, material endpoints answer 503
`storage_unavailable`.

| Method and path                | Who                              | What                                                            |
| ------------------------------ | -------------------------------- | --------------------------------------------------------------- |
| `POST /topics/{id}/materials`  | Class teacher                    | Multipart `file` and optional `title`; `Idempotency-Key`        |
| `GET /topics/{id}/materials`   | Class teacher, enrolled students | The topic's materials, newest first                             |
| `GET /materials/{id}`          | Class teacher, enrolled students | One material; the teacher also sees `job_id` and the error code |
| `GET /materials/{id}/download` | Class teacher, enrolled students | A private link to the original, valid for 5 minutes             |
| `DELETE /materials/{id}`       | Class teacher                    | Removes the material and its file                               |
| `POST /materials/{id}/retry`   | Class teacher                    | Processes a failed material again                               |

- **Checks.** The extension must be approved and the content must match it
  (`%PDF-`, a DOCX package, or UTF-8 text). Refusals are 422
  (`unsupported_file_type`, `file_content_mismatch`, `empty_file`) or 413
  (`file_too_large`), and nothing is stored.
- **Same file, same material.** The file is stored at
  `<class>/<topic>/<sha256>/<file name>`. Uploading identical content to the same
  topic again returns the existing material (200). To change a material, delete
  it and upload the new file (user decisions, 9 Dec 2026).
- **Processing (issue #28).** A new material is `processing` and a
  `material.uploaded` job is queued for the background worker, which:
  1. checks the stored file is intact (its hash matches its path);
  2. extracts the text: pypdf for PDF, python-docx for DOCX (paragraphs and
     tables), UTF-8 for Markdown and TXT. There is no OCR, so a scanned PDF
     fails with `no_text`;
  3. splits it into chunks of about 500 tokens with 50 overlap (P0-07 S6),
     estimated from words at 1.65 tokens per word (303-word chunks, 30-word
     overlap), a ratio measured with the approved model on the pilot materials;
  4. embeds the chunks with `nvidia/nemotron-3.5-embed-1b:free` (2048
     dimensions, `OPENROUTER_API_KEY`), refusing any other model or dimension;
  5. replaces the material's `material_chunk` rows and marks it `ready` in one
     transaction. A failed or partial run stores nothing.

  A job that finally fails marks the material `failed`, and the teacher sees the
  reason in `processing_error`: `storage_unavailable` and
  `embedding_unavailable` are retried automatically first; `file_missing`,
  `file_changed`, `unreadable_file`, `encrypted_file`, `no_text`,
  `embedding_mismatch`, `embedding_failed` and `embeddings_not_configured` are
  not. If the queue itself is unavailable, the material is `failed` with
  `not_queued`. Chunks are stored in `extensions.vector(2048)` with no vector
  index (S3) and are deleted with their material.

- **Access** follows topics: enrolled students read and download, an invitee
  gets 403 `not_enrolled`, anyone else 404. Row-level security on
  `learning_material` gives clients the same read rights. An archived class
  takes no uploads or deletes.

**Retrieval (issue #29).** `app.services.retrieval.Retriever` finds the top 3
chunks (P0-07 S6) for a question, for the Tutor Agent (#30). It has no API
endpoint of its own (user decision, 9 Dec 2026).

- It checks access on every call: the class teacher or an enrolled student
  _now_. Others get `RetrievalDenied` (`not_found`, or `not_enrolled` for
  invitees), so a removed student loses retrieval at once.
- The SQL limits candidates to the current topic's `ready` materials **before**
  ranking by cosine similarity, so a closer chunk from another topic or class is
  never compared.
- Chunks must score at least **0.15** (user decision, 9 Dec 2026, measured with
  the approved model: on-topic questions scored 0.19–0.53, off-topic ones at
  most 0.10). Fewer than three is normal.
- Results are `found`, `no_match` (ready material, nothing relevant),
  `no_material` or `not_ready` (materials still processing or failed). A failed
  embedding call raises `RetrievalUnavailable` (`embedding_unavailable`,
  `embedding_mismatch`, `embeddings_not_configured`), so a provider outage is
  never reported as "not covered".

**Demo class.** After seeding a teacher, one command creates the class
"InSync demo: Programming Fundamentals" with the twelve syllabus topics, their
concept units and the synthetic materials from `fixtures/materials`, uploaded
through the same code as the API. Running it again changes nothing.

```bash
npm run demo:seed -- --teacher-email teacher@example.test
npm run demo:seed -- --teacher-email teacher@example.test   --other-teacher-email teacher2@example.test --invite student@example.test
```

`--other-teacher-email` adds a second class with the isolation material;
`--invite` sends invitations to existing student accounts. Start the backend so
its worker processes the queued materials.

## Tutoring (issue #30)

An enrolled student starts a tutoring session for a topic and asks questions;
the Tutor Agent (`agents/tutor.py`) answers through the router. The class
teacher can read sessions and the "not covered" flags.

| Method and path                           | Who                            | What                                                           |
| ----------------------------------------- | ------------------------------ | -------------------------------------------------------------- |
| `POST /topics/{id}/tutoring-sessions`     | Enrolled student               | Start a session (optional `class_session_id` of that topic)    |
| `GET /topics/{id}/tutoring-sessions`      | Enrolled student               | Own sessions, newest first                                     |
| `GET /tutoring-sessions/{id}`             | The learner, the class teacher | The session and its history                                    |
| `POST /tutoring-sessions/{id}/questions`  | The learner                    | `{question}`: the tutor's reply                                |
| `POST /tutoring-interactions/{id}/answer` | The learner                    | `{selected_option}` (or `null` to skip): marked, level updated |
| `POST /tutoring-sessions/{id}/end`        | The learner                    | End the session                                                |
| `GET /classes/{id}/tutoring-flags`        | Class teacher                  | Questions the material didn't cover                            |
| `POST /tutoring-flags/{id}/resolve`       | Class teacher                  | Mark a flag as handled                                         |

A reply has a `kind`: `answer` (explanation, worked example, a multiple-choice
check question and the cited sources, labelled `ai_generated`), `not_covered`
(a flag goes to the teacher), `off_topic`, `unclear`, `not_ready` (materials
still processing), `quiz_protected` (an answer to an in-progress quiz) or
`unavailable` (the approved S22 message). The correct option is never in a
reply; it is returned only after the learner answers or skips.

- **Pipeline** (P0-05 A): retrieval (#29) is the deterministic gate; a model
  then classifies the question as on-topic, off-topic or unclear; on-topic
  questions get a reply generated from the retrieved excerpts only, which is
  validated (sources, options, quiz answers) and checked for relevance by a
  second model call. Each is regenerated once, then the default message.
- **Levels** (P0-05 F): a session starts at the learner's quiz-difficulty level,
  1 for a new learner. The same question again (same normalized text) lowers
  the level when it is answered; a wrong check answer lowers it; two correct
  in a row raise it; levels stay within 1-3, and counters reset on every
  change. A skip, a "not covered" reply or a provider outage changes nothing.
- **Records:** `learner_context` (per student, topic and class),
  `tutoring_session`, `tutoring_interaction`, `tutoring_message` and
  `tutoring_flag` (migration `0008`), backend-only.
- **Model budget:** an answered question normally takes 3 text calls (topic
  check, reply, relevance check) and one embedding; with every regeneration,
  at most 7 text calls.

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

## Agent workflows (issue #17)

`agents/core/` holds the shared LangGraph infrastructure; see
[agents/README.md](agents/README.md). It implements no agent yet.

- **Runs.** Application code dispatches an `Event` (type, version, source,
  idempotency key, actor, payload) to the `EventRouter`. Unknown events and
  events from a producer that does not own them are refused. Each run is a row
  in the S16 `job` table (`pending`, `running`, `paused_for_review`, `failed`,
  `completed`), and its `job_id` is the LangGraph thread ID. The idempotency key
  is hashed with the event type and actor, so a repeated event returns the same
  run.
- **Checkpoints.** LangGraph's Postgres saver writes a checkpoint after every
  step (Q01 C1) into the private `insync_graph` schema, which migration `0004`
  creates. `setup()` is never called at runtime. Deserialization is strict:
  state holds plain JSON only.
- **Reviews.** A `review_node` records a `workflow_review` row and pauses the
  run. `ReviewService.decide` accepts only the class teacher (teacher reviews)
  or the named learner (learner reviews, such as personal tutor board changes),
  and only that kind's decisions (recommendations Approve/Dismiss, groups
  Approve/Edit). The decision is stored with its idempotency key before the run
  resumes; a repeat has no second effect. `resume_decided()` applies a decision
  whose resume was interrupted by a crash.
- **Failures.** An agent failure marks the job `failed` and keeps its
  checkpoints; only a safe code is logged. The 1-day review reminder belongs to
  the notification work.
- **Tracing.** LangGraph installs the LangSmith client. Tracing is off by
  default, and the router refuses to start if `LANGSMITH_TRACING` or
  `LANGCHAIN_TRACING_V2` is enabled, because it would send learner data to an
  external service.

## Background jobs (issue #19)

The job table is the queue (P0-07 S7): there is no other queue service. One
worker thread runs inside the backend process.

- **Submitting.** A request calls `app.state.workflows.router.submit(event)` and
  returns at once with the job ID; the worker runs the job. `dispatch` runs a
  job in the calling thread and is for scripts and tests only. Workflows are
  registered in `agents/workflows.py`; none is registered yet, so the worker
  does not start and no checkpoint connections are opened.
- **Claiming.** The worker claims the oldest due job with
  `FOR UPDATE SKIP LOCKED`, counts the attempt and holds a 2-minute lease
  (S10), renewed every 40 seconds while the job runs. Two workers never run the
  same job.
- **Recovery.** A `running` job whose lease expired belongs to a worker that
  stopped; the next worker continues it from its last checkpoint, so completed
  steps are not run again. A job that stopped its worker more than 3 times fails
  with `interrupted`. On a normal shutdown the worker stops after the current
  step and hands the job back without counting the attempt.
- **Retries** (user decision, 9 Dec 2026). A temporary failure
  (`model_unavailable`, `database_unavailable`, `interrupted`) is retried
  automatically: 3 attempts in total, waiting 1 minute, then 5 minutes. Any
  other failure, or the third, marks the job `failed` with its code in
  `last_error_code`; its checkpoints are kept. A manual retry runs it once more.
- **Cancelling.** A pending, running or paused job can be cancelled. A running
  job stops after its current step; a cancelled job's review can no longer be
  decided.
- **Reviews.** `ReviewService.decide(..., run_now=False)` only records the
  decision, and the worker resumes the run on its next round.

Endpoints (signed in; the requester and the class teacher only, anyone else
gets 404 `job_not_found`). Responses carry the status, attempts, the latest
failure code and the next automatic attempt, never the job's input:

| Method and path              | Body              | Result                                                                                                           |
| ---------------------------- | ----------------- | ---------------------------------------------------------------------------------------------------------------- |
| `GET /jobs/{job_id}`         |                   | The job's status                                                                                                 |
| `POST /jobs/{job_id}/cancel` |                   | `cancelled`; 409 `job_not_cancellable` once finished                                                             |
| `POST /jobs/{job_id}/retry`  | `{"attempts": n}` | `pending` again; 409 `job_not_retryable` unless failed. `n` is the attempt count shown, so a repeat does nothing |

Both `POST` endpoints need an `Idempotency-Key` header (P0-09 C2).
`INSYNC_WORKER_ENABLED=false` starts a process without the worker.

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

Authentication tests use synthetic ES256 keys and a fake JWKS endpoint (no
network). `test_auth_tokens.py` and `test_auth_api.py` cover valid, expired,
malformed, tampered, wrong-audience/issuer, anon/service-role, `alg: none`,
HS256-without-secret and unknown-key tokens, key caching and rotation, and 401/503
responses without token data. The database tests `tests/db/test_auth_access.py` and
`test_seed_teacher.py` cover `/me`, role claims that must not grant a role, the
sign-up trigger, API versus RLS agreement for every user and class in the synthetic
world, removal taking effect on the next request, and teacher seeding against a
fake Admin API.

Workflow tests: `tests/test_workflow_state.py` (merge and ownership rules,
no database) and `tests/db/test_workflow_infra.py`. The database tests use test
agents from `tests/workflowsupport.py`, never the five InSync agents. They cover
registered and unknown events, producer ownership, source-tagged evidence, review
pause and resume, who may decide, repeated events and approvals, a decision
interrupted by a crash, failures, client access to the new tables, and a restart
test that pauses a run in a separate process and resumes it in the test process.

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
