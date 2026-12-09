"""Grouping experiment: random vs balanced vs strength-based, on simulated classes.

Run from the repository root:

    python experiment/simulate_groups.py              # 500 classes, seed 2026
    python experiment/simulate_groups.py --classes 20 # quick check
    python experiment/simulate_groups.py --save       # also write experiment/results.json

The grouping rules are loaded straight from backend/agents/heuristics/group_formation.py,
so the experiment tests the real rules in the repository. Only the simulated students
and the random baseline are defined here.

Assumptions (the report does not give these exact values, so they are stated here):
  - 30 students per class; 5 topics; 10 questions per topic (report 8.6).
  - Each student is strong, average, weak or inconsistent, chosen with equal chance.
  - Per-topic chance of a correct answer:
      strong        0.75 to 0.95 in every topic
      average       0.50 to 0.75, except one planted weak topic at 0.15 to 0.40
      weak          0.15 to 0.45 in every topic
      inconsistent  0.10 to 0.95, chosen separately for each topic
  - Random grouping shuffles the class, then fills groups with the same sizes the
    other strategies use.
  - One fixed seed, so the same run gives the same numbers every time (report 8.6).
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULES_PATH = HERE.parent / "backend" / "agents" / "heuristics" / "group_formation.py"

TOPICS = ("T1", "T2", "T3", "T4", "T5")
QUESTIONS_PER_TOPIC = 10
CLASS_SIZE = 30
GROUP_SIZES = (3, 4)
LEVELS = ("strong", "average", "weak", "inconsistent")
DEFAULT_CLASSES = 500
DEFAULT_SEED = 2026

# Values printed in report Table 8.2, for side-by-side comparison.
# Each entry: (mean B, sd B, mean complementarity per group, sd, % groups with no complementary pair).
REPORT_TABLE = {
    ("Random", 3): (0.331, 0.077, 5.93, 0.77, 2.6),
    ("Balanced", 3): (0.052, 0.023, 7.33, 0.62, 0.0),
    ("Strength-based", 3): (0.473, 0.070, 4.57, 1.04, 9.1),
    ("Random", 4): (0.278, 0.073, 10.35, 1.27, 1.5),
    ("Balanced", 4): (0.098, 0.018, 11.91, 0.96, 0.1),
    ("Strength-based", 4): (0.415, 0.092, 8.68, 1.66, 7.3),
}


def load_rules():
    """Load backend/agents/heuristics/group_formation.py as a module."""
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location("group_formation", RULES_PATH)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Cannot load grouping rules from {RULES_PATH}")
    module = module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


rules = load_rules()


def topic_rate(level: str, planted_weak: bool, rng: random.Random) -> float:
    """Chance of a correct answer on one topic for a student of this kind."""
    if level == "strong":
        return rng.uniform(0.75, 0.95)
    if level == "average":
        return rng.uniform(0.15, 0.40) if planted_weak else rng.uniform(0.50, 0.75)
    if level == "weak":
        return rng.uniform(0.15, 0.45)
    return rng.uniform(0.10, 0.95)  # inconsistent


def make_class(class_index: int, rng: random.Random):
    """Build one simulated class of learners with their topic results."""
    learners = []
    for i in range(CLASS_SIZE):
        level = rng.choice(LEVELS)
        planted = rng.choice(TOPICS) if level == "average" else None
        results = []
        for topic in TOPICS:
            rate = topic_rate(level, topic == planted, rng)
            correct = sum(1 for _ in range(QUESTIONS_PER_TOPIC) if rng.random() < rate)
            results.append(
                rules.TopicResult(topic_id=topic, correct=correct, attempted=QUESTIONS_PER_TOPIC)
            )
        learners.append(
            rules.LearnerPerformance(
                student_id=f"C{class_index:03d}-S{i:02d}", topic_results=tuple(results)
            )
        )
    return learners


def placed_learner(learner):
    """Same fields the real rules build in _prepare, for the random baseline."""
    return rules.PlacedLearner(
        student_id=learner.student_id,
        overall_score=learner.overall_score,
        total_correct=learner.total_correct,
        total_attempted=learner.total_attempted,
        strong_topics=learner.strong_topics,
        weak_topics=learner.weak_topics,
    )


def random_proposal(learners, max_size: int, rng: random.Random):
    """Shuffle the class, then fill groups with the same sizes as the real rules."""
    shuffled = list(learners)
    rng.shuffle(shuffled)
    placed = [placed_learner(learner) for learner in shuffled]

    count = len(placed)
    group_count = -(-count // max_size)  # same group count as the real rules
    smaller, larger_groups = divmod(count, group_count)
    capacities = [smaller + 1 if i < larger_groups else smaller for i in range(group_count)]

    groups = []
    start = 0
    for number, capacity in enumerate(capacities, start=1):
        groups.append(
            rules.ProposedGroup(group_number=number, members=tuple(placed[start : start + capacity]))
        )
        start += capacity
    return rules.GroupProposal(
        strategy="random",
        status="proposed",
        max_group_size=max_size,
        groups=tuple(groups),
        no_data_student_ids=(),
    )


def check_proposal(proposal, learners) -> None:
    """Every student must be placed exactly once, in a group of allowed size."""
    placed_ids = sorted(sid for group in proposal.groups for sid in group.student_ids)
    expected_ids = sorted(learner.student_id for learner in learners)
    if placed_ids != expected_ids:
        raise AssertionError(f"{proposal.strategy}: students not placed exactly once")
    for group in proposal.groups:
        if group.size > proposal.max_group_size:
            raise AssertionError(f"{proposal.strategy}: group larger than the maximum")


def mean_and_sd(values):
    if len(values) < 2:
        return values[0], 0.0
    return statistics.mean(values), statistics.stdev(values)


def run(classes: int, seed: int):
    rng = random.Random(seed)
    heuristic = rules.GroupFormationHeuristic()
    samples = {}
    for size in GROUP_SIZES:
        for name in ("Random", "Balanced", "Strength-based"):
            samples[(name, size)] = {"B": [], "comp": [], "nopair": []}

    for class_index in range(classes):
        learners = make_class(class_index, rng)
        for size in GROUP_SIZES:
            proposals = {
                "Random": random_proposal(learners, size, rng),
                "Balanced": heuristic.propose_balanced(learners, size),
                "Strength-based": heuristic.propose_strength_based(learners, size),
            }
            for name, proposal in proposals.items():
                check_proposal(proposal, learners)
                groups = proposal.groups
                record = samples[(name, size)]
                record["B"].append(float(proposal.balance_measure))
                record["comp"].append(proposal.total_complementarity / len(groups))
                no_pair = sum(1 for group in groups if group.complementarity_score == 0)
                record["nopair"].append(100.0 * no_pair / len(groups))
    return samples


def summarise(samples):
    rows = []
    for size in GROUP_SIZES:
        random_b = mean_and_sd(samples[("Random", size)]["B"])[0]
        for name in ("Random", "Balanced", "Strength-based"):
            record = samples[(name, size)]
            b_mean, b_sd = mean_and_sd(record["B"])
            c_mean, c_sd = mean_and_sd(record["comp"])
            n_mean, _ = mean_and_sd(record["nopair"])
            report = REPORT_TABLE[(name, size)]
            rows.append(
                {
                    "strategy": name,
                    "group_size": size,
                    "B_mean": round(b_mean, 3),
                    "B_sd": round(b_sd, 3),
                    "B_change_vs_random_percent": round(100.0 * (1 - b_mean / random_b), 1),
                    "complementarity_mean": round(c_mean, 2),
                    "complementarity_sd": round(c_sd, 2),
                    "no_complementary_pair_percent": round(n_mean, 1),
                    "report_B": report[0],
                    "report_complementarity": report[2],
                    "report_no_pair_percent": report[4],
                }
            )
    return rows


def print_table(rows, classes: int, seed: int) -> None:
    print(f"Grouping experiment: {classes} simulated classes of {CLASS_SIZE}, seed {seed}")
    print("B = gap between highest and lowest group average (smaller is more even).")
    print("Complementarity = helpful pairs per group (higher gives more chances to help).\n")
    header = (
        f"{'Strategy':<15} {'Size':>4} {'B mean':>8} {'B sd':>7} {'B vs random':>12} "
        f"{'Compl.':>8} {'Compl. sd':>10} {'No pair %':>10} | {'Report B':>9} {'Report C':>9} {'Report %':>9}"
    )
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row['strategy']:<15} {row['group_size']:>4} {row['B_mean']:>8.3f} {row['B_sd']:>7.3f} "
            f"{row['B_change_vs_random_percent']:>11.1f}% {row['complementarity_mean']:>8.2f} "
            f"{row['complementarity_sd']:>10.2f} {row['no_complementary_pair_percent']:>9.1f}% | "
            f"{row['report_B']:>9.3f} {row['report_complementarity']:>9.2f} {row['report_no_pair_percent']:>8.1f}%"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--classes", type=int, default=DEFAULT_CLASSES, help="number of simulated classes")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="random seed for repeatable results")
    parser.add_argument("--save", action="store_true", help="write experiment/results.json")
    args = parser.parse_args()
    if args.classes < 2:
        parser.error("--classes must be at least 2 (a standard deviation needs two classes)")

    samples = run(args.classes, args.seed)
    rows = summarise(samples)
    print_table(rows, args.classes, args.seed)

    if args.save:
        output = HERE / "results.json"
        output.write_text(
            json.dumps({"classes": args.classes, "seed": args.seed, "rows": rows}, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved {output}")


if __name__ == "__main__":
    main()
