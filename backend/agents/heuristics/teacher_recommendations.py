"""Teacher Assistant recommendation rules (issue #40, P5-02: the rules slice only).

Source: report section 5.6 (table 5.1) and ``INSYNC_CODEX_CONTEXT.md`` section
6.4. Approved decisions: ``planning/decisions/P0-05-tutor-progress-recommendation.md``
Decision I (table, executors, precedence), B (a quiz warning alone never makes a
recommendation), C (no recommendation from fewer than two attempts) and K
(pending, approved or dismissed; a dismissed recommendation does not come back
for the same evidence), approved on 8 November 2026. Rows 1 and 7 use the
thresholds recorded in Decision I on 8 November 2026.

Rows, checked in order for each concept:

1. Decline continues after support -> direct teacher attention (teacher, high)
2. Recurring mistake -> targeted tutoring (Tutor Agent, high)
3. Weak -> revise with additional explanation (Tutor Agent, high)
4. Developing -> additional practice (Quiz Agent draft, medium)
5. Three or more tutoring records in the last five interactions ->
   additional explanation or practice (Tutor Agent, medium)
6. Strong with no recurring mistake -> more advanced practice (Quiz Agent
   Hard-level draft, low)
7. Weak for three or more learners in the class -> consider class-level
   revision (Teacher Assistant proposal, low); see ``class_recommendations``.

The first matching row wins; rows 1 and 2 are shown together when both match.
Rows 3, 4, 6 and 7 need at least two attempts on the concept. Every
recommendation starts pending and triggers nothing; storing it and the
teacher's Approve / Dismiss belong to #40, #41 and #43.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Mapping

from .progress_analysis import MIN_ATTEMPTS, ConceptProgress, TopicProgress

Executor = Literal["teacher", "tutor", "quiz", "teacher_assistant"]
Priority = Literal["high", "medium", "low"]
Status = Literal["pending", "approved", "dismissed"]

SEVERAL_LEARNERS = 3
REPEATED_TUTORING = 3


@dataclass(frozen=True)
class Rule:
    row: int
    condition: str
    action: str
    executor: Executor
    priority: Priority


RULES: dict[int, Rule] = {
    1: Rule(
        1,
        "Decline continues after support",
        "Direct teacher attention",
        "teacher",
        "high",
    ),
    2: Rule(
        2,
        "Recurring mistake",
        "Targeted tutoring on the misconception",
        "tutor",
        "high",
    ),
    3: Rule(3, "Weak concept", "Revise with additional explanation", "tutor", "high"),
    4: Rule(4, "Developing concept", "Additional practice", "quiz", "medium"),
    5: Rule(
        5,
        "Repeated tutoring on one concept",
        "Additional explanation or practice",
        "tutor",
        "medium",
    ),
    6: Rule(
        6,
        "Strong concept, no recurring mistake",
        "More advanced practice",
        "quiz",
        "low",
    ),
    7: Rule(
        7,
        "Same weak concept across several learners",
        "Consider class-level revision",
        "teacher_assistant",
        "low",
    ),
}


@dataclass(frozen=True)
class Recommendation:
    row: int
    target: str
    concept_id: str
    action: str
    executor: Executor
    priority: Priority
    evidence: tuple[str, ...]
    status: Status = "pending"

    @property
    def evidence_key(self) -> tuple[int, str, str, tuple[str, ...]]:
        """Same row, target, concept and evidence = the same recommendation."""
        return (self.row, self.target, self.concept_id, tuple(sorted(self.evidence)))


def _make(rule: int, target: str, concept_id: str, evidence: Iterable[str]):
    item = RULES[rule]
    return Recommendation(
        row=item.row,
        target=target,
        concept_id=concept_id,
        action=item.action,
        executor=item.executor,
        priority=item.priority,
        evidence=tuple(evidence),
    )


def matching_rows(concept: ConceptProgress) -> tuple[int, ...]:
    """Rows that apply to one concept, after precedence."""
    enough = concept.attempted >= MIN_ATTEMPTS
    checks = (
        (1, concept.declining_after_support),
        (2, bool(concept.recurring_mistakes)),
        (3, enough and concept.mastery == "weak"),
        (4, enough and concept.mastery == "developing"),
        (5, len(concept.recent_tutoring_ids) >= REPEATED_TUTORING),
        (6, enough and concept.mastery == "strong" and not concept.recurring_mistakes),
    )
    matched = [row for row, ok in checks if ok]
    if not matched:
        return ()
    if matched[0] == 1 and 2 in matched:
        return (1, 2)
    return (matched[0],)


def _evidence(row: int, concept: ConceptProgress) -> tuple[str, ...]:
    if row == 1:
        return concept.decline_evidence
    if row == 2:
        return tuple(
            dict.fromkeys(i for m in concept.recurring_mistakes for i in m.evidence)
        )
    if row == 5:
        return concept.recent_tutoring_ids
    return concept.quiz_evidence


class TeacherRecommendations:
    """Pure rules used by the Teacher Assistant Agent."""

    def for_learner(
        self,
        learner_id: str,
        progress: TopicProgress,
        dismissed: Iterable[tuple] = (),
    ) -> tuple[Recommendation, ...]:
        if not isinstance(progress, TopicProgress):
            raise TypeError("progress must be a TopicProgress")
        skip = set(dismissed)
        result = []
        for concept in progress.concepts:
            for row in matching_rows(concept):
                item = _make(
                    row, learner_id, concept.concept_id, _evidence(row, concept)
                )
                if item.evidence_key not in skip:
                    result.append(item)
        return tuple(result)

    def class_recommendations(
        self,
        class_id: str,
        learners: Mapping[str, TopicProgress],
        dismissed: Iterable[tuple] = (),
    ) -> tuple[Recommendation, ...]:
        """Row 7: a concept weak (with enough evidence) for several learners."""
        weak_by_concept: dict[str, list[str]] = {}
        for learner_id, progress in sorted(learners.items()):
            for concept in progress.concepts:
                if concept.mastery == "weak" and concept.attempted >= MIN_ATTEMPTS:
                    weak_by_concept.setdefault(concept.concept_id, []).append(
                        learner_id
                    )
        skip = set(dismissed)
        result = []
        for concept_id in sorted(weak_by_concept):
            names = weak_by_concept[concept_id]
            if len(names) >= SEVERAL_LEARNERS:
                item = _make(7, class_id, concept_id, names)
                if item.evidence_key not in skip:
                    result.append(item)
        return tuple(result)
