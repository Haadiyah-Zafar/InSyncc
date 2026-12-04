# Group formation preview

Related to #48 (P6-04) and built on #45/#46 (P6-01/02, merged in PRs #84 and
#85). This is a local demo page with sample data, like the whiteboard preview
(#69). It does not close #48 and approves no contract.

The `/grouping-preview` page shows the Teacher Assistant Agent's group
proposals:

- Choose a sample class, a maximum group size (2–5) and a strategy (balanced or
  strength-based).
- Each group card shows its members, their overall score, their strong (≥ 0.70)
  and weak (≤ 0.50) topics, the group average and its complementarity.
- The summary shows the number of groups and their sizes, the balance measure
  B (smaller means more even groups) and the total complementarity.
- Students with no answers are listed for the teacher to place (P0-06 C1), and
  a group of one would be flagged (P0-06 B1).
- The status is always "Proposed": nothing is saved, approved or activated.

## Sample classes

- **Report example:** the report §5.7 worked example (0.90, 0.82, 0.75, 0.60,
  0.48, 0.40; size three) gives the report's groups, averages 0.66 and about
  0.66, and B = 1/300.
- **Programming Fundamentals section:** 11 invented students over four topics.
  One student has no Functions answers and one has no answers at all. At size
  three, balanced gives B ≈ 0.032 with complementarity 3, and strength-based
  gives complementarity 14 with B ≈ 0.167, so each strategy's goal is visible.

## Rules used

`frontend/src/features/grouping-preview/model.ts` is a browser copy of
`backend/agents/heuristics/group_formation.py` (no API exists yet). It uses
exact fractions like the Python code. It matched the Python results exactly
(groups, students left for the teacher, B and complementarity) on 3,000 random
classes, and `model.test.ts` repeats the Python results for every size and
strategy of the sample class. If the Python rules change, this copy and its
test must change too.

## Scope

- New files only under `frontend/src/features/grouping-preview/`, plus four
  lines in `frontend/src/app/App.tsx` (import, page title, menu link, route).
- No backend, schema, API, dependency or lock file change.
- Teacher editing, approval, saving and activation belong to #47/#48 and are
  not part of this preview.

## Try it

Run `npm run dev:frontend` from the repository root and open **Grouping
preview** in the menu. No backend or API key is needed.
