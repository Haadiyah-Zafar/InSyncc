# Issue #42: progress and recommendation preview

Prepared on 7 December 2026 (Asia/Karachi), branch `feat/42-progress-preview`,
based on `main` at `9842416` (after #97). Open after the #39/#40 rules PR
(`docs/issue-39-40-progress-rules.md`) is merged.

## What this adds

A `/progress-preview` page, in the same way as the whiteboard (#69), grouping
(#48) and quiz (#38) previews: labelled sample data, no API, nothing saved.
#42 stays open; the real dashboards need #39, #40 and the progress APIs.

- Six sample learners on the Loops topic (two concept units from P0-01 §4),
  each with a short history of quizzes, tutoring and one teacher action. The
  history can be stepped through from the start.
- **Progress Agent analysis:** completed quizzes, average quiz accuracy (kept
  apart from the pooled grouping score), latest accuracy, topic trend, and one
  card per concept with its state, exact accuracy, trend, low-evidence marker,
  quiz warning, recurring mistakes and tutoring count.
- **Teacher recommendations:** rule, who acts, priority and evidence, highest
  priority first. Approve and Dismiss only change the page; the approved text
  says routing is not part of the preview.
- **Across the sample class:** weak learners per concept and the row 7
  class-level recommendation.
- **How the rules work:** the P0-05 I table.

The samples cover every row: Ali (improving, Bounds exactly 0.50 is weak),
Hina (rules 1 and 2 together), Bilal (rule 5), Zara (the P0-05 B
conflicting-signal case: strong with a warning), Daniyal (rule 3), Sara (low
evidence and unassessed), and rule 7 for Bounds (Ali, Daniyal, Hina).

## Rules

`frontend/src/features/progress-preview/model.ts` is a browser copy of
`backend/agents/heuristics/progress_analysis.py` and
`teacher_recommendations.py`, with exact fractions. It was compared with the
Python code on 3000 random cases (1–4 learners each, all seven rows present):
every analysis field and recommendation matched.

Mistake types are labelled samples, not a teacher-approved list (P0-05 E).
Rows 1 and 7 are labelled "threshold as recorded 8 Nov 2026".

## Shared files

- `frontend/src/app/App.tsx`: one import, one title, one menu link and one
  route, next to the other previews.
- `frontend/src/app/App.test.tsx`: "Progress preview" added to the existing
  check that every preview stays reachable from the menu.

The menu has one more link. At 1280 px the header height is unchanged; at
narrower widths the links wrap as before.

## Checks

```bash
npm ci
npm run check
npm run typecheck:frontend
npm run test:frontend
npm run build:frontend
git diff --check
```

Also checked in a browser at 1280 px and 390 px: no horizontal overflow, no
console errors, all six learners, Approve / Dismiss, and stepping the history.
