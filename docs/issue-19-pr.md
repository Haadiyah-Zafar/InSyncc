# [P1-09] Background execution and recovery (#19)

Refs #19. **Infrastructure only:** no real workflow is registered yet (material
processing, quiz generation and progress analysis register theirs in their own
issues), so the tests use test workflows. A different contributor must review
this before #19 is closed.

## Sources

- **P0-07 (approved):**
  - S7: a Postgres job table and a worker inside the backend. No other queue.
  - S10: a job lease with expiry, and an idempotency key.
  - S8 and S8a (per-call retries and deadlines) stay in the #18 gateway.
- **P0-02 Q01 (approved 9 Nov 2026):** a checkpoint after every step (C1), and
  the job states. This settles Q15's checkpoint-frequency question.
- **P0-09:** C1 error envelope, C2 idempotency keys on every change.
- **#17 (merged):** the `job` table, the router, reviews and checkpoints.
- **Decisions made by the user on 9 Dec 2026, for #19:**
  1. A temporary failure is retried automatically: 3 attempts in total, waiting
     1 minute, then 5 minutes. After that the job is `failed` with a reason
     code, and the requester or class teacher can retry it by hand.
  2. A new `cancelled` job state. The requester or class teacher can cancel a
     waiting job; a running job stops after its current step.
  3. New `requested_by` and `class_id` columns on the job table, and a
     `GET /jobs/{id}` status endpoint for the requester and the class teacher.
  4. A new `payload` column for the job's input.

  **Items 2–4 add columns and a status that are not in S16 (P0-08), so Anum may
  need to sign off.** `run_after` and `last_error_code` follow from item 1.

## Changes

- **Migration `0005_background_jobs`:**
  - `job_status` gains `cancelled`.
  - `job` gains `requested_by` (FK user), `class_id` (FK class), `payload`
    (JSONB), `run_after` and `last_error_code`, plus an index for the claim
    query.
  - The table keeps 0004's deny-by-default access.
  - The downgrade turns cancelled jobs into failed ones, since the old type has
    no `cancelled`.
- **`agents/core/jobs.py`:**
  - Claims use `FOR UPDATE SKIP LOCKED`, count the attempt and set the lease.
  - The attempt count fences a claim: a worker that lost its lease cannot renew
    it or record an outcome.
  - Also: lease renewal, finish, release, cancel and retry, all compare-and-set.
- **`agents/core/router.py`:**
  - `submit(event)` stores the job and returns at once. `dispatch` still runs
    inline, for scripts and tests.
  - `execute(claim)` streams the graph step by step and renews the lease
    between steps. A background thread also renews it during a long step.
  - It continues from the last checkpoint when there is one.
  - Failures are classified into temporary and permanent ones (see the next
    point) and then retried or failed (`RetryPolicy`).
- **`agents/core/base.py`:** a model-gateway failure becomes
  `model_<outcome>`, for example `model_unavailable`, instead of `agent_error`.
  This lets the worker tell a temporary outage apart.
- **`agents/core/worker.py`:**
  - Each round, `JobWorker` resumes decided reviews, then claims and runs one
    due job.
  - `workflow_runtime` builds the pool, the router, the review service and the
    worker for the app. It opens no connections while no workflow is
    registered.
- **`agents/core/review.py`:**
  - `decide(..., run_now=False)` only records the decision; the worker resumes
    the run.
  - A cancelled job's review raises `ReviewClosed`.
  - `resume_decided` continues past a failed run.
- **`app/main.py`:**
  - The worker runs in one AnyIO worker thread for the app's lifetime, so
    agents can reach the model gateway on the app's event loop.
  - On shutdown it stops after the current step and hands the job back.
  - `INSYNC_WORKER_ENABLED=false` turns it off.
- **`app/api/jobs.py`:** `GET /jobs/{id}`, `POST /jobs/{id}/cancel` and
  `POST /jobs/{id}/retry`.
- **`agents/workflows.py`:** the place where feature issues register their
  workflows. It is empty for now.
- **Docs:** `backend/README.md` (Background jobs), `backend/agents/README.md`
  and `backend/.env.example`.

## Decisions made within approved scope (please review)

- **What counts as temporary.** Only these failures are retried automatically:
  - `model_unavailable`: every model was busy or down, after #18's own
    failover;
  - `database_unavailable`;
  - `interrupted`: the worker stopped mid-run.

  The following are not retried automatically, because a retry would repeat
  them or spend free quota:
  - `agent_error`;
  - `invalid_output`;
  - `model_unverified`: validation failed even after S9's regeneration;
  - `model_configuration`;
  - `workflow_error`.

- **A manual retry runs the job exactly once more.** Once a job has had 3
  attempts, a manual retry gets no further automatic attempts. This keeps "never
  more than 3 runs" without a teacher's action.
- **The lease is 2 minutes, renewed every 40 seconds.** A stopped worker's job
  is continued within about 2 minutes.
  - A job that stops its worker more than 3 times fails with `interrupted`,
    instead of looping forever.
  - On a normal shutdown, the job is handed back without counting the attempt.
- **Continuing after a review decision is not a new attempt**, so reviews do not
  use up the retry budget.
- **Who sees a job.** Only the requester and the class teacher.
  - Classmates, other teachers and invitees get 404 `job_not_found`, like
    classes in #21.
  - Responses never include the payload, the idempotency key or workflow state.
- **Duplicate-safe changes.**
  - Both `POST` endpoints require an `Idempotency-Key` header (C2).
  - Cancelling a cancelled job changes nothing.
  - A retry names the attempt count it saw (`{"attempts": n}`), so a repeated
    request cannot start a second run, even after that run failed again. No
    extra table is needed for this.
- **No new event contract.** The status endpoint is the processing-status
  interface. Job "completed or failed" domain events (P0-09 §3.3) are left to
  the feature issues that need them.
- **Not here:**
  - a submit endpoint (each feature exposes its own);
  - the 1-day review reminder;
  - job-level deadlines (the S8a deadlines stay per model call in #18).

## Checks run (9 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on
  the changed Markdown: passed.
- `npm run test:backend`: **502 passed, 0 failed**.
- The new and changed database tests, all against the local Supabase Postgres:
  `test_background_jobs.py`, `test_jobs_api.py`, the updated
  `test_db_migrations.py` and `test_workflow_infra.py`. The model and migration
  comparison is empty.
- `npm run db:migrate` on the local Supabase database applied
  `0004 → 0005_background_jobs`.

### How the acceptance checks are covered

- **A slow job does not block ordinary requests; completion and failure are
  visible.** `test_a_slow_job_does_not_block_requests` starts the **real app**
  with its worker on the test database.
  - While a job is held inside a slow step, `/health` and `GET /jobs/{id}`
    answer at once, and the job shows `running`.
  - After the step is released, the job shows `completed`.
  - The worker-level tests show the same, and show failures with their codes.
- **Restart and duplicate delivery, without duplicate learning records.**
  - `test_a_job_continues_after_its_worker_process_is_killed` runs a worker in a
    **separate process** and kills it mid-step. A new worker waits for the
    lease to expire, then continues from the checkpoint. The completed step ran
    once, only the interrupted step ran again, and later steps ran once.
  - A repeated event, including one delivered after completion, finds the same
    job and runs nothing again.
  - Two workers racing for one job: exactly one runs it. The other cannot claim
    it even after the lease length has passed, because the lease is renewed.
  - A normal shutdown hands the job back; the next worker continues it and does
    not repeat steps.
  - A decision recorded with `run_now=False` is resumed by the worker exactly
    once.
- **Exhausted work stays diagnosable and retryable; no unapproved queue.**
  - A temporary failure waits 1 minute, then 5. The third failure leaves the
    job `failed` with `model_unavailable`, its attempts and its checkpoint.
  - A manual retry runs it once more; a repeated retry is ignored.
  - A permanent failure (`agent_error`) is not retried.
  - The only queue is the Postgres `job` table (S7).
- **Cancel.**
  - A cancelled pending job never runs.
  - A running job finishes its current step and runs no further steps.
  - A paused job's review can no longer be decided.
  - A finished job cannot be cancelled.
- **API access.**
  - The requester and the class teacher see the status. Other teachers, other
    classes' students, classmates, invitees and unlinked students get 404.
  - The input and key are never in the response.
  - A missing `Idempotency-Key` gets 422.
  - Finished jobs give 409 `job_not_cancellable`, and non-failed jobs give 409
    `job_not_retryable`.

## Not covered / follow-ups

- **Anum:** sign-off for the `cancelled` state and the new `job` columns, which
  are beyond S16 (P0-08).
- **Feature issues:** register the real workflows in `agents/workflows.py`, and
  expose their own submit endpoints. These include material processing, quiz
  generation (#35, #39 and others) and progress analysis.
- **Hosted:** not run against the hosted Supabase project or in CI. The timing
  assertions are generous (5 s) but run on a developer machine only.
- **Migration ordering:** `0005` follows `0004` (#17). The #16 ordering review
  is still pending.
