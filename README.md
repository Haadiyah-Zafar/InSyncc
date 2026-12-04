# InSync

InSync is a planned learning platform connecting tutoring, quizzes, progress evidence,
teacher review, and group collaboration. The approved pilot includes a shared Python
editor with execution/output and a whiteboard with independent editing control.

This checkout provides repository tooling, a tested FastAPI foundation, and a
React/TypeScript application shell with an interactive whiteboard preview and sample
tutor interactions. See [backend setup](backend/README.md) and
[frontend setup](frontend/README.md). CI remains in issue #15.

## Repository layout

| Path              | Purpose                                                                              |
| ----------------- | ------------------------------------------------------------------------------------ |
| `frontend/`       | React/TypeScript shell, shared controls, API client, and tests                       |
| `backend/`        | Single FastAPI application, configuration, operational endpoints, and tests          |
| `backend/agents/` | Agent/LangGraph modules within that backend; contracts remain in their owning issues |
| `scripts/`        | Repository development checks                                                        |
| `planning/`       | Approved scope, open decisions, issue/dependency records                             |
| `docs/`           | Contributor and tooling verification records                                         |

## Install and check

Use Linux, macOS, or WSL with Node **24.19.0**, npm **11.9.0**, and uv **0.12.19**
on PATH. Python **3.12.14** is pinned; `uv sync` uses an existing matching
interpreter or installs it when absent. See the
[contribution guide](CONTRIBUTING.md) for installation options and lockfile policy.

Run these commands from the repository root (the directory containing `AGENTS.md`):

```bash
# In this cloud checkout:
cd /workspace/InSyncc
# In a local checkout, cd to your own InSyncc directory instead.
npm ci
uv sync --project backend --locked
npm run check
```

`npm run check` verifies exact executable versions, Prettier formatting, and Ruff
lint/format checks. It is a tooling check, not an application test or build. Run `npm run test:backend` for the backend test suite and `npm run dev:backend`
after configuring `backend/.env` to start the API. Use `npm run dev:frontend`, `npm run build:frontend`, and `npm run test:frontend`
for the frontend. See its README for browser integration checks.
Future feature PRs must add meaningful tests; a zero-test run is not acceptance evidence.

## Local services

Local development uses Redis (Docker Compose, `docker-compose.yml`) and the Supabase
CLI local stack (`supabase/`, PostgreSQL 17 with pgvector, Auth, Storage). Docker must be
running. Use `scripts/services.sh` through npm:

```bash
npm run services:up      # start Redis and the Supabase local stack
npm run services:status  # container status
npm run services:smoke   # real checks: Postgres/pgvector, Redis, Supabase Auth and Storage
npm run services:hosted-smoke  # the same Supabase checks against the hosted project in backend/.env
npm run services:reset   # recreate the empty insync_test database (pgvector on) and clear Redis DB 15
npm run services:down    # stop both
```

On Windows, the npm scripts call `bash`. Run them from Git Bash, or from WSL only when
Docker is available inside WSL: on the development machine for this work, the `bash` on
PATH is WSL's, which cannot reach Docker. The Supabase `vector` log container may restart in
a loop on Docker Desktop for Windows (it cannot list containers through the Docker socket).
It only collects logs; the service checks do not depend on it.

`services:smoke` exits non-zero when a check fails. If the Supabase stack is not running it
says so and asks you to run `services:up`. Local ports are bound to 127.0.0.1: Redis 6379,
Supabase API 54321, PostgreSQL 54322, Studio 54323.

Redis holds only temporary state, so `services:down` followed by `services:up` starts it empty.
PostgreSQL data is kept by the Supabase stack and survives a restart.

`services:smoke` creates and removes its own synthetic data: one Auth user (`smoke-*@example.com`)
and one private Storage bucket (`insync-smoke`), plus a throwaway pgvector database. Nothing
is left behind on success. Limits of the local checks: the local Kong gateway does not reject
Auth or REST requests with a wrong anon key (verified on 4 Dec 2026). The Supabase CLI generates
that gateway config and `supabase/config.toml` cannot add a key check, so this stays a documented
local limit; it is revisited with the hosted project. The Auth check therefore proves
sign-in with the right password and rejection of a wrong one, not anon-key enforcement; the
Storage check proves anonymous reads of the private bucket are denied.

The background worker (Postgres job table and worker, decisions S7/S10) is not part of this
stack yet. It belongs to #19, which will add its worker start and stop to `services:up` and `services:down`.

`services:hosted-smoke` reads the hosted project's URL, keys and `INSYNC_DATABASE_URL` from your
own `backend/.env`. It creates and removes synthetic data only, and the pgvector check runs in a
transaction that is rolled back. A check whose value is missing is reported as SKIP, not PASS.

Credentials are never printed by these commands. Get the local keys with
`npx --no-install supabase status -o env` and copy them into your own `backend/.env`.
No application schema exists yet, so `services:reset` creates an empty database; seed
data arrives with the database migrations in #16.

In restricted cloud shells where the default cache directories are not writable,
set these before installing/checking (no credentials are needed):

```bash
export npm_config_cache=/tmp/insync-npm-cache
export UV_CACHE_DIR=/tmp/insync-uv-cache
# Only needed if the pinned Python is absent and uv must download it:
export UV_PYTHON_INSTALL_DIR=/tmp/insync-python
```

Read [AGENTS.md](AGENTS.md), the [contribution guide](CONTRIBUTING.md), and the
[approved decision records](planning/decisions/README.md) before taking an issue.
