# InSync synthetic dataset (Programming Fundamentals pilot)

Status: **draft, unreviewed.** Every file is marked `"review_status": "draft_unreviewed"` or says so in its header. The team has not yet reviewed or approved the content. Nothing here is real learner data, and no result drawn from it is an evaluation result.

Basis: the approved twelve-area syllabus and synthetic fixture counts in `planning/decisions/P0-01-pilot-scope.md` (section 4 and section 7). The data was written for the team to review and edit. It is not a copy of any course.

## What is here

| Folder or file | Contents | Count | Approved count (P0-01) |
|---|---|---|---|
| `concepts.json` | 12 areas, 24 concept units, mistake types per concept | 24 concept units | 24 |
| `questions/` | Question bank, one file per area. Each question has 4 options, an answer, an explanation, a level and a mistake type | 144 (48 easy, 48 medium, 48 hard) | 144 reviewed candidates |
| `materials/` | Course notes, one per area, each with a common-mistakes section | 12 in-scope notes, about 4,050 words | 12 source materials |
| `materials/MAT-B01_...md` | Note from another class, used only for retrieval-isolation checks | 1 | 1 foreign-class material |
| `learners/classes_and_students.json` | 2 synthetic teachers, 2 classes, 12 students (6 per class), 14 load-test sessions | — | 2 / 2 / 12 / 14 |
| `learners/evidence_scenarios.json` | Progress scenarios with expected mastery and trend, including the 50%, 51%, 69% and 70% boundaries | 10 | 7 types, plus boundaries |
| `discussion/discussion_problems.json` | One problem per area, with a teacher-only reference solution and three hints | 12 | 12 |
| `evaluation/retrieval_eval.json` | Retrieval questions with expected source, plus isolation checks | 37 in-scope, 4 isolation | Not fixed in P0-01 |
| `evaluation/misconception_eval.json` | Student answers labelled with a misconception, or with none | 24 (12 positive, 12 negative) | Eval set needed before use (P0-05) |
| `evaluation/coordination_scenarios.json` | Paired prior-evidence and cold-start tasks, two per area | 24 | 24 |
| `evaluation/out_of_scope_and_failure_eval.json` | Out-of-scope and unsafe requests; failure scenarios | 20 and 8 | Failure list from P0-01 section 4 |
| `validate_dataset.py` | Checks the files against the approved counts and rules | 31 checks | — |

## How to check it

From this folder, run:

```
python validate_dataset.py
```

The script uses only the standard library. Exit code 0 means every check passed. The current run passes all 31 checks. What it confirms:

- All counts match the approved numbers above.
- Every question has four options, a valid answer and a mistake type that belongs to its concept.
- Correct answers are spread evenly across the four option positions (36 each).
- Every discussion hint stops before the phrase it must not reveal.
- The evidence scenarios' expected mastery and trend labels match the P0-05 rules, recomputed by the script.

## What the checks do not confirm

- **The content is correct.** The script checks structure and counts, not whether each answer is right or each explanation is accurate. A person needs to read every question and check its answer.
- **The data is enough for the study.** The counts meet the approved fixture plan. Whether the sample sizes give useful evidence is a question for the evaluation design, not something these files show.
- **The labels are right.** The misconception labels and the expected progress results were written by hand. The team should confirm them.
- **Nothing here is measured.** The 500-class grouping simulation in the report is not included. Its code should be written and committed separately, with a fixed seed.

## Rules for this data

- Synthetic only. Do not add real student names, emails or records. Real participants need a separate consent protocol (P0-01, #8 and #57).
- Keep the foreign-class note (`MAT-B01`) out of any Class A retrieval result.
- Do not show `teacher_reference_solution` or any `must_not_reveal` phrase to students.
- Do not use these files to train or fine-tune a model (P0-01 section 3).
- Nothing in this folder is committed yet.
