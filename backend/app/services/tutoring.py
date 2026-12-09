"""Deterministic tutoring rules (issue #30; P0-05 F and G).

- **Starting level** (F): from the learner's quiz difficulty (easy 1, medium 2,
  hard 3). A new learner context starts at ``easy``, so level 1 (user
  decision, 9 Dec 2026). The weak-concept override needs concept mastery (#39).
- **Check answers** (user decision: multiple choice, marked exactly). Correct:
  the streak grows; two in a row raise the level by one. Incorrect: the level
  drops by one. Levels are clamped to 1-3; counters reset whenever the level
  changes. Skipping changes nothing (stored as ``check_selected = -1``). An answer is final: repeating it returns
  the same result, a different answer is refused.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import (
    LearnerContext,
    QuizDifficulty,
    TutoringInteraction,
    TutoringSession,
)

SKIPPED = -1  # check_selected for a skipped check question

START_LEVEL = {QuizDifficulty.easy: 1, QuizDifficulty.medium: 2, QuizDifficulty.hard: 3}


class AnswerConflict(RuntimeError):
    """The check question was already answered differently."""


@dataclass(frozen=True)
class CheckResult:
    correct: bool | None  # None when skipped
    selected_option: int | None
    correct_option: int
    level: int
    correct_streak: int


def context_for(
    db: Session, student_id: uuid.UUID, topic_id: uuid.UUID, class_id: uuid.UUID
) -> LearnerContext:
    db.execute(
        insert(LearnerContext)
        .values(student_id=student_id, topic_id=topic_id, class_id=class_id)
        .on_conflict_do_nothing(
            index_elements=[
                LearnerContext.student_id,
                LearnerContext.topic_id,
                LearnerContext.class_id,
            ]
        )
    )
    context = (
        db.query(LearnerContext)
        .filter_by(student_id=student_id, topic_id=topic_id, class_id=class_id)
        .one()
    )
    return context


def start_level(context: LearnerContext) -> int:
    return START_LEVEL[context.quiz_difficulty]


def mark_answer(
    db: Session, interaction: TutoringInteraction, selected: int | None
) -> CheckResult:
    """Record the learner's answer (``None`` skips) and apply P0-05 F."""
    session = db.get(
        TutoringSession, interaction.tutoring_session_id, with_for_update=True
    )
    assert session is not None
    if interaction.check_selected is not None:  # already answered or skipped
        previous = (
            None
            if interaction.check_selected == SKIPPED
            else interaction.check_selected
        )
        if previous != selected:
            raise AnswerConflict(str(interaction.interaction_id))
        return CheckResult(
            interaction.check_correct,
            previous,
            interaction.check_answer,
            session.level,
            session.correct_streak,
        )
    if selected is None:
        interaction.check_selected = SKIPPED
        db.commit()
        return CheckResult(
            None, None, interaction.check_answer, session.level, session.correct_streak
        )
    correct = selected == interaction.check_answer
    interaction.check_selected = selected
    interaction.check_correct = correct
    if correct:
        if session.correct_streak + 1 >= 2:
            if session.level < 3:
                session.level += 1
            session.correct_streak = 0  # two in a row: counted (even at level 3)
        else:
            session.correct_streak += 1
    else:
        if session.level > 1:
            session.level -= 1
        session.correct_streak = 0
    context = db.get(LearnerContext, interaction.context_id)
    if context is not None:
        context.explanation_level = session.level
    db.commit()
    return CheckResult(
        correct,
        selected,
        interaction.check_answer,
        session.level,
        session.correct_streak,
    )
