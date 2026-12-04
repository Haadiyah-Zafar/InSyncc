# Issue #34 verification

Prepared on 14 November 2026 and rebased on 4 December 2026 (Asia/Karachi),
branch `feat/34-adaptive-quiz-difficulty`, based on `main` at `6922767` (after
#20 merged in PR #90).

## Prerequisite evidence

#34 starts after #5 (P0-04), #6 (P0-05), #10 (P0-09) and #12 (P1-02), and has
no close-after dependencies. P0-04 §12 records decisions A–G as approved by Anum
on 7 November 2026; its Q05 mechanics and Q08 bookkeeping rows are still blank,
so the choices this issue needed are listed below.

## Implementation and checks

`backend/agents/heuristics/quiz_difficulty.py` adds `DifficultyHeuristic`: pure
functions with no model call, database or stored state. Each update returns a
new immutable `QuizState`.

- Levels `easy`, `medium`, `hard` (schema enum) with weights 1, 2, 3. A learner
  with no history starts at medium; a returning learner starts at the stored
  level (report §5.4, context §6.2).
- Two consecutive correct answers at the current level raise it, up to hard; two
  consecutive incorrect answers lower it, down to easy. An opposite answer breaks
  the streak and a level change resets it (P0-04 example 2).
- Only approved questions not yet answered in the attempt can be selected; an
  unapproved question cannot be recorded as answered (P0-04 B1).
- When the current level has no question, the nearest approved level is used
  (P0-04 A2). The answer counts at the level served (P0-04 E1). When no approved
  question is left at any level, selection returns `None` so the attempt can
  wait for the teacher (P0-04 A1).
- Two incorrect answers on one concept in one quiz mark it weak (report §5.4).
- Raw accuracy and weighted score are kept separate and exact. With no answers
  both are `None` ("no answers yet", P0-04 G), never 0. Rounding to four decimal
  places for storage belongs to #36.

`backend/tests/test_quiz_difficulty.py` adds 24 pytest cases, including the
report's six-question example (3/6 raw, 6/14 weighted, final medium, concept B
weak), every fallback direction, and 500 random answer sequences compared with
a literal reading of the streak rule. All #45 and #46 tests still pass.

Commands from the repository root:

```bash
uv sync --project backend --locked
npm run check
npm run test:backend
npm run test:frontend
git diff --check
```

The exact results are recorded in the PR.

## Choices for review

Chosen by the team member taking #34 on 14 November 2026, for the P0-04 owner
to confirm in the decision record:

1. Fallback order: the lower level first (medium → easy, then hard; hard →
   medium, then easy; easy → medium, then hard), then wait for the teacher.
2. A fallback answer does not count towards the current level and breaks the
   current-level streak, so two fallback answers never change the level.
3. Question order at a level: concepts weak in this quiz or in the learner's
   record first, then concepts not yet tested (not answered in this attempt and
   not in the learner's tested list), then the rest; remaining ties by
   `question_id`.
4. A weak concept stays weak for the rest of the quiz, even after a later
   correct answer on it (as in report §5.4). How quiz weakness relates to
   mastery is still Q07 and is not decided here.
5. At hard or easy, further answers in the same direction keep the level; this
   has no effect on the level the learner gets.

Suggested for #33/#35, not part of this issue: approve at least as many
questions per level as the quiz length, so a level rarely runs out.

## Limits and review

Two new files and this record only; no existing file, shared file, schema,
migration, lock file or frontend file changed. Question generation (#35),
saving attempts and answers (#36), quiz authoring (#33) and screens (#38) are
not part of this issue.

Issue #34 remains open for review and merge. No peer approval or issue closure is
claimed by this verification record.
