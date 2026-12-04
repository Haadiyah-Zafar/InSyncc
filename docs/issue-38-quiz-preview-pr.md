## Adaptive quiz preview

Related to #38 (P4-06) and #34 (P4-02). This is a partial frontend preview, not
closure of #38 or approval of its remaining contracts. It follows the same
pattern as the whiteboard preview (#69): a local page with sample data, clearly
labelled, with no API or database.

The new `/quiz-preview` route shows the report §5.4 adaptive quiz rules working:

- **Try the quiz:** a six-question quiz on one approved pilot topic, Loops,
  with its two approved concept units (iteration and state updates; termination
  and bounds) and two sample questions per concept per level (P0-01 §4). The level
  badge, streak, raw accuracy, weighted score, weak concepts and answer history
  update after every answer, with one sentence saying which rule applied.
- **Report example:** steps through the report's six-answer example one answer
  at a time and ends at raw 3/6 (50%), weighted 6/14 (43%), final level Medium,
  Concept B weak.

## Rules used

`frontend/src/features/quiz-preview/model.ts` is a browser copy of the #34
rules in `backend/agents/heuristics/quiz_difficulty.py`: start at Medium; two in
a row at the current level moves the level; an opposite answer breaks the
streak; only approved, unanswered questions; lower-level fallback first, which
counts at its own level and restarts the streak; wait for the teacher when no
question is left; two wrong on one concept marks it weak; no answers shows "No
answers yet", not 0%; whole percentages for display (P0-04 G). It was checked
against the Python code on 3,000 random quizzes (same questions picked, levels,
streaks, weak concepts and scores in every case).

## Scope and review boundary

- New files only under `frontend/src/features/quiz-preview/`. The one shared
  file changed is `frontend/src/app/App.tsx`: one import, one page title, one
  navigation link and one route, added after the grouping preview lines.
- No backend, schema, API, lock file or dependency change. No live Quiz Agent,
  model call, question generation, saved attempts or sign-in is claimed.
- State lasts only while the page is open. Switching between the two modes
  starts that mode again.
- Sample questions, the six-question length and the quiz copy are preview
  fixtures, not approved content or a teacher-set length (P0-04 C1).
- Full #38 still needs P2-05, the approved API contracts (#10), saved attempts
  (#36) and real questions (#33/#35).

## Try it

From the repository root, run `npm run dev:frontend`, then open **Quiz preview**
in the navigation. No backend or API key is needed.

1. Answer two questions correctly: the level moves from Medium to Hard.
2. Answer two wrong: it moves back down. Answer wrong, right, wrong: the streak
   breaks and the level stays.
3. Get two questions on one concept wrong: it appears under weak concepts.
4. Open **Report example** and step through all six answers.

## Validation

`model.test.ts` (10 tests) covers the report example, P0-04 example 2,
fallbacks, unapproved questions, weak and untested ordering, the zero-answer
display, the step explanations and the sample bank. `QuizPreview.test.tsx`
(3 tests) covers moving up a level, a wrong answer with its feedback, and the
report example from start to reset. The exact command results are recorded in
the PR.
