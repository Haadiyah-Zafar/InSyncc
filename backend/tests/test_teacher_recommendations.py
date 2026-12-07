"""Tests for the issue #40 recommendation rules (P0-05 I, B, C and K)."""

import pytest
from agents.heuristics.progress_analysis import (
    Interaction,
    ProgressAnalysis,
    QuizAnswer,
    QuizRecord,
    SupportEvent,
)
from agents.heuristics.teacher_recommendations import (
    RULES,
    TeacherRecommendations,
    matching_rows,
)

P = ProgressAnalysis()
T = TeacherRecommendations()
TAXONOMY = {"loops": {"off_by_one", "wrong_update"}}


def quiz(quiz_id, right, wrong, concept="loops"):
    answers = [QuizAnswer(f"{quiz_id}-r{n}", concept, True) for n in range(right)]
    answers += [QuizAnswer(f"{quiz_id}-w{n}", concept, False) for n in range(wrong)]
    return QuizRecord(quiz_id, True, tuple(answers))


def progress(quizzes=(), interactions=(), supports=()):
    return P.analyse("t", ["loops"], quizzes, interactions, supports, TAXONOMY)


def rows_for(**kwargs):
    return matching_rows(progress(**kwargs).concept("loops"))


def mistakes(kind="quiz_answer", count=3, mistake="off_by_one"):
    return [
        Interaction(f"i{n}", "loops", kind, frozenset({mistake})) for n in range(count)
    ]


def test_rule_table_matches_p0_05_i():
    expected = {
        1: ("teacher", "high"),
        2: ("tutor", "high"),
        3: ("tutor", "high"),
        4: ("quiz", "medium"),
        5: ("tutor", "medium"),
        6: ("quiz", "low"),
        7: ("teacher_assistant", "low"),
    }
    assert {row: (r.executor, r.priority) for row, r in RULES.items()} == expected


@pytest.mark.parametrize(
    "right, wrong, row",
    [(5, 5, 3), (51, 49, 4), (9, 4, 4), (7, 3, 6), (1, 1, 3)],
)
def test_state_rows(right, wrong, row):
    assert rows_for(quizzes=[quiz("q1", right, wrong)]) == (row,)


def test_fewer_than_two_attempts_gives_no_state_recommendation():
    assert rows_for(quizzes=[quiz("q1", 0, 1)]) == ()
    assert rows_for(quizzes=[quiz("q1", 1, 0)]) == ()
    assert rows_for() == ()


def test_quiz_warning_alone_makes_no_recommendation():
    # P0-05 B: 7/10 strong with a warning from the latest quiz -> only row 6.
    result = progress(quizzes=[quiz("q1", 5, 0), quiz("q2", 2, 3)])
    assert result.concept("loops").quiz_warning
    assert matching_rows(result.concept("loops")) == (6,)


def test_recurring_mistake_wins_over_state():
    assert rows_for(quizzes=[quiz("q1", 2, 8)], interactions=mistakes()) == (2,)
    assert rows_for(quizzes=[quiz("q1", 9, 1)], interactions=mistakes()) == (2,)


def test_rows_one_and_two_are_shown_together():
    quizzes = [quiz("q1", 9, 1), quiz("q2", 7, 3), quiz("q3", 5, 5)]
    supports = [SupportEvent("loops", "q1")]
    both = rows_for(quizzes=quizzes, interactions=mistakes(), supports=supports)
    assert both == (1, 2)
    alone = rows_for(quizzes=quizzes, supports=supports)
    assert alone == (1,)


def test_repeated_tutoring_applies_when_no_earlier_row_matches():
    tutoring = [Interaction(f"t{n}", "loops", "tutoring") for n in range(3)]
    assert rows_for(interactions=tutoring) == (5,)
    # A weak or developing state comes first in the table.
    assert rows_for(quizzes=[quiz("q1", 1, 3)], interactions=tutoring) == (3,)
    # Row 5 comes before row 6, so it wins for a strong concept.
    assert rows_for(quizzes=[quiz("q1", 8, 1)], interactions=tutoring) == (5,)


def test_two_tutoring_records_are_not_repeated_tutoring():
    tutoring = [Interaction(f"t{n}", "loops", "tutoring") for n in range(2)]
    assert rows_for(interactions=tutoring) == ()


def test_recommendation_carries_evidence_and_starts_pending():
    result = T.for_learner("s1", progress(quizzes=[quiz("q1", 1, 3), quiz("q2", 1, 1)]))
    assert len(result) == 1
    item = result[0]
    assert (item.row, item.target, item.concept_id) == (3, "s1", "loops")
    assert item.evidence == ("q1", "q2")
    assert item.status == "pending"
    assert item.action == "Revise with additional explanation"


def test_dismissed_recommendation_does_not_return_for_same_evidence():
    first = T.for_learner("s1", progress(quizzes=[quiz("q1", 1, 3)]))
    dismissed = {first[0].evidence_key}
    assert T.for_learner("s1", progress(quizzes=[quiz("q1", 1, 3)]), dismissed) == ()
    # New evidence after dismissal can create a new recommendation.
    newer = progress(quizzes=[quiz("q1", 1, 3), quiz("q2", 0, 2)])
    again = T.for_learner("s1", newer, dismissed)
    assert len(again) == 1 and again[0].evidence == ("q1", "q2")


def class_member(right, wrong):
    return progress(quizzes=[quiz("q1", right, wrong)])


def test_class_level_revision_needs_three_weak_learners():
    learners = {
        "s1": class_member(1, 3),
        "s2": class_member(2, 2),
        "s3": class_member(0, 2),
        "s4": class_member(4, 0),
    }
    result = T.class_recommendations("class-a", learners)
    assert len(result) == 1
    assert (result[0].row, result[0].target) == (7, "class-a")
    assert result[0].evidence == ("s1", "s2", "s3")
    del learners["s3"]
    assert T.class_recommendations("class-a", learners) == ()


def test_class_level_ignores_low_evidence_weakness():
    learners = {
        "s1": class_member(1, 3),
        "s2": class_member(2, 2),
        "s3": class_member(0, 1),
    }
    assert T.class_recommendations("class-a", learners) == ()


def test_for_learner_rejects_wrong_input():
    with pytest.raises(TypeError):
        T.for_learner("s1", {"loops": 0.4})
