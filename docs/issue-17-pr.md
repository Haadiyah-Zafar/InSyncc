# [P1-07] LangGraph state, routing and review infrastructure (#17)

Refs #17. **Infrastructure only:** none of the five agents is implemented; the
tests use test agents. A different contributor must review this before #17 is
closed. GitHub also lists #16 as a blocker until its migration-ordering review is
done.

## Sources

- **P0-02 (Q01, approved by Anum on 9 Nov 2026):**
  - Scope A3. `InSyncState` is one state per workflow run.
  - Owner and merge matrix B: only the owning node writes its keys, and evidence
    is append-only and source-tagged.
  - C1: a checkpoint after every graph step, in Postgres.
  - D1: run output and group hints are not individual evidence.
  - A pending teacher review waits, and the teacher is reminded after 1 day.
  - Job states: pending, running, paused for review, failed, completed.
- **P0-07 / P0-08 S16:** the `job` table, with a lease and a unique idempotency
  key (approved).
- **P0-09:** C2 (idempotency keys on every change) and §3.3 (an event has a
  type, version, source, key, actor and payload).
- **AGENTS.md:**
  - Recommendations use Approve / Dismiss, and group proposals use Approve / Edit.
  - Clients never call agents directly.
  - P0-05 PT1: a learner approves board changes.
- **Decisions made by the user on 8 Dec 2026, for #17:**
  1. Use LangGraph's Postgres saver for checkpoints.
  2. Add a new `workflow_review` table. **It is not in the approved schema
     (P0-08), so Anum may need to sign off.**
  3. Create the S16 `job` table now, in #17.
  4. Start #17 although #16's review is still pending.

## Changes

- **Dependencies:** `langgraph==1.2.25` and `langgraph-checkpoint-postgres==3.2.1`.
  The lockfile adds their dependencies, including `langchain-core`, `psycopg-pool`
  and the `langsmith` client.
- **Migration `0004_workflow_infrastructure`:**
  - `public.job`: exactly the S16 columns, with the status enum from P0-02.
  - `public.workflow_review`: job, review key, kind, reviewer role, class or
    learner, status, decision, payload, decision key, and who decided and when.
    Check constraints tie the decision fields to the status.
  - The `insync_graph` schema with the saver's tables, frozen from its 3.2.1
    migrations and marked as applied.
  - Deny by default: client grants are revoked, RLS is enabled with no policies,
    and clients have no usage on `insync_graph`.
  - The downgrade removes all of it.
- **`agents/core/`:**
  - `state.py`: `InSyncState` and its merge reducers, plus `check_agent_update`
    for ownership.
  - `base.py`: `BaseAgent`. It validates output, tags evidence, enforces
    ownership and reduces failures to safe codes. `call_async` runs the async
    #18 gateway from a worker thread.
  - `router.py`: `Event` and `EventRouter`, covering registration, unknown events,
    producer ownership, actor-scoped idempotency, a checkpoint after every step
    (`durability="sync"`), paused/completed/failed status, and resume. It refuses
    to start when LangSmith tracing is enabled.
  - `review.py`:
    - `review_node`, which works for both teacher and learner reviews.
    - `ReviewService.decide`, which checks who may decide and which decisions
      are allowed, makes a repeat decision a no-op and refuses a conflicting one.
    - `resume_decided`, which applies a decision whose resume was interrupted by
      a crash.
    - The decision registry has recommendation (`approve`/`dismiss`) and
      `group_proposal` (`approve`/`edit`).
  - `checkpoint.py`: pooled and single-connection savers on `insync_graph`, with
    strict msgpack.
  - `jobs.py`: job creation and compare-and-set status changes.
  - `context.py`: the context passed to each run, and `workflow_graph()`.
- **Models:** `Job` and `WorkflowReview` in `app/db/models.py`.
- **Docs:** `backend/README.md` (Agent workflows) and `backend/agents/README.md`.

## Decisions made within approved scope (please review)

- The idempotency key is stored as `sha256(event type, actor, client key)`. Two
  users can therefore never collide on, or find, each other's runs, and the raw
  client key is never stored.
- **Who may decide.** A teacher review can be decided only by the teacher who
  owns its class. A learner review can be decided only by that learner.
  - Someone with no relation to the review gets `ReviewNotFound`, so its
    existence isn't revealed.
  - A student of the class gets `ReviewForbidden`.
  - The future API maps these to 404 and 403, like #21.
- **Decision sets.** Only recommendation and group-proposal decisions are
  registered here. Quiz-question review and tutor board changes register their
  own sets in their feature issues, so this PR doesn't invent their wording.
- **Interrupt contents.** The interrupt (and so the checkpoint) holds only the
  review ID and kind, never learner text.
- **No API endpoints.** REST payloads for reviews and events belong to the feature
  issues under the P0-09 contracts.
- **Not in #17:**
  - Picking up a job that crashed before it started, which is #19's worker with
    leases.
  - Retrying failed jobs.
  - The 1-day review reminder.

## Checks run (8 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on the
  changed Markdown: passed.
- `npm run test:backend`: **465 passed**, 0 failed. An earlier run failed one
  test, `test_models_define_only_the_issue_16_core_tables`, because it pins the
  model list to #16's tables. It was updated to include `job` and
  `workflow_review`, and the full suite was then re-run.
- The new tests, all run against the local Supabase Postgres:
  `test_workflow_state.py`, `test_workflow_infra.py`, and the updated
  `test_db_migrations.py` and `test_db_schema.py`: **50 passed**. The model and
  migration comparison is empty.
- `npm run db:migrate` on the local Supabase database applied
  `0003 → 0004_workflow_infrastructure`.

### How the acceptance checks are covered

- **Routing.** Registered versus unknown event types and versions, a producer
  that isn't allowed (no run is started), event validation (extra fields are
  rejected), and evidence from two producers with the same key (both kept; a
  same-source repeat is ignored).
- **Review survives a restart.** `test_pending_review_survives_a_process_restart`
  pauses a run in a **separate Python process**, which then exits. A new runtime
  in the test process finds the pending review and resumes it on the class
  teacher's approval. The step before the review ran once in total.
- **Only authorized decisions resume a run.** Another class's teacher, an
  unlinked student, an enrolled student and an invitee are all refused, and the
  run stays paused. Decisions outside the kind's set are refused. A learner
  review accepts only that learner.
- **No duplicate effects.**
  - A repeated event returns the same run.
  - The same client key from two actors gives two runs.
  - A repeated approval with the same key has no second effect, and a
    conflicting decision afterwards is refused.
  - A decision interrupted by a crash is applied exactly once by
    `resume_decided`.
- **Failures.** An agent error or an invalid output marks the job failed with
  only a safe code, no learner text in the logs, and the completed step's
  checkpoint kept.
- **Storage boundaries.** `anon` and `authenticated` have no access to `job`,
  `workflow_review` or `insync_graph`. The frozen checkpoint SQL matches the
  installed saver. LangSmith tracing cannot be switched on.

## Not covered / follow-ups

- **Anum:** sign-off for the new `workflow_review` table, since it isn't in P0-08.
- **#19:** worker leases, recovery of `pending` jobs, retries, and calling
  `resume_decided` periodically.
- **Feature issues:** register the real agents, events (P0-09 payloads), review
  kinds and endpoints. Mock-only infrastructure tests don't prove any agent
  works.
- **Upgrades:** a LangGraph upgrade that changes the checkpoint tables makes
  `test_frozen_checkpoint_tables_match_the_installed_saver` fail. It then needs a
  new migration.
- **Migration ordering:** `0004` follows `0003` (#21). The #16 ordering review is
  still pending.
