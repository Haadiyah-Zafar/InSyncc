"""Adaptive quiz difficulty, question selection and scoring (issue #34, P4-02).

Source rules: report section 5.4 and ``INSYNC_CODEX_CONTEXT.md`` section 6.2.
Approved edge cases: ``planning/decisions/P0-04-quiz-lifecycle.md`` section 12.

- Levels are easy, medium and hard with weights 1, 2 and 3. A learner with no
  quiz history starts at medium; a returning learner starts at their stored
  level (report 5.4).
- Two consecutive correct answers at the current level raise it by one, up to
  hard. Two consecutive incorrect answers at the current level lower it by one,
  down to easy. An opposite answer breaks the streak; a level change resets it
  (report 5.4, P0-04 example 2).
- Only approved questions not yet answered in this attempt can be selected
  (P0-04 B1: the caller passes the approved version of each question).
- At a level, weak concepts come first, then untested concepts, then the rest;
  remaining ties use question_id (#34 choice). Weak means flagged in this quiz
  or listed as weak in the learner's record; untested means neither answered in
  this attempt nor listed as previously tested.
- When the current level has no question, the nearest approved level is used,
  the lower level first (P0-04 A2; order chosen for #34). The answer counts at
  the level served (P0-04 E1): it does not count towards the current level and
  it breaks the current-level streak (#34 choice). When no approved question is
  left at any level, selection returns None and the attempt waits for the
  teacher (P0-04 A1).
- Two incorrect answers on one concept in one quiz mark it weak, and it stays
  weak for the rest of the quiz (report 5.4).
- Raw accuracy = correct / attempted; weighted score = weights of correct
  answers / weights of all attempted answers. With no answers both are None
  ("no answers yet", P0-04 G), never 0.

Nothing here generates questions, calls a model or stores anything; storing
attempts belongs to #36 and question generation to #35.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Iterable, Literal

Level = Literal["easy", "medium", "hard"]

LEVELS: tuple[Level, ...] = ("easy", "medium", "hard")
WEIGHTS: dict[str, int] = {"easy": 1, "medium": 2, "hard": 3}
STARTING_LEVEL: Level = "medium"
WEAK_AFTER_WRONG = 2
STREAK_TO_CHANGE = 2


def _require_level(value: object, name: str) -> Level:
    if value not in LEVELS:
        raise ValueError(f"{name} must be one of {LEVELS}")
    return value  # type: ignore[return-value]


def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


# Fallback order when a level has no question: lower level first (#34 choice).
FALLBACK_ORDER: dict[str, tuple[Level, ...]] = {
    "easy": ("easy", "medium", "hard"),
    "medium": ("medium", "easy", "hard"),
    "hard": ("hard", "medium", "easy"),
}


@dataclass(frozen=True)
class Question:
    """One question version as the selector sees it."""

    question_id: str
    concept_id: str
    difficulty: Level
    approved: bool

    def __post_init__(self) -> None:
        _require_text(self.question_id, "question_id")
        _require_text(self.concept_id, "concept_id")
        _require_level(self.difficulty, "difficulty")
        if not isinstance(self.approved, bool):
            raise TypeError("approved must be a bool")

    @property
    def weight(self) -> int:
        return WEIGHTS[self.difficulty]


@dataclass(frozen=True)
class Answer:
    question_id: str
    concept_id: str
    served_level: Level
    current_level: Level
    correct: bool

    @property
    def weight(self) -> int:
        return WEIGHTS[self.served_level]

    @property
    def was_fallback(self) -> bool:
        return self.served_level != self.current_level


@dataclass(frozen=True)
class QuizState:
    """Immutable state of one attempt; every update returns a new state."""

    current_level: Level
    answers: tuple[Answer, ...] = ()
    streak_correct: bool | None = None
    streak_count: int = 0

    @property
    def answered_question_ids(self) -> frozenset[str]:
        return frozenset(answer.question_id for answer in self.answers)

    @property
    def weak_concepts(self) -> frozenset[str]:
        """Concepts answered incorrectly at least twice in this quiz."""
        wrong: dict[str, int] = {}
        for answer in self.answers:
            if not answer.correct:
                wrong[answer.concept_id] = wrong.get(answer.concept_id, 0) + 1
        return frozenset(c for c, count in wrong.items() if count >= WEAK_AFTER_WRONG)


@dataclass(frozen=True)
class Selection:
    question: Question
    is_fallback: bool


@dataclass(frozen=True)
class QuizResult:
    attempted: int
    correct: int
    raw_accuracy: Fraction | None
    weighted_score: Fraction | None
    final_level: Level
    weak_concepts: frozenset[str]


class DifficultyHeuristic:
    """Pure rules used by the Quiz Agent during one attempt."""

    def start(self, stored_level: Level | None = None) -> QuizState:
        """Medium for a learner with no history, else their stored level."""
        if stored_level is None:
            return QuizState(current_level=STARTING_LEVEL)
        return QuizState(current_level=_require_level(stored_level, "stored_level"))

    def select_next(
        self,
        state: QuizState,
        bank: Iterable[Question],
        prior_weak_concepts: Iterable[str] = (),
        prior_tested_concepts: Iterable[str] = (),
    ) -> Selection | None:
        """The next question, or None when the attempt must wait for the teacher."""
        questions = list(bank)
        for question in questions:
            if not isinstance(question, Question):
                raise TypeError("bank must contain Question items")

        answered = state.answered_question_ids
        available = [
            q for q in questions if q.approved and q.question_id not in answered
        ]
        weak = state.weak_concepts | frozenset(prior_weak_concepts)
        tested = frozenset(prior_tested_concepts) | frozenset(
            answer.concept_id for answer in state.answers
        )

        def priority(question: Question) -> tuple[int, str]:
            if question.concept_id in weak:
                rank = 0
            elif question.concept_id not in tested:
                rank = 1
            else:
                rank = 2
            return rank, question.question_id

        for level in FALLBACK_ORDER[state.current_level]:
            at_level = [q for q in available if q.difficulty == level]
            if at_level:
                chosen = min(at_level, key=priority)
                return Selection(
                    question=chosen, is_fallback=level != state.current_level
                )
        return None

    def record_answer(
        self, state: QuizState, question: Question, correct: bool
    ) -> QuizState:
        """Record one answer and apply the streak rules."""
        if not isinstance(question, Question):
            raise TypeError("question must be a Question")
        if not isinstance(correct, bool):
            raise TypeError("correct must be a bool")
        if not question.approved:
            raise ValueError("an unapproved question cannot be answered")
        if question.question_id in state.answered_question_ids:
            raise ValueError(f"question {question.question_id!r} already answered")

        answer = Answer(
            question_id=question.question_id,
            concept_id=question.concept_id,
            served_level=question.difficulty,
            current_level=state.current_level,
            correct=correct,
        )
        answers = state.answers + (answer,)

        if answer.was_fallback:
            # P0-04 E1: counts at the level served, not the current level, and
            # breaks the current-level streak (#34 choice).
            return replace(state, answers=answers, streak_correct=None, streak_count=0)

        if state.streak_correct is correct:
            count = state.streak_count + 1
        else:
            count = 1

        level = state.current_level
        if count >= STREAK_TO_CHANGE:
            index = LEVELS.index(level)
            new_index = min(index + 1, 2) if correct else max(index - 1, 0)
            if new_index != index:
                return QuizState(
                    current_level=LEVELS[new_index],
                    answers=answers,
                    streak_correct=None,
                    streak_count=0,
                )
        return QuizState(
            current_level=level,
            answers=answers,
            streak_correct=correct,
            streak_count=count,
        )

    def results(self, state: QuizState) -> QuizResult:
        attempted = len(state.answers)
        correct = sum(1 for answer in state.answers if answer.correct)
        if attempted == 0:
            raw: Fraction | None = None
            weighted: Fraction | None = None
        else:
            raw = Fraction(correct, attempted)
            weighted = Fraction(
                sum(answer.weight for answer in state.answers if answer.correct),
                sum(answer.weight for answer in state.answers),
            )
        return QuizResult(
            attempted=attempted,
            correct=correct,
            raw_accuracy=raw,
            weighted_score=weighted,
            final_level=state.current_level,
            weak_concepts=state.weak_concepts,
        )
