# [P1-06] Core database migrations and access-policy foundation (#16)

Refs #16. Do not close until the database tests have passed against PostgreSQL and a
second contributor has reviewed migration ordering.

## Sources

- Schema: P0-08 (#9), S1 user identity, S2 composite membership key, S19 dictionary
  names; candidate inventory §§1–5 and §8.
- Access: P0-03 (#4) Decision A1 (seeded teachers), B3 (invite by email:
  pending/enrolled/declined), C (read/write matrix), D2 (FastAPI plus RLS), E.
- Class dissolution: P0-07 S15.
- Stack: SQLAlchemy/Pydantic and Supabase PostgreSQL (AGENTS.md, context §252).

## Changes

- Dependencies (pinned): `sqlalchemy==2.1.9`, `alembic==1.20.1`,
  `psycopg[binary]==3.3.9`. `backend/uv.lock` was regenerated with uv 0.12.19
  and contains only these packages and their dependencies (Mako, MarkupSafe, tzdata).
- `app/db/`: declarative base with a constraint naming convention, the six core
  models, a sync engine/session (`get_db_session`: 503 when unconfigured),
  `act_as_user` (runs queries under a user's RLS rights) and `sql_script`
  (one statement per call, as psycopg 3 requires).
- `INSYNC_DATABASE_URL` is now read (optional, secret). Invalid values fail with
  the setting name only. The engine is lazy, and `/ready` makes no database claim.
- Alembic in `backend/alembic.ini` and `backend/migrations/`. There are two revisions:
  - `0001_core_tables`: tables, enums, keys and indexes; `joined_at`/`ended_at`
    checks; role-integrity triggers (teacher owns a class, student is a member,
    no role change that breaks either); class delete cascades (S15); user delete
    restricted. It is deny-by-default from this revision: client grants are revoked,
    including Supabase's default grants on Alembic's `alembic_version` table,
    and RLS is enabled with no policies.
  - `0002_core_access_policies`: `SECURITY DEFINER` helpers in `insync_private`,
    SELECT-only grants to `authenticated` and one read policy per table. There
    are no client write policies.
- npm scripts: `db:migrate` and `db:revision`. `.env.example` now documents the
  local `INSYNC_DATABASE_URL` and `INSYNC_TEST_DATABASE_URL`. The backend README
  documents the access model and the feature-migration conventions, and
  CONTRIBUTING links to them.
- Tests:
  - `tests/test_database_foundation.py` needs no DB: linear history and naming,
    offline SQL lockdown, splitter, URL redaction, and 503/lazy startup.
  - `tests/db/` (marker `db`): integrity rules, own/foreign class and student
    reads for teacher, enrolled, pending, declined and unlinked students,
    client-ID filters, no-claim, `anon`, write denial (including self-promotion
    to teacher), `service_role`, model/migration agreement, step-wise
    upgrade/downgrade/re-upgrade, and upgrade with existing data. The test
    database receives Supabase's default grants, so the tests prove that each
    revision removes client access.

## Decisions made within approved scope (please review)

- Alembic as the migration runner; Supabase CLI migrations are not used.
- Table name `user` is kept per S19 and must be quoted in SQL.
- No foreign key from `user.user_id` to `auth.users`, so the same revisions run on a
  plain test database. Profile sync and the sign-up trigger are left to #21.
- Status columns have no defaults (the dictionary gives none). Only IDs and
  `created_at` have server defaults.
- No uniqueness on topic/concept names or active sessions per topic (#24 decides).
- A pending invitation lets the student read the class row, so they can accept
  it. Content is visible only while enrolled. Teachers can read profiles of
  students they invited, whatever the invitation status.
- `INSYNC_DATABASE_URL` in `.env.example` now holds the public local default.
  `services:hosted-smoke` reads the same key, so point it at the hosted project
  when you run that check.

## Checks

Run on 8 Dec 2026 (Windows, local Supabase stack from `npm run services:up`):

- `npm run check:toolchain`, `npm run lint:python`, `npm run format:python:check`:
  passed. Prettier passes on every file this PR changes. On this machine it also
  flags 66 untouched files, because the clone has `core.autocrlf=true`
  (CRLF checkout, while `.editorconfig` requires LF). That is unrelated to this PR.
- `npm run services:smoke`: all 8 checks passed.
- `npm run test:backend`: **182 passed**, including 42 `db` tests against the local
  Supabase PostgreSQL 17. On this machine, pytest's default temp folder is not
  readable, which produced 13 `PermissionError` setup errors in existing
  `tmp_path` tests. These were rerun with `--basetemp` pointing at a writable
  folder.
- `npm run db:migrate` applied `0001` and `0002` to the local development database.
  `downgrade base` and re-upgrade also worked there.
- Afterwards, only `authenticated` holds SELECT on the six core tables. The
  Supabase REST API with the anon key returns 401 (42501) for `class`, `user` and
  `alembic_version`, both reads and inserts.

Not run: hosted Supabase (untouched) and CI (#15 not in place yet). A second
contributor must still review migration ordering.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
