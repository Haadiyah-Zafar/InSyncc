# [P3-04] Tutor Agent and tutoring persistence (#30)

Related to #30. Do not close it until a different contributor has reviewed it.
GitHub lists #24 (class sessions) as a start prerequisite. The approved P0-05 H
says a tutoring session may exist without a class session, so the link is
optional here.

This completes the backend path to a working Tutor Agent:

1. #27 upload;
2. #28 chunks and embeddings;
3. #29 retrieval;
4. #30 the Tutor Agent (this PR).

## Issue and outcome

An enrolled student starts a tutoring session for a topic and asks questions.
The Tutor Agent answers through the router; clients never call it directly.

- **Grounded answer.** It gives an explanation, a worked example and a
  multiple-choice check question, generated from the top 3 chunks of the
  student's own class and topic only, with the sources cited.
- **Gate, then classification (P0-05 A).** Relevant material must exist (#29,
  threshold 0.15). Then one model call classifies the question as on-topic,
  off-topic or unclear.
- **Validation.**
  - The answer is checked: sources must exist, the options must be distinct, the
    correct option must be in range, and it must not contain an answer to an
    in-progress quiz.
  - A second model call checks it is relevant and supported.
  - Each check regenerates once (#18 S9); after that, the student sees the
    approved S22 message.
- **Levels (P0-05 F).**
  - A session starts at the learner's quiz-difficulty level, and at 1 for a new
    learner (user decision).
  - The same question again (same text after normalization) lowers the level
    when it is answered.
  - A wrong check answer lowers it; two correct in a row raise it.
  - Levels stay within 1–3, and counters reset on every change.
  - Skips, "not covered" replies and provider outages never change the level.
- **Missing material (P0-05 G).** The student sees "the course material doesn't
  cover this". There's no off-topic label and no level change. A flag goes to
  the class teacher, who can list and resolve flags.
- **Check answers** (user decision: multiple choice). They are marked exactly on
  the server, and the correct option is revealed only after the student answers
  or skips. An answer is final.
- **History.** Every question and reply is stored with the session, and the
  learner and the class teacher can read it.
- **Records** (migration `0008`): `learner_context` (per student, topic and
  class, A3), `tutoring_session` (S9), `tutoring_interaction`,
  `tutoring_message` and `tutoring_flag`. All are backend-only.

## Decisions (user, 9 Dec 2026)

1. Check questions are multiple choice, marked exactly on the server.
2. A new learner starts at level 1.
3. A message table and a teacher-flag table are added.
4. No GitHub or browser work for this issue: the user creates the PR.

## Decisions made within approved scope (please review)

- **Schema beyond the candidate fields. Anum may need to sign off:**
  - `tutoring_session.level` and `.correct_streak`, the P0-05 F counters;
  - `tutoring_interaction.check_question`, `.check_answer` and
    `.check_selected`, for multiple choice. A skip is stored as -1.
  - `concept_id` is nullable: a free question's concept isn't detected yet.
  - The two new tables, `tutoring_message` and `tutoring_flag`.
  - `learner_context` is keyed by (student, topic, class), the approved A3 scope.
    It has only the candidate tutoring fields; other agents add theirs in their
    own issues.
- **Weak-concept override (F).** It needs concept mastery (#39); until then, the
  quiz-difficulty start applies.
- **Quiz-answer protection.** It runs through an interface (`ProtectedQuiz`)
  that returns no quizzes until attempts exist (#36). It is tested here against
  contract fixtures: a matching question is refused with no model call, and a
  draft containing the answer is rejected.
- **Synchronous questions.** A question runs in the request, through
  `router.dispatch`, with the 45 s interactive deadline. A repeat with the same
  `Idempotency-Key` returns the same reply without a second interaction.
- **Model check budgets.** The output-token limit for the topic and relevance
  checks went from 200 to 800 (`config/model_routes.toml`). At 200, the free
  reasoning models returned empty replies in the live check (see below).

## Acceptance evidence

- [x] Each issue acceptance criterion is addressed with evidence below.
- [ ] Start and closure prerequisites are satisfied: #24 is open, though its
      link is optional under P0-05 H. #29 is merged.

**Tooling and tests:**

- `npm run lint:python` and `npm run format:python:check`: passed.
- `npm run test:backend`: **665 passed, 0 failed**.
- `tests/db/test_tutor_agent.py` (16): the real router and workflow, the
  committed test world, a scripted model and exact retrieval vectors.
  - **Answers:** a grounded answer cites the right chunks, and there's no answer
    key in the reply or in the stored message.
  - **Levels:** a repeated question lowers the level (3 → 2, with the streak
    reset), and level 1 stays at 1.
  - **No model call needed:** no match or no material gives "not covered" plus
    a teacher flag; materials still processing give `not_ready`; off-topic and
    unclear questions get a message only.
  - **Validation:** an invalid draft is regenerated once, and two invalid drafts
    give the default message. An unsupported reply is regenerated, then
    refused.
  - **Outages:** the history is kept, and the level is not lowered on a
    repeated question.
  - **Quiz protection:** a matching question is refused, and a draft containing
    the answer is rejected.
  - **Duplicates and ended sessions:** a duplicate request returns one reply and
    one interaction; an ended session takes no questions.
- `tests/db/test_tutoring_api.py` (14):
  - **Starting sessions:** only enrolled students can start one (teacher 403,
    invitee 403, others 404), starting is idempotent, and a class-session link
    must belong to the same topic.
  - **History:** it is visible to the learner and the class teacher only, and a
    removed student loses it at once.
  - **Ending:** ending is idempotent, and questions after the end are refused.
  - **Questions without the runtime** get 503.
  - **Check answers:** correct, correct gives level 2; wrong lowers it; level 1
    floors; a skip changes nothing; level 3 caps.
  - **Answers are final.** The correct option appears only after answering, and
    an out-of-range option gives 422.
  - **Flags:** only the class teacher can list and resolve them.
  - **One end-to-end test through the real app:** start a session, ask, then
    repeat with the same key (same reply), then answer the check question, then
    read the history.
- Migration test: 0007 ↔ 0008 both ways. The model and migration comparison is
  empty.

**Real-provider check** (OpenRouter via `LLMServices`, real local Storage and
the real worker, the disposable test database with synthetic users; keys never
printed):

- **"Why does range(1, 5) stop at 4?" at level 2:**
  - a correct, grounded answer;
  - a worked example;
  - a valid check question ("How many times does the body of
    `for i in range(3, 8):` execute?");
  - 3 Loops chunks cited.
- **"What is photosynthesis?"** gave `not_covered`, and 1 teacher flag was
  created.
- **The same range question again** gave level 1, `repeated_question` was true,
  and the wording was noticeably simpler. The check question was "Why does
  range(1, 5) not include the number 5?".
- **"My while loop never ends"** gave `unavailable`. The gateway logs showed
  the topic and relevance checks failing on every free model, with `timeout`
  and `empty_reply` outcomes. Two consequences:
  - The output-token limit was raised to 800 (above), and the level is now
    applied only when an answer is delivered. A unit test covers this.
  - The diagnostic rerun then hit the free OpenRouter daily quota
    (`quota_exhausted`), so **the raised limits have not been verified live
    yet.**

**Not run:**

- the hosted Supabase project and CI;
- `GROQ_API_KEY` is not set locally, so the second gateway wasn't exercised.

## Contracts and shared files

- **API:** eight new endpoints, listed in the backend README "Tutoring" section.
  The #32 screens call these.
- **Schema:** migration `0008` follows `0007`. The ordering owner is the #16
  reviewer.
- **Shared files:**
  - `agents/workflows.py`: registers `tutoring`;
  - `app/main.py`;
  - `app/db/models.py`;
  - `config/model_routes.toml`: the two token limits;
  - `tests/test_database_foundation.py`.
- **For #36 and #39:** provide `ProtectedQuiz` (in-progress quiz questions and
  answers) and concept mastery for the weak-concept override.

## Review

Reviewer: <!-- a different contributor's GitHub handle -->

- [ ] A different contributor has reviewed the change.
- [ ] Relevant checks pass and review conversations are resolved.
- [x] Documentation and lockfiles match the change; no credentials are included.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
