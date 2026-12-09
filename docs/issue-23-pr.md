# [P2-03] Classes, enrollment, topics and concepts (#23)

Refs #23. This is the first step toward the Tutor Agent (#30). The order is:

1. #23 classes and topics;
2. #24 sessions and #27 material upload;
3. #28 embeddings;
4. #29 retrieval;
5. #30 the Tutor Agent.

**Ownership:** Anum self-assigned #23 on GitHub. The user chose on 9 Dec 2026 to
build it and to tell Anum. A different contributor must review this before #23
is closed.

## Sources

- **P0-03 (approved by Anum, 7 Nov 2026):**
  - A1: teachers are seeded accounts.
  - B3: the teacher invites a student by email, and the student accepts or
    declines. `pending` is an open invitation, and a declined invitation is kept
    as `declined`.
  - E: removing a student ends their access at once.
  - C: the read and write matrix, with D2 enforcement.
- **P0-01 UC14:** the owner creates, updates and archive-confirms a class, and
  archiving keeps its records.
- **P0-09:** C1 error envelope, C2 idempotency keys on every change.
- **#16 schema and #21 access helpers:** a class with no relation gives 404; a
  class the user can see but not act on gives 403.
- **Decisions made by the user on 9 Dec 2026, for #23:**
  1. Build #23 now; the user will tell Anum.
  2. Only an existing student account can be invited. An unknown email is
     refused with a clear message.
  3. A student who declined can be invited again.
  4. Archiving needs the class name typed again. Afterwards, the class is
     read-only for everyone who could read it before.

## Changes

- **`app/api/classes.py`:**
  - Classes: create, list, read, rename and archive.
  - Membership: list members, invite by email, and withdraw an invitation or
    remove a student.
  - Student invitations: list, accept and decline.
- **`app/api/topics.py`:**
  - Topics: list, create, read and update (name and description).
  - Concepts: list, create and rename.
- **`app/api/idempotency.py`:**
  - Defines the `Idempotency-Key` header.
  - A create derives the new record's ID from the key (UUIDv5 of the kind, the
    caller and the key). A repeated create therefore returns the same record,
    without a key table.
- **`app/main.py`:** mounts both routers.
- **Docs:** the "Classes, invitations, topics and concepts" section of
  `backend/README.md`.
- **No migration:** the #16 schema already has every column needed.

## Decisions made within approved scope (please review)

- **`join_code` is not used.** The approved B3 flow doesn't need it. The column
  (S2) gets a random value and is never returned.
- **Archiving cannot be undone here**, because no unarchive rule is approved.
  - Archiving an archived class changes nothing.
  - Accepting an invitation to an archived class is refused.
- **Declined records are kept**, as P0-03 B3 requires. The teacher can't delete
  a declined record; they can invite the student again.
- **Students don't see the member list.** No approved rule lets students see
  their classmates' names or emails, so only the teacher can.
- **Topic and concept names are unique within their parent, ignoring case.**
  This stops a teacher creating two "Loops" topics in one class. Another class
  can reuse a name.
- **No delete for topics or concepts.** Learner state (P0-02, per student and
  topic), materials and evidence will refer to them, and no deletion rule is
  approved. This can be added once one is.
- **An invited student can see the class row but not its content**, as the #16
  RLS and the #21 helpers already define.
- **The teacher role isn't revealed.** Inviting a teacher's email gives the same
  "no student account" answer as an unknown email.

## Checks run (9 Dec 2026)

- `npm run lint:python` and `npm run format:python:check`: passed. Prettier on the
  changed Markdown: passed.
- `tests/db/test_classes_api.py`: **26 passed**, against the local Supabase
  Postgres. Each test runs in a rolled-back transaction with synthetic signed
  tokens.
- `npm run test:backend`: **491 passed, 0 failed** (this branch is based on `main`, without the #19 tests).

### How the acceptance checks are covered

- **Teacher and student journeys, including valid, invalid and duplicate
  enrollment, and unauthorized changes:**
  - A student is invited, sees the invitation, accepts, and then reads the
    topics.
  - A repeated invite or accept changes nothing.
  - An unknown email or a teacher's email is refused, and no row is created.
  - A student declines, then a late accept is refused; the teacher re-invites
    them.
  - A removed student loses class and topic access on the next request.
  - Students and other teachers can't create, rename, archive, invite, remove or
    edit topics and concepts. They get 403, or 404 when they have no relation.
  - Create is validated: blank or over-long names, and a missing idempotency
    key, all give 422.
- **Archiving uses the approved confirmation and keeps the records:**
  - A wrong name gives 422, and the class stays active.
  - After archiving, members, topics and concepts are still readable by the
    teacher and the enrolled student.
  - All eight kinds of change, including accepting an invitation, give 409
    `class_archived`.
- **Topics and concepts stay distinct:**
  - Concepts belong to one topic, and a topic's concept list never includes
    another topic's concepts.
  - Duplicate names in the same parent give 409; the same name in another class
    is allowed.
  - A new class's topic list is `[]`, and unknown IDs give 404 with their own
    codes.

## Not covered / follow-ups

- **Anum:** let her know #23 is built (she is assigned), and ask her to review.
- **Frontend:** the class screens (#25) can now use these endpoints.
- **Next on the tutor path:** #24 (sessions, after #19 is merged) and #27
  (material upload).
- **Not run** against the hosted Supabase project or in CI.
