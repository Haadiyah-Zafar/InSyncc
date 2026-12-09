# Demo pathway: what is really working, screen by screen

Prepared 9 Dec 2026 against the V1 design handoff (`design/README.md`) and the
backend as it stands:

- on `main`: #19, #21, #23, #27, #28 and #29;
- on the unmerged branch `feat/30-tutor-agent`: #30.

Use this to decide which screens to wire to the real API for the demo, and
which to show as clearly labelled design prototypes.

**Legend:**

- **Live**: the backend exists and is tested; wire the screen to it.
- **Partly live**: part of the screen has a backend; the rest stays design-only.
- **Prototype only**: there is no backend yet. Show it as the design, labelled
  "prototype", and don't claim it works.

## Student screens

| #   | Screen                 | Demo status     | Backend to call                                                                                                                                                                                                                  | Not available yet                                                |
| --- | ---------------------- | --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| 00  | Sign in                | **Live**        | Supabase Auth (sign up, sign in, reset); `GET /me` (#21); `GET /invitations`, `POST /classes/{id}/invitation/accept` and `/decline` (#23)                                                                                        | —                                                                |
| 01  | Home                   | **Partly live** | `GET /classes`, `GET /classes/{id}/topics`; "continue session" from `GET /topics/{id}/tutoring-sessions`; history from the same (#30)                                                                                            | Progress card (#39); upcoming group session (#24, #47)           |
| 02  | Session welcome        | **Live**        | `POST /topics/{id}/tutoring-sessions` (#30): starts at the learner's level                                                                                                                                                       | —                                                                |
| 03  | Scratch board          | **Prototype**   | Frontend-only board today                                                                                                                                                                                                        | Saving board objects (#69)                                       |
| 04  | Lesson board           | **Partly live** | The tutor panel's "ask" is live: `POST /tutoring-sessions/{id}/questions` returns an explanation, worked example, check question, cited sources, and the not covered, off-topic, unclear, not ready and unavailable states (#30) | Ask + circle on board objects (#71)                              |
| 05  | Tutor suggestion card  | **Prototype**   | —                                                                                                                                                                                                                                | Tutor-proposed board changes and learner approval (#69, #70)     |
| 06  | Check understanding    | **Live**        | The check question comes in the tutor reply; `POST /tutoring-interactions/{id}/answer` marks it, reveals the correct option and returns the new level and streak (#30)                                                           | —                                                                |
| 07  | Session history        | **Live**        | `GET /tutoring-sessions/{id}`: every question and reply, with check results once answered (#30)                                                                                                                                  | "What was approved" on the board (#69)                           |
| 08  | Shared group workspace | **Prototype**   | The #20 Yjs proof works in development only; it is not the product feature                                                                                                                                                       | Groups, shared board and editor, control holders (#47, #50, #52) |

## Teacher screens

| #   | Screen               | Demo status     | Backend to call                                                                                                                                                                                                               | Not available yet                                                                           |
| --- | -------------------- | --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| T00 | Sign in              | **Live**        | Supabase Auth with a seeded teacher (`npm run auth:seed-teacher`); `GET /me` gives `role: teacher`                                                                                                                            | —                                                                                           |
| T01 | Dashboard            | **Partly live** | Material gaps: `GET /classes/{id}/tutoring-flags` (#30) and failed or processing materials from `GET /topics/{id}/materials` (#27); classes from `GET /classes`                                                               | Recommendations, quiz questions, group proposals, concept snapshot, next session            |
| T02 | Recommendations      | **Prototype**   | —                                                                                                                                                                                                                             | #40, #41 (the calculation rules exist in `agents/heuristics`, but there's no API)           |
| T03 | Quiz question review | **Prototype**   | —                                                                                                                                                                                                                             | #33, #35                                                                                    |
| T04 | Group proposal       | **Prototype**   | —                                                                                                                                                                                                                             | #47 (the balanced and strength-based algorithms exist from #45 and #46, but there's no API) |
| T05 | Class                | **Live**        | `GET /classes/{id}`; members `GET /classes/{id}/members`; invite `POST /classes/{id}/invitations`; remove `DELETE /classes/{id}/members/{student}`; rename, archive; topics and concepts (#23)                                | Creating a class isn't designed yet; use `POST /classes` or the demo seed                   |
| T06 | Observe a live group | **Prototype**   | —                                                                                                                                                                                                                             | #50, #52                                                                                    |
| T07 | Insights             | **Prototype**   | —                                                                                                                                                                                                                             | #39 (Progress Agent)                                                                        |
| T08 | Materials            | **Live**        | Upload `POST /topics/{id}/materials` (multipart); list `GET /topics/{id}/materials` with `processing`, `ready` or `failed` and `processing_error`; retry, delete, download link (#27, #28); job status `GET /jobs/{id}` (#19) | —                                                                                           |
| T09 | Quizzes              | **Prototype**   | —                                                                                                                                                                                                                             | #33 to #36                                                                                  |
| T10 | New quiz             | **Prototype**   | —                                                                                                                                                                                                                             | #35                                                                                         |
| T11 | Learning session     | **Prototype**   | —                                                                                                                                                                                                                             | #24 (the table exists; there's no API)                                                      |

**Live in the demo:** sign-in, invitations, class and members, topics,
materials, and the whole personal tutoring loop. That covers 5 student screens
fully or partly (00, 02, 06, 07, and the tutor panel of 04) and 3 teacher
screens (T00, T05, T08), plus part of T01.

## The demo script (about 6 minutes)

A teacher sets up the class, a student learns from the tutor, and the gap the
tutor finds goes back to the teacher.

**One-time setup** (before recording):

1. Put the real local `SERVICE_ROLE_KEY` from `npx --no-install supabase status`
   into `INSYNC_SUPABASE_SERVICE_ROLE_KEY` in `backend/.env`.
2. `OPENROUTER_API_KEY` is already set. Free models are rate-limited, so record
   early in the day. `GROQ_API_KEY` adds the second gateway if you have one.
3. Seed the teacher: `npm run auth:seed-teacher -- --email teacher@example.test
--name "Ms Example" --password-prompt`.
4. Start the stack: `npm run services:up`, the backend, and the frontend.
5. Sign up the student in the app (00), and confirm the email in Inbucket at
   `http://127.0.0.1:54324`.
6. Run `npm run demo:seed -- --teacher-email teacher@example.test --invite
student@example.test`. It creates the class, the 12 topics and the 12
   synthetic materials, and the worker processes them. Optionally leave one
   topic without material, to show the gap.

**On camera:**

| Step | Who     | Screen       | What you show                                                                                                 | Real backend                 |
| ---- | ------- | ------------ | ------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| 1    | Teacher | T00 then T05 | Sign in, open the class: enrolled, invited and declined students; invite a student by email                   | #21, #23                     |
| 2    | Teacher | T08          | Upload a PDF to a topic: `processing` then `ready`. Upload a scanned PDF: `failed` with "no text found"       | #27, #28, #19                |
| 3    | Student | 00 then 01   | Sign in, accept the invitation; Home shows the class and its topics                                           | #21, #23                     |
| 4    | Student | 02 then 04   | Start a session on Loops and ask "Why does range(1, 5) stop at 4?": explanation, worked example, cited source | #29, #30                     |
| 5    | Student | 06           | Answer the check question: feedback and the correct option. Two correct answers in a row raise the level      | #30                          |
| 6    | Student | 04           | Ask the same question again: simpler wording (level down). Ask "What is photosynthesis?": "not covered"       | #30                          |
| 7    | Student | 07           | Session history: every question, reply and check result                                                       | #30                          |
| 8    | Teacher | T01          | The dashboard's material gaps show the student's uncovered question; upload material to fill it               | #30, #27                     |
| 9    | Both    | (narration)  | Isolation: a student never receives another class's material                                                  | #29 (tested with the marker) |

Then show T02, T04 and T07 as **design prototypes**, saying they are designed and
their rules decided, with the agents coming next.

## Where each screen lives after the three V1 slices

Decided on 9 Dec 2026: every V1 screen is built; screens without a backend use
made-up values with no "sample" tag in the UI. The sample values live in
`frontend/src/features/teacher/samples.ts` and
`frontend/src/features/student/samples.ts`, use the demo class's Loops topic,
and are never sent to the API. Decisions on sample screens stay on the page and
are lost on reload.

| Screen                    | Route                      | Data                                                     |
| ------------------------- | -------------------------- | -------------------------------------------------------- |
| 03 Scratch board          | `/student/scratch`         | Board only; nothing saved                                |
| 05 Tutor suggestion       | `/student/example`         | Sample lesson; each change approved on its own           |
| 08 Shared group workspace | `/student/group`           | Sample Group Maple                                       |
| My progress               | `/student/progress`        | Sample fractions                                         |
| T02 Recommendations       | `/teacher/recommendations` | Sample                                                   |
| T03 Quiz question review  | `/teacher/questions`       | Sample                                                   |
| T04 Group proposal        | `/teacher/groups`          | Sample                                                   |
| T06 Observe a live group  | `/teacher/live`            | Sample                                                   |
| T07 Insights              | `/teacher/insights`        | Sample                                                   |
| T09 Quizzes               | `/teacher/quizzes`         | Sample                                                   |
| T10 New quiz              | `/teacher/quizzes/new`     | Live topics and concepts; drafting is sample             |
| T11 Learning session      | `/teacher/sessions`        | Live topics and ready-file counts; the session is sample |

The earlier standalone previews stay at `/quiz-preview`, `/grouping-preview`,
`/progress-preview` and `/shared-editor-proof` (the #20 Yjs proof).

## Frontend work this needs

1. **API client** (`frontend/src/lib/api.ts`). It has only GET, with a 10 s
   timeout. Add:
   - POST, PATCH and DELETE with JSON, sending an `Idempotency-Key` header
     (`crypto.randomUUID()`) on every change;
   - multipart upload for materials;
   - a longer timeout for tutor questions, which can take up to 45 s on the
     interactive deadline;
   - reading the `{"error": {"code", "message"}}` body, so screens can show
     `not_enrolled`, `class_archived`, `file_too_large` and so on.
2. **Polling.** Poll material status (`GET /topics/{id}/materials`) every few
   seconds while anything is `processing`.
3. **Tutor reply states.** Render each `kind`: `answer`, `not_covered`,
   `off_topic`, `unclear`, `not_ready`, `quiz_protected`, `unavailable`. Show the
   "AI-generated" label on answers.
4. **Labels.** Mark prototype-only screens clearly, so the demo never presents
   them as working.

## Small backend gaps worth closing before recording

- **Merge #30**, which is currently a local branch.
- **A teacher-facing list of a class's tutoring sessions.** Today a teacher can
  read a session only by its ID. A small addition.
- **#24 learning sessions** (T11). The table exists and the issue is
  medium-sized. It would make T11 live and is formally listed before #30.
- **A live retest of the tutor** after today's free-quota reset, to confirm the
  raised check-token limits.
