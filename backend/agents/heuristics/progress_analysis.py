"""Progress Agent calculations (issue #39, P5-01: the calculation slice only).

Source rules: report section 5.5 and ``INSYNC_CODEX_CONTEXT.md`` section 6.3.
Approved decisions: ``planning/decisions/P0-05-tutor-progress-recommendation.md``
(B, C, D and E, approved by Anum on 8 November 2026) and P0-08 S4 (9 November
2026: ``unassessed`` is a mastery state).

One analysis covers one learner, one topic and one class (P0-08 S3). The caller
passes that learner's evidence in the order it happened, oldest first.

- Quiz raw accuracy ``Aq = Cq / Nq``. Only completed quizzes count (P0-05 D).
- Concept accuracy ``Tc = Cc / Nc`` over every answer in the topic's completed
  quizzes; the window is the whole topic history (P0-05 D).
- Mastery (P0-05 C1): unassessed when ``Nc = 0``; weak when ``Tc <= 0.50``;
  developing when ``0.50 < Tc < 0.70``; strong when ``Tc >= 0.70``. Compared as
  integers so 0.50 and 0.70 are exact. Fewer than two attempts is marked low
  evidence (P0-05 C, two-attempt minimum).
- Average quiz accuracy is the mean of ``Aq`` over completed quizzes with
  answers. It is not the pooled grouping score of section 5.7.
- Trend (P0-05 D, whole-quiz accuracy as confirmed for #39 on 7 December 2026):
  ``Aq`` of the latest quiz minus ``Aq`` of the previous one. For a concept,
  only quizzes with at least one answer on that concept are compared. A change
  of +0.10 or more is improving, -0.10 or less is declining, anything smaller is
  stable. With fewer than two quizzes there is no trend.
- Quiz warning (P0-05 B1 variant): two wrong answers on a concept in one quiz
  set a warning. It does not change mastery. It is resolved when a later quiz
  has no wrong answers on that concept.
- Recurring mistake (P0-05 E1): the same mistake type appears in at least three
  of the five most recent interactions for a concept. An interaction is one
  answered question or one tutoring exchange, and a type counts once per
  interaction. Types must come from the concept's approved list.
- Decline after support (P0-05 I row 1, threshold as recorded on 8 November
  2026): the two latest comparable quizzes for a concept both came after the
  latest tutoring or teacher action on it, and each is at least 0.10 below the
  quiz before it.

Nothing here calls a model, reads or writes the database, or creates a
recommendation; recommendations belong to the Teacher Assistant Agent
(``teacher_recommendations.py``, issue #40).
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Iterable, Literal, Mapping

from .quiz_difficulty import WEAK_AFTER_WRONG

Mastery = Literal["unassessed", "weak", "developing", "strong"]
TrendDirection = Literal["improving", "stable", "declining"]
InteractionKind = Literal["quiz_answer", "tutoring"]

INTERACTION_KINDS: tuple[InteractionKind, ...] = ("quiz_answer", "tutoring")
TREND_STEP = Fraction(1, 10)
MIN_ATTEMPTS = 2
RECENT_INTERACTIONS = 5
RECURRING_AT_LEAST = 3


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class QuizAnswer:
    """One answered question inside a quiz."""

    question_id: str
    concept_id: str
    correct: bool

    def __post_init__(self) -> None:
        _require_text(self.question_id, "question_id")
        _require_text(self.concept_id, "concept_id")
        if not isinstance(self.correct, bool):
            raise TypeError("correct must be a bool")


@dataclass(frozen=True)
class QuizRecord:
    """One quiz attempt by the learner on this topic and class."""

    quiz_id: str
    completed: bool
    answers: tuple[QuizAnswer, ...]

    def __post_init__(self) -> None:
        _require_text(self.quiz_id, "quiz_id")
        if not isinstance(self.completed, bool):
            raise TypeError("completed must be a bool")
        seen: set[str] = set()
        for answer in self.answers:
            if not isinstance(answer, QuizAnswer):
                raise TypeError("answers must contain QuizAnswer items")
            if answer.question_id in seen:
                raise ValueError(
                    f"question {answer.question_id!r} answered twice in "
                    f"quiz {self.quiz_id!r}"
                )
            seen.add(answer.question_id)

    @property
    def accuracy(self) -> Fraction | None:
        if not self.answers:
            return None
        return Fraction(sum(a.correct for a in self.answers), len(self.answers))

    def answers_on(self, concept_id: str) -> tuple[QuizAnswer, ...]:
        return tuple(a for a in self.answers if a.concept_id == concept_id)

    def flagged(self, concept_id: str) -> bool:
        wrong = sum(1 for a in self.answers_on(concept_id) if not a.correct)
        return wrong >= WEAK_AFTER_WRONG


@dataclass(frozen=True)
class Interaction:
    """One answered question or one tutoring exchange on a concept."""

    interaction_id: str
    concept_id: str
    kind: InteractionKind
    mistake_types: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        _require_text(self.interaction_id, "interaction_id")
        _require_text(self.concept_id, "concept_id")
        if self.kind not in INTERACTION_KINDS:
            raise ValueError(f"kind must be one of {INTERACTION_KINDS}")
        if not isinstance(self.mistake_types, frozenset):
            raise TypeError("mistake_types must be a frozenset")
        for mistake in self.mistake_types:
            _require_text(mistake, "mistake type")


@dataclass(frozen=True)
class SupportEvent:
    """A tutoring or teacher action on a concept, placed between quizzes.

    ``after_quiz_id`` is the last completed quiz before the action, or None when
    the action came before every quiz.
    """

    concept_id: str
    after_quiz_id: str | None

    def __post_init__(self) -> None:
        _require_text(self.concept_id, "concept_id")
        if self.after_quiz_id is not None:
            _require_text(self.after_quiz_id, "after_quiz_id")


@dataclass(frozen=True)
class Trend:
    latest_quiz_id: str
    previous_quiz_id: str
    change: Fraction
    direction: TrendDirection


@dataclass(frozen=True)
class RecurringMistake:
    concept_id: str
    mistake_type: str
    occurrences: int
    latest_interaction_id: str
    evidence: tuple[str, ...]


@dataclass(frozen=True)
class ConceptProgress:
    concept_id: str
    correct: int
    attempted: int
    accuracy: Fraction | None
    mastery: Mastery
    low_evidence: bool
    trend: Trend | None
    quiz_warning: bool
    warning_quiz_id: str | None
    recurring_mistakes: tuple[RecurringMistake, ...]
    recent_interaction_ids: tuple[str, ...]
    recent_tutoring_ids: tuple[str, ...]
    declining_after_support: bool
    decline_evidence: tuple[str, ...]
    quiz_evidence: tuple[str, ...]


@dataclass(frozen=True)
class TopicProgress:
    topic_id: str
    completed_quizzes: int
    average_accuracy: Fraction | None
    latest_accuracy: Fraction | None
    trend: Trend | None
    concepts: tuple[ConceptProgress, ...]

    def concept(self, concept_id: str) -> ConceptProgress:
        for item in self.concepts:
            if item.concept_id == concept_id:
                return item
        raise KeyError(concept_id)


def classify(correct: int, attempted: int) -> Mastery:
    """P0-05 C1 partition, compared as integers."""
    if attempted < 0 or correct < 0 or correct > attempted:
        raise ValueError("need 0 <= correct <= attempted")
    if attempted == 0:
        return "unassessed"
    if 2 * correct <= attempted:
        return "weak"
    if 10 * correct >= 7 * attempted:
        return "strong"
    return "developing"


def trend_direction(change: Fraction) -> TrendDirection:
    if change >= TREND_STEP:
        return "improving"
    if change <= -TREND_STEP:
        return "declining"
    return "stable"


def _trend(quizzes: list[QuizRecord]) -> Trend | None:
    if len(quizzes) < 2:
        return None
    previous, latest = quizzes[-2], quizzes[-1]
    change = latest.accuracy - previous.accuracy  # type: ignore[operator]
    return Trend(
        latest_quiz_id=latest.quiz_id,
        previous_quiz_id=previous.quiz_id,
        change=change,
        direction=trend_direction(change),
    )


def _dedupe(items: Iterable, key: str, label: str) -> list:
    """Drop exact replays; reject a reused id with different content."""
    kept: dict[str, object] = {}
    order: list = []
    for item in items:
        ident = getattr(item, key)
        if ident in kept:
            if kept[ident] != item:
                raise ValueError(f"{label} {ident!r} appears with different content")
            continue
        kept[ident] = item
        order.append(item)
    return order


class ProgressAnalysis:
    """Pure calculations used by the Progress Agent."""

    def analyse(
        self,
        topic_id: str,
        concept_ids: Iterable[str],
        quizzes: Iterable[QuizRecord],
        interactions: Iterable[Interaction] = (),
        support_events: Iterable[SupportEvent] = (),
        taxonomy: Mapping[str, Iterable[str]] | None = None,
    ) -> TopicProgress:
        _require_text(topic_id, "topic_id")
        concepts = list(dict.fromkeys(concept_ids))
        for concept_id in concepts:
            _require_text(concept_id, "concept_id")

        all_quizzes = _dedupe(quizzes, "quiz_id", "quiz")
        for quiz in all_quizzes:
            if not isinstance(quiz, QuizRecord):
                raise TypeError("quizzes must contain QuizRecord items")
        completed = [q for q in all_quizzes if q.completed]
        with_answers = [q for q in completed if q.answers]
        order = {quiz.quiz_id: index for index, quiz in enumerate(completed)}

        events = _dedupe(interactions, "interaction_id", "interaction")
        for event in events:
            if not isinstance(event, Interaction):
                raise TypeError("interactions must contain Interaction items")
        approved = {
            concept: frozenset(types) for concept, types in (taxonomy or {}).items()
        }
        for event in events:
            unknown = event.mistake_types - approved.get(event.concept_id, frozenset())
            if unknown:
                raise ValueError(
                    f"mistake types {sorted(unknown)} are not in the approved list "
                    f"for concept {event.concept_id!r}"
                )

        supports = list(support_events)
        for support in supports:
            if not isinstance(support, SupportEvent):
                raise TypeError("support_events must contain SupportEvent items")
            if support.after_quiz_id is not None and support.after_quiz_id not in order:
                raise ValueError(
                    f"support event refers to unknown completed quiz "
                    f"{support.after_quiz_id!r}"
                )

        known = set(concepts)
        for quiz in completed:
            for answer in quiz.answers:
                if answer.concept_id not in known:
                    raise ValueError(f"answer on unknown concept {answer.concept_id!r}")
        for event in events:
            if event.concept_id not in known:
                raise ValueError(f"interaction on unknown concept {event.concept_id!r}")

        average = None
        if with_answers:
            total = sum((q.accuracy for q in with_answers), Fraction(0))
            average = total / len(with_answers)

        return TopicProgress(
            topic_id=topic_id,
            completed_quizzes=len(completed),
            average_accuracy=average,
            latest_accuracy=with_answers[-1].accuracy if with_answers else None,
            trend=_trend(with_answers),
            concepts=tuple(
                self._concept(c, completed, events, supports, order) for c in concepts
            ),
        )

    def _concept(
        self,
        concept_id: str,
        completed: list[QuizRecord],
        events: list[Interaction],
        supports: list[SupportEvent],
        order: Mapping[str, int],
    ) -> ConceptProgress:
        comparable = [q for q in completed if q.answers_on(concept_id)]
        answers = [a for q in comparable for a in q.answers_on(concept_id)]
        correct = sum(1 for a in answers if a.correct)
        attempted = len(answers)

        warning_quiz: str | None = None
        for quiz in comparable:
            if quiz.flagged(concept_id):
                warning_quiz = quiz.quiz_id
            elif warning_quiz is not None and all(
                a.correct for a in quiz.answers_on(concept_id)
            ):
                warning_quiz = None

        recent = [e for e in events if e.concept_id == concept_id][
            -RECENT_INTERACTIONS:
        ]
        recurring = []
        for mistake in sorted({m for e in recent for m in e.mistake_types}):
            hits = [e.interaction_id for e in recent if mistake in e.mistake_types]
            if len(hits) >= RECURRING_AT_LEAST:
                recurring.append(
                    RecurringMistake(
                        concept_id=concept_id,
                        mistake_type=mistake,
                        occurrences=len(hits),
                        latest_interaction_id=hits[-1],
                        evidence=tuple(hits),
                    )
                )

        declining, decline_evidence = False, ()
        concept_supports = [s for s in supports if s.concept_id == concept_id]
        if concept_supports and len(comparable) >= 3:
            latest_support = max(
                -1 if s.after_quiz_id is None else order[s.after_quiz_id]
                for s in concept_supports
            )
            first, middle, last = comparable[-3:]
            after = order[middle.quiz_id] > latest_support
            drops = (
                trend_direction(middle.accuracy - first.accuracy) == "declining"
                and trend_direction(last.accuracy - middle.accuracy) == "declining"
            )
            if after and drops:
                declining = True
                decline_evidence = (first.quiz_id, middle.quiz_id, last.quiz_id)

        return ConceptProgress(
            concept_id=concept_id,
            correct=correct,
            attempted=attempted,
            accuracy=Fraction(correct, attempted) if attempted else None,
            mastery=classify(correct, attempted),
            low_evidence=0 < attempted < MIN_ATTEMPTS,
            trend=_trend(comparable),
            quiz_warning=warning_quiz is not None,
            warning_quiz_id=warning_quiz,
            recurring_mistakes=tuple(recurring),
            recent_interaction_ids=tuple(e.interaction_id for e in recent),
            recent_tutoring_ids=tuple(
                e.interaction_id for e in recent if e.kind == "tutoring"
            ),
            declining_after_support=declining,
            decline_evidence=decline_evidence,
            quiz_evidence=tuple(q.quiz_id for q in comparable),
        )
