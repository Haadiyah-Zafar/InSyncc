# Issues #39 and #40: progress calculations and recommendation rules

Prepared on 7 December 2026 (Asia/Karachi), branch `feat/39-progress-rules`,
based on `main` at `9842416` (after #97).

## Scope of this change

This is the deterministic slice of two issues. Both issues stay open.

- **#39 (P5-01), calculations only:** `backend/agents/heuristics/progress_analysis.py`.
  Not included: migrations, LangGraph processing, analysis triggers, progress
  APIs and the optional AI narrative summary (P0-05 A).
- **#40 (P5-02), rules only:** `backend/agents/heuristics/teacher_recommendations.py`.
  Not included: recommendation records, graph logic, group-performance inputs,
  and the Approve / Dismiss storage (#41, #43).

No model call, database, route or shared contract is added or changed.

## Decisions followed

From `planning/decisions/P0-05-tutor-progress-recommendation.md`, approved by
Anum on 8 November 2026, and P0-08 S4 / S10, approved on 9 November 2026.

| Rule                                                                                                        | Source                 | Implementation                                           |
| ----------------------------------------------------------------------------------------------------------- | ---------------------- | -------------------------------------------------------- |
| Mastery: unassessed / weak `<= 0.50` / developing / strong `>= 0.70`                                        | P0-05 C1, P0-08 S4     | `classify`; integer comparisons (`2C <= N`, `10C >= 7N`) |
| Fewer than two attempts is low evidence and gives no state-based recommendation                             | P0-05 C                | `low_evidence`; rows 3, 4, 6 and 7 need two attempts     |
| No data is never weak                                                                                       | Context §6.3           | zero attempts gives `unassessed`, no accuracy, no trend  |
| Only completed quizzes count; the window is the whole topic history                                         | P0-05 D                | `QuizRecord.completed`                                   |
| Average quiz accuracy is the mean of quiz accuracies, not pooled                                            | P0-05 D, report §5.5.2 | `TopicProgress.average_accuracy`                         |
| Trend: latest minus previous comparable quiz, `±0.10`, exact fractions                                      | P0-05 D                | topic trend and per-concept trend                        |
| Quiz warning does not change mastery and never makes a recommendation on its own                            | P0-05 B, Q6            | `quiz_warning`; not used by any row                      |
| Recurring mistake: same type in 3 of the last 5 interactions; one count per interaction; approved list only | P0-05 E1               | `RecurringMistake`; unknown types are rejected           |
| Recommendation table, executors, priorities, precedence                                                     | P0-05 I                | `RULES`, `matching_rows`                                 |
| Pending first; dismissed does not return for the same evidence                                              | P0-05 K                | `status="pending"`, `evidence_key`                       |

## Choices confirmed for this change (7 December 2026)

Confirmed by Aima on 7 December 2026 where P0-05 is unclear:

1. **Concept trend uses whole-quiz accuracy** `Aq` of the two latest completed
   quizzes that include the concept, which is the literal text of Decision D.
2. **Rows 1 and 7 use the thresholds recorded in Decision I** on 8 November 2026
   and are labelled as such: row 1 = the two latest comparable quizzes both come
   after the latest tutoring or teacher action and each falls by at least 0.10;
   row 7 = three or more learners weak (with at least two attempts) on one concept.
3. **Quiz warning only.** Decision B's older example (a second flag produces a
   recommendation) conflicts with the later Q6 answer; Q6 is followed.
4. **Mistake types** are checked against a per-concept list supplied by the
   caller. No teacher-approved list exists yet, so tests use sample types.

Other reading choices, for review:

- A quiz warning clears when a later quiz has no wrong answers on that concept
  (P0-05 B, text under B3). A later quiz with one wrong answer keeps it.
- The two-attempt minimum is applied to the state-based rows (3, 4, 6, 7).
  Rows 2 and 5 already need three interactions.
- "First matching row wins" is applied literally, so row 5 (repeated tutoring)
  shows only when no state row applies, or for a strong concept (row 5 comes
  before row 6).
- Replayed records with the same id and content are counted once; the same id
  with different content is rejected.

## Checks

`backend/tests/test_progress_analysis.py` (40 cases) and
`backend/tests/test_teacher_recommendations.py` (17 cases) cover the P0-05
worked examples: 0/0, 5/10, 51/100, 9/13, 7/10 and 1/1; `±0.10` and `±0.09`
trends and different quiz lengths; the conflicting-signal example; the
three-of-five and two-of-five mistake examples; first and no result; replays;
every row, precedence, the two-attempt minimum, dismissal and row 7. 5000 random
counts are compared with exact fractions.

Commands from the repository root:

```bash
uv sync --project backend --locked
npm run check
npm run test:backend
git diff --check
```

`npm run test:backend` needs Redis for the existing #20 tests
(`sudo service redis-server start`).
