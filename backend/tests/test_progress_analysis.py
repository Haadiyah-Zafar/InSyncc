"""Tests for the issue #39 calculations (report 5.5, P0-05 B, C, D and E)."""

import random
from fractions import Fraction

import pytest
from agents.heuristics.progress_analysis import (
    Interaction,
    ProgressAnalysis,
    QuizAnswer,
    QuizRecord,
    SupportEvent,
    classify,
    trend_direction,
)

P = ProgressAnalysis()
TAXONOMY = {"loops": {"off_by_one", "wrong_update", "infinite_loop"}, "vars": set()}


def quiz(quiz_id, *concept_results, completed=True):
    """concept_results: (concept, correct_count, wrong_count) triples."""
    answers = []
    for concept, right, wrong in concept_results:
        for n in range(right):
            answers.append(QuizAnswer(f"{quiz_id}-{concept}-r{n}", concept, True))
        for n in range(wrong):
            answers.append(QuizAnswer(f"{quiz_id}-{concept}-w{n}", concept, False))
    return QuizRecord(quiz_id, completed, tuple(answers))


def event(ident, kind="quiz_answer", *types, concept="loops"):
    return Interaction(ident, concept, kind, frozenset(types))


def analyse(quizzes, interactions=(), supports=(), concepts=("loops", "vars")):
    return P.analyse("t-loops", concepts, quizzes, interactions, supports, TAXONOMY)


@pytest.mark.parametrize(
    "correct, attempted, expected",
    [
        (0, 0, "unassessed"),
        (5, 10, "weak"),
        (51, 100, "developing"),
        (9, 13, "developing"),
        (7, 10, "strong"),
        (1, 1, "strong"),
        (0, 1, "weak"),
        (69, 100, "developing"),
    ],
)
def test_p0_05_c_worked_examples(correct, attempted, expected):
    assert classify(correct, attempted) == expected


def test_classify_matches_exact_fractions():
    rng = random.Random(39)
    for _ in range(5000):
        attempted = rng.randint(1, 200)
        correct = rng.randint(0, attempted)
        value = Fraction(correct, attempted)
        if value <= Fraction(1, 2):
            expected = "weak"
        elif value >= Fraction(7, 10):
            expected = "strong"
        else:
            expected = "developing"
        assert classify(correct, attempted) == expected


def test_classify_rejects_impossible_counts():
    with pytest.raises(ValueError):
        classify(3, 2)
    with pytest.raises(ValueError):
        classify(-1, 2)


def test_one_attempt_is_low_evidence():
    result = analyse([quiz("q1", ("loops", 1, 0))]).concept("loops")
    assert (result.mastery, result.low_evidence) == ("strong", True)
    two = analyse([quiz("q1", ("loops", 1, 1))]).concept("loops")
    assert (two.mastery, two.low_evidence) == ("weak", False)


def test_no_data_is_unassessed_not_weak():
    result = analyse([quiz("q1", ("loops", 2, 0))])
    vars_ = result.concept("vars")
    assert vars_.mastery == "unassessed"
    assert vars_.accuracy is None and vars_.trend is None
    assert not vars_.low_evidence


def test_no_quizzes_gives_no_numbers():
    result = analyse([])
    assert result.completed_quizzes == 0
    assert result.average_accuracy is None
    assert result.latest_accuracy is None
    assert result.trend is None
    assert all(c.mastery == "unassessed" for c in result.concepts)


@pytest.mark.parametrize(
    "first, second, direction",
    [
        ((5, 5), (6, 4), "improving"),  # +0.10 exactly
        ((6, 4), (5, 5), "declining"),  # -0.10 exactly
        ((50, 50), (59, 41), "stable"),  # +0.09
        ((59, 41), (50, 50), "stable"),  # -0.09
        ((1, 1), (3, 2), "improving"),  # 1/2 -> 3/5, different lengths
        ((3, 1), (3, 1), "stable"),
    ],
)
def test_trend_boundaries_and_quiz_lengths(first, second, direction):
    result = analyse([quiz("q1", ("loops", *first)), quiz("q2", ("loops", *second))])
    assert result.trend.direction == direction
    assert result.concept("loops").trend.direction == direction
    assert result.trend.change == Fraction(second[0], sum(second)) - Fraction(
        first[0], sum(first)
    )


def test_trend_direction_is_exact():
    assert trend_direction(Fraction(1, 10)) == "improving"
    assert trend_direction(Fraction(1, 10) - Fraction(1, 10**9)) == "stable"
    assert trend_direction(Fraction(-1, 10)) == "declining"


def test_first_result_has_no_trend():
    result = analyse([quiz("q1", ("loops", 3, 1))])
    assert result.trend is None
    assert result.latest_accuracy == Fraction(3, 4)


def test_concept_trend_uses_only_quizzes_with_that_concept():
    # q2 has no "vars" answers, so for vars the comparison is q1 -> q3.
    result = analyse(
        [
            quiz("q1", ("loops", 1, 1), ("vars", 1, 1)),
            quiz("q2", ("loops", 4, 0)),
            quiz("q3", ("loops", 0, 2), ("vars", 2, 0)),
        ]
    )
    vars_trend = result.concept("vars").trend
    assert (vars_trend.previous_quiz_id, vars_trend.latest_quiz_id) == ("q1", "q3")
    # Whole-quiz accuracy (confirmed for #39): q1 = 2/4, q3 = 2/4.
    assert vars_trend.change == 0
    assert result.trend.previous_quiz_id == "q2"


def test_average_quiz_accuracy_is_not_pooled_accuracy():
    result = analyse([quiz("q1", ("loops", 1, 1)), quiz("q2", ("loops", 9, 1))])
    assert result.average_accuracy == Fraction(7, 10)  # (1/2 + 9/10) / 2
    assert result.concept("loops").accuracy == Fraction(10, 12)  # pooled


def test_unfinished_quizzes_do_not_count():
    result = analyse(
        [quiz("q1", ("loops", 2, 0)), quiz("q2", ("loops", 0, 5), completed=False)]
    )
    assert result.completed_quizzes == 1
    assert result.concept("loops").attempted == 2


def test_replayed_records_are_counted_once():
    first = quiz("q1", ("loops", 1, 1))
    once = analyse([first])
    twice = analyse([first, first], [event("i1"), event("i1")])
    assert twice.concept("loops").attempted == once.concept("loops").attempted
    assert twice.completed_quizzes == 1
    assert twice.concept("loops").recent_interaction_ids == ("i1",)


def test_reused_id_with_different_content_is_rejected():
    with pytest.raises(ValueError, match="different content"):
        analyse([quiz("q1", ("loops", 1, 0)), quiz("q1", ("loops", 0, 1))])


def test_conflicting_signal_example():
    # P0-05 B: cumulative 7/10 is strong; the latest quiz has two wrong answers.
    result = analyse(
        [quiz("q1", ("loops", 5, 0)), quiz("q2", ("loops", 2, 3))]
    ).concept("loops")
    assert result.accuracy == Fraction(7, 10)
    assert result.mastery == "strong"
    assert result.quiz_warning and result.warning_quiz_id == "q2"


def test_warning_clears_only_after_a_quiz_with_no_wrong_answers():
    flagged = [quiz("q1", ("loops", 0, 2))]
    one_wrong = analyse(flagged + [quiz("q2", ("loops", 3, 1))]).concept("loops")
    assert one_wrong.quiz_warning
    clean = analyse(flagged + [quiz("q2", ("loops", 2, 0))]).concept("loops")
    assert not clean.quiz_warning
    # A quiz without the concept does not clear it.
    other = analyse(flagged + [quiz("q2", ("vars", 2, 0))]).concept("loops")
    assert other.quiz_warning


def test_recurring_mistake_three_of_last_five():
    # P0-05 E example: A, A, A, B, C, A -> last five A, A, B, C, A.
    types = ["off_by_one"] * 3 + ["wrong_update", "infinite_loop", "off_by_one"]
    events = [event(f"i{n}", "quiz_answer", t) for n, t in enumerate(types, 1)]
    found = analyse([], events).concept("loops").recurring_mistakes
    assert len(found) == 1
    assert found[0].mistake_type == "off_by_one"
    assert found[0].occurrences == 3
    assert found[0].latest_interaction_id == "i6"
    assert found[0].evidence == ("i2", "i3", "i6")


def test_two_of_five_is_not_recurring():
    types = [
        "off_by_one",
        "wrong_update",
        "off_by_one",
        "wrong_update",
        "infinite_loop",
    ]
    events = [event(f"i{n}", "quiz_answer", t) for n, t in enumerate(types, 1)]
    assert analyse([], events).concept("loops").recurring_mistakes == ()


def test_repeated_mistake_in_one_interaction_counts_once():
    events = [
        event("i1", "quiz_answer", "off_by_one"),
        event("i2", "tutoring", "off_by_one", "wrong_update"),
        event("i3", "quiz_answer"),
    ]
    assert analyse([], events).concept("loops").recurring_mistakes == ()


def test_tutoring_and_quiz_interactions_both_count():
    events = [
        event("i1", "tutoring", "off_by_one"),
        event("i2", "quiz_answer", "off_by_one"),
        event("i3", "tutoring", "off_by_one"),
    ]
    result = analyse([], events).concept("loops")
    assert result.recurring_mistakes[0].occurrences == 3
    assert result.recent_tutoring_ids == ("i1", "i3")


def test_other_concepts_do_not_enter_the_window():
    events = [event(f"i{n}", "quiz_answer", "off_by_one") for n in range(3)]
    events.insert(1, event("v1", "quiz_answer", concept="vars"))
    result = analyse([], events)
    assert result.concept("loops").recurring_mistakes[0].occurrences == 3
    assert result.concept("vars").recent_interaction_ids == ("v1",)


def test_mistake_types_must_be_in_the_approved_list():
    with pytest.raises(ValueError, match="approved list"):
        analyse([], [event("i1", "quiz_answer", "made_up_type")])


def test_decline_after_support():
    quizzes = [
        quiz("q1", ("loops", 9, 1)),
        quiz("q2", ("loops", 7, 3)),
        quiz("q3", ("loops", 5, 5)),
    ]
    support = [SupportEvent("loops", "q1")]
    result = analyse(quizzes, supports=support).concept("loops")
    assert result.declining_after_support
    assert result.decline_evidence == ("q1", "q2", "q3")


def test_decline_needs_support_before_both_quizzes():
    quizzes = [
        quiz("q1", ("loops", 9, 1)),
        quiz("q2", ("loops", 7, 3)),
        quiz("q3", ("loops", 5, 5)),
    ]
    late = analyse(quizzes, supports=[SupportEvent("loops", "q2")])
    assert not late.concept("loops").declining_after_support
    none = analyse(quizzes)
    assert not none.concept("loops").declining_after_support


def test_decline_needs_two_declines():
    quizzes = [
        quiz("q1", ("loops", 9, 1)),
        quiz("q2", ("loops", 7, 3)),
        quiz("q3", ("loops", 7, 3)),
    ]
    result = analyse(quizzes, supports=[SupportEvent("loops", None)])
    assert not result.concept("loops").declining_after_support


def test_support_must_refer_to_a_completed_quiz():
    with pytest.raises(ValueError, match="unknown completed quiz"):
        analyse([quiz("q1", ("loops", 1, 0))], supports=[SupportEvent("loops", "qx")])


def test_unknown_concepts_are_rejected():
    with pytest.raises(ValueError, match="unknown concept"):
        analyse([quiz("q1", ("arrays", 1, 0))])


def test_duplicate_question_in_one_quiz_is_rejected():
    with pytest.raises(ValueError, match="answered twice"):
        QuizRecord(
            "q1",
            True,
            (QuizAnswer("a", "loops", True), QuizAnswer("a", "loops", False)),
        )
