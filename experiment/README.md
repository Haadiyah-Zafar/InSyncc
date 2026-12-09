# Grouping experiment

This folder holds the simulation behind the grouping results in report section 8.6 and slide 5.

## What it tests

Whether the grouping rules in `backend/agents/heuristics/group_formation.py` make study groups more even, and give students more chances to help each other, than random grouping. The students are simulated, because no real student data exists yet. The experiment measures group fairness, not learning.

## How it works

1. Build a simulated class of 30 students. Each student is strong, average, weak or inconsistent, and answers 10 questions in each of 5 topics.
2. Form groups of 3 and of 4 three ways: random, balanced and strength-based. The balanced and strength-based rules are the real code from the backend.
3. Measure the gap between group averages (B, smaller is more even), the number of helpful pairs in each group, and the share of groups with no helpful pair.
4. Repeat for 500 classes and report the averages.

The simulation rules (how strong or weak each kind of student is) are stated at the top of `simulate_groups.py`. The report does not give these exact values, so the numbers here may differ from the report.

## How to run

From the repository root, with Python 3.10 or newer and no extra packages:

```
python experiment/simulate_groups.py
python experiment/simulate_groups.py --classes 20 --save
```

- `--classes` sets the number of simulated classes (default 500).
- `--seed` sets the random seed (default 2026). The same seed gives the same numbers.
- `--save` writes `experiment/results.json`.

The output table also prints the report's values next to the new ones, so you can see the difference.

## Files

- `simulate_groups.py`: the simulation, the random baseline, and the summary table. It loads the real grouping rules from the backend folder and checks that every student is placed exactly once.
- `README.md`: this file.
- `results.json`: created only when you run with `--save`.
