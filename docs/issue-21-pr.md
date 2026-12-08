# [P2-01] Backend authentication and authorization (#21)

Refs #21. A human or peer review is still required before closing.

## Sources

- Access: P0-03 (#4) Decision A1 (seeded teachers), B3 (invite by email:
  pending/enrolled/declined), C (read/write matrix), D2 (FastAPI plus RLS), E
  (expired tokens refused; removal takes effect on the next request).
- Errors: P0-09 Decision C1 (envelope is `code` and `message` only, request ID in
  the `X-Request-ID` header).
- #21 decisions made by the user on 8 Dec 2026:
  1. Verify tokens locally with Supabase's published signing keys (JWKS, cached),
     with HS256 and the legacy secret as an option, instead of calling Supabase
     on every request.
  2. A database trigger on `auth.users` creates the profile at sign-up: role
     always `student`, with the name from the sign-up form.
  3. Switch to the C1 error envelope in this issue and update the existing tests.
- Frontend contract (#22): `frontend/src/lib/api.ts` sends
  `Authorization: Bearer <access_token>` and reads only `X-Request-ID` from errors.
  `AuthContext` reads `app_metadata.role` and signs up with
  `user_metadata.display_name`.

## Changes

- Dependency: `pyjwt[crypto]==2.15.1`. `uv.lock` adds `pyjwt`, `cryptography`,
  `cffi` and `pycparser`.
- `app/errors.py`, `app/middleware.py`, `app/main.py`: the C1 envelope
  `{"error":{"code","message"}}`, with stable codes for plain HTTP errors and an
  `AppError` for domain errors. Every error is `Cache-Control: no-store`. The
  request ID is in the `X-Request-ID` header, no longer in the body.
- `app/auth/tokens.py` (`TokenVerifier`):
  - **Keys.** Signing keys come from `<url>/auth/v1/.well-known/jwks.json`. They
    are cached for 10 minutes. A new key ID triggers an early refetch, at most
    every 30 s. If a refresh fails, the cached keys stay in use. If there is no
    cache, verification is unavailable (503).
  - **Algorithm and signature.** The algorithm must match the published key.
    `none` is always refused, and HS256 is refused unless
    `INSYNC_SUPABASE_JWT_SECRET` is set.
  - **Claims.** `exp` is checked with a 10 s leeway. The token must also have
    `aud = authenticated`, `iss = <url>/auth/v1`, `role = authenticated` and a
    UUID `sub`.
  - **Errors** carry a reason code only.
- `app/auth/dependencies.py`:
  - **`verified_token`.** The token comes from `Authorization: Bearer` only. A
    missing, duplicate or non-Bearer header gets one generic 401
    `not_authenticated` with `WWW-Authenticate: Bearer`. The reason is logged
    with the request ID only.
  - **`CurrentUser`.** Loads the `public."user"` row. The role comes from that
    row, never from token claims. A valid user with no profile row gets 403
    `profile_missing`.
  - **`TeacherUser`.** Anyone who isn't a teacher gets 403 `teacher_only`.
- `app/auth/access.py`: `ClassReader`, `ClassContentReader` and `ClassTeacher`
  for a `class_id` path parameter. They give the same answers as the #16 RLS
  helpers (`is_class_invitee_or_member`, `can_read_class_content`,
  `is_class_teacher`), and membership is read on every request.
- `GET /me` (`app/api/me.py`): `user_id`, `role`, `full_name` and `email`, with
  `no-store`.
- Migration `0003_profile_from_signup`:
  - SECURITY DEFINER trigger functions in `insync_private`, which nobody else may
    execute.
  - AFTER INSERT on `auth.users`: creates a `student` profile, named from
    `display_name` or, if that's blank, the email's local part.
    `raw_app_meta_data` is never read.
  - AFTER UPDATE OF email: copies the new email to the profile.
  - Backfills existing auth users.
  - The downgrade removes the triggers and functions and keeps the profiles.
- `npm run auth:seed-teacher` (`app/auth/seed_teacher.py`), for P0-03 A1:
  - Through the Admin API with the service-role key: creates the user with a
    confirmed email and `app_metadata.role = teacher`. If the email already
    exists, it sets that role on the existing account.
  - Then sets the database role to `teacher`.
  - Password: no password is set by default; the teacher uses "Forgot password".
    `--password-prompt` asks for one with hidden input.
  - Output: prints the email and user ID only.
- Config:
  - `INSYNC_SUPABASE_URL` (optional; without it, signed-in endpoints answer 503
    `auth_unavailable`).
  - `INSYNC_SUPABASE_JWT_SECRET` (optional, secret).
  - `INSYNC_SUPABASE_SERVICE_ROLE_KEY` (secret, read only by the seed command).
  - `.env.example` and the backend README are updated.
- Tests:
  - `tests/authsupport.py`: synthetic ES256 keys and a fake JWKS endpoint.
  - `test_auth_tokens.py` (31 tests): valid ES256 and HS256 tokens; expired
    tokens and the leeway; wrong audience and issuer; missing claims; anon and
    service-role tokens; a bad `sub`; malformed tokens; a tampered payload; the
    wrong key under a known key ID; `alg: none`; HS256 without a secret; HS384;
    unknown and missing key IDs; no token in errors; caching, rotation and the
    rate limit; unreachable keys with and without a cache; concurrent first
    fetch.
  - `test_auth_api.py`:
    - credentials: missing, empty, Basic, two headers;
    - 401 responses: the same generic body, with no token or claims in the
      response or the logs;
    - 503 cases: no database, unreachable keys, unset URL;
    - secrets hidden from `Settings`.
  - `tests/db/test_auth_access.py`:
    - `/me`: comes from the DB; `app_metadata`/`user_metadata` role claims don't
      grant teacher; teacher-only routes; missing profile.
    - Sign-up trigger: student profile, name fallback, no email, duplicate email,
      email sync, no EXECUTE for client roles.
    - **API against RLS:** a status match for every user in the synthetic world,
      for both classes and an unknown class, on all three checks.
    - Stable denial codes; removal takes effect on the next request; a malformed
      ID gives 422.
  - `tests/db/test_seed_teacher.py`, against a fake Admin API that inserts into
    `auth.users` so the real trigger runs: create; promote an existing student;
    refuse a student with a class membership; input validation before any call;
    a missing key; no key or response text in errors.
  - Updated: the `test_foundation.py` envelope assertions, and
    `test_db_migrations.py` (adds the 0002 → 0003 step and the downgrade back to
    0002). `supabase_compat.sql` adds a minimal `auth.users` table.

## Decisions made within approved scope (please review)

- **404 or 403.** A class the caller has no relation to is 404
  `class_not_found`: none at all, declined, or another teacher's class. This
  doesn't reveal that the class exists. A class the caller can see but can't act
  on is 403 (`not_enrolled` for an invitee asking for content, `teacher_only`
  for a student on a teacher route).
- **Missing profile.** A valid token with no profile row is 403
  `profile_missing`. The API never creates profiles.
- **When the trigger creates no profile.** A sign-up with no email, or with an
  email another profile already uses, gets no profile row instead of failing.
- **Seeding.** The seed command works against any project whose service-role key
  is configured, including the hosted one. It refuses to promote a student who
  has a class membership; the database rule from #16 enforces the same thing.
- **Not handled yet.** Deleting an auth user doesn't touch the profile, because
  user deletion is unspecified (as in #16).
- **WebSocket expiry.** `Principal.token_expires_at` is exposed so WebSocket
  endpoints can close at expiry (P0-03 E). No authenticated WebSocket exists
  yet: the #20 proof routes are development-only.
- **Group checks.** Deferred to the issues that add group tables.

## Checks run (8 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed.
- Prettier (`--end-of-line auto`) on the changed Markdown and JSON: passed.
- `npm run test:backend`: **431 passed**. The local Supabase Postgres served as
  the test database; the 64 database tests ran and none were skipped.
- `npm run db:migrate` on the local Supabase database:
  `0002 → 0003_profile_from_signup` applied. This proves the trigger can be
  created on the real `auth.users`.

### Live local check (real local Supabase Auth, separate from the test doubles)

The check was a throwaway script. The local keys were loaded from
`supabase status -o env` into the process environment only, and nothing was
printed.

- A sign-up through `/auth/v1/signup` that sent `display_name` and a forged
  `role: teacher` gave `/me` 200 with role `student` and the form name.
- A tampered signature gave 401 `not_authenticated`. The anon key used as a
  bearer token also gave 401.
- The seed command against the real Admin API created the teacher; password
  sign-in returned `app_metadata.role = teacher`, and `/me` returned `teacher`.
- All synthetic users were deleted afterwards, from Auth and from the profile
  table.

## Not covered / follow-ups

- The hosted Supabase project was not checked; only the local stack was.
- `backend/.env` in this checkout still holds the placeholder Supabase keys. Copy
  the real ones in before running `auth:seed-teacher`.
- The frontend still decides which screens to show from `app_metadata.role`. The
  seed command keeps that in step with the database, but `/me` is the
  authority. The #22 owners may want the frontend to read it.
- The local Kong gateway doesn't enforce the anon key (README, 4 Dec 2026). This
  is unchanged.
- Migration ordering: `0003` follows `0002`. The #16 ordering review is still
  pending with its reviewer.
