"""Tests for issue #34: adaptive difficulty, selection and scoring (report 5.4)."""

import random
from fractions import Fraction

import pytest
from agents.heuristics.quiz_difficulty import (
    DifficultyHeuristic,
    Question,
)

H = DifficultyHeuristic()


def q(question_id, concept, level, approved=True):
    return Question(
        question_id=question_id, concept_id=concept, difficulty=level, approved=approved
    )


def answer_all(state, steps):
    for question, correct in steps:
        state = H.record_answer(state, question, correct)
    return state


def test_report_six_question_example():
    # Report 5.4: start at medium; A, A correct; B, B wrong at hard; C correct;
    # A wrong. 3/6 raw, 6/14 weighted, final medium, concept B weak.
    state = H.start()
    state = H.record_answer(state, q("q1", "A", "medium"), True)
    state = H.record_answer(state, q("q2", "A", "medium"), True)
    assert state.current_level == "hard"
    state = H.record_answer(state, q("q3", "B", "hard"), False)
    state = H.record_answer(state, q("q4", "B", "hard"), False)
    assert state.current_level == "medium"
    state = H.record_answer(state, q("q5", "C", "medium"), True)
    state = H.record_answer(state, q("q6", "A", "medium"), False)

    result = H.results(state)
    assert result.raw_accuracy == Fraction(3, 6)
    assert result.weighted_score == Fraction(6, 14)
    assert result.final_level == "medium"
    assert result.weak_concepts == {"B"}
    assert (result.attempted, result.correct) == (6, 3)


def test_cold_start_is_medium_and_returning_learner_keeps_stored_level():
    assert H.start().current_level == "medium"
    assert H.start("hard").current_level == "hard"
    assert H.start("easy").current_level == "easy"
    with pytest.raises(ValueError):
        H.start("expert")


def test_opposite_answer_breaks_the_streak():
    # P0-04 example 2: at medium, wrong, right, wrong, wrong -> easy.
    state = H.start()
    state = answer_all(
        state,
        [
            (q("q1", "A", "medium"), False),
            (q("q2", "A", "medium"), True),
            (q("q3", "A", "medium"), False),
        ],
    )
    assert state.current_level == "medium"
    state = H.record_answer(state, q("q4", "A", "medium"), False)
    assert state.current_level == "easy"
    assert state.streak_count == 0


def test_level_change_resets_the_streak():
    # Two correct at medium -> hard; one correct at hard is not enough to move.
    state = answer_all(
        H.start(),
        [(q("q1", "A", "medium"), True), (q("q2", "A", "medium"), True)],
    )
    assert state.current_level == "hard"
    state = H.record_answer(state, q("q3", "A", "hard"), False)
    assert state.current_level == "hard"


@pytest.mark.parametrize(("level", "correct"), [("hard", True), ("easy", False)])
def test_bounds_do_not_move_past_hard_or_easy(level, correct):
    state = H.start(level)
    state = answer_all(state, [(q(f"q{i}", "A", level), correct) for i in range(1, 6)])
    assert state.current_level == level


def test_selection_prefers_weak_then_untested_then_rest_then_id():
    bank = [
        q("q-rest", "tested", "medium"),
        q("q-new-b", "new", "medium"),
        q("q-new-a", "new", "medium"),
        q("q-weak", "weak", "medium"),
    ]
    state = H.start()
    choice = H.select_next(
        state, bank, prior_weak_concepts={"weak"}, prior_tested_concepts={"tested"}
    )
    assert choice.question.question_id == "q-weak"
    assert choice.is_fallback is False

    no_weak = [b for b in bank if b.concept_id != "weak"]
    choice = H.select_next(state, no_weak, prior_tested_concepts={"tested"})
    assert choice.question.question_id == "q-new-a"

    only_tested = [q("q2", "tested", "medium"), q("q1", "tested", "medium")]
    choice = H.select_next(state, only_tested, prior_tested_concepts={"tested"})
    assert choice.question.question_id == "q1"


def test_concept_weak_in_this_quiz_is_preferred_and_stays_weak():
    state = answer_all(
        H.start("easy"),
        [(q("q1", "B", "easy"), False), (q("q2", "B", "easy"), False)],
    )
    assert state.weak_concepts == {"B"}
    bank = [q("q3", "A", "easy"), q("q4", "B", "easy")]
    assert H.select_next(state, bank).question.question_id == "q4"

    state = H.record_answer(state, q("q4", "B", "easy"), True)
    assert H.results(state).weak_concepts == {"B"}


def test_one_wrong_answer_does_not_mark_a_concept_weak():
    state = answer_all(
        H.start(), [(q("q1", "A", "medium"), False), (q("q2", "B", "medium"), False)]
    )
    assert H.results(state).weak_concepts == frozenset()


def test_unapproved_and_answered_questions_are_never_selected():
    state = H.record_answer(H.start(), q("q1", "A", "medium"), True)
    bank = [
        q("q1", "A", "medium"),
        q("q0", "A", "medium", approved=False),
        q("q2", "A", "medium"),
    ]
    assert H.select_next(state, bank).question.question_id == "q2"

    only_bad = [q("q1", "A", "medium"), q("q0", "A", "medium", approved=False)]
    assert H.select_next(state, only_bad) is None

    with pytest.raises(ValueError):
        H.record_answer(state, q("q0", "A", "medium", approved=False), True)
    with pytest.raises(ValueError):
        H.record_answer(state, q("q1", "A", "medium"), False)


@pytest.mark.parametrize(
    ("current", "levels_in_bank", "expected"),
    [
        ("medium", ("easy", "hard"), "easy"),
        ("medium", ("hard",), "hard"),
        ("hard", ("medium", "easy"), "medium"),
        ("hard", ("easy",), "easy"),
        ("easy", ("medium", "hard"), "medium"),
        ("easy", ("hard",), "hard"),
    ],
)
def test_exhausted_level_falls_back_to_the_lower_level_first(
    current, levels_in_bank, expected
):
    bank = [q(f"q-{level}", "A", level) for level in levels_in_bank]
    choice = H.select_next(H.start(current), bank)

    assert choice.question.difficulty == expected
    assert choice.is_fallback is True


def test_no_approved_question_left_means_wait_for_teacher():
    assert H.select_next(H.start(), []) is None


def test_fallback_answer_counts_at_served_level_and_breaks_the_streak():
    # At hard: correct, medium fallback correct, hard correct -> still hard,
    # and the streak restarted, so one more hard answer is needed.
    state = H.record_answer(H.start("hard"), q("q1", "A", "hard"), True)
    state = H.record_answer(state, q("q2", "A", "medium"), True)
    assert state.current_level == "hard"
    assert state.streak_count == 0
    assert state.answers[-1].was_fallback is True
    assert state.answers[-1].weight == 2

    # Medium: wrong, easy fallback wrong, wrong at medium -> stays medium,
    # because the fallback broke the pair of medium answers.
    state = H.record_answer(H.start(), q("m1", "A", "medium"), False)
    state = H.record_answer(state, q("e1", "A", "easy"), False)
    state = H.record_answer(state, q("m2", "A", "medium"), False)
    assert state.current_level == "medium"


def test_two_fallback_answers_never_change_the_level():
    state = H.start("hard")
    state = answer_all(
        state, [(q("m1", "A", "medium"), False), (q("m2", "A", "medium"), False)]
    )
    assert state.current_level == "hard"


def test_zero_answers_give_no_score_not_zero():
    result = H.results(H.start())

    assert result.raw_accuracy is None
    assert result.weighted_score is None
    assert result.attempted == 0
    assert result.final_level == "medium"


def test_raw_and_weighted_scores_differ_by_weights():
    state = answer_all(
        H.start("easy"),
        [(q("e1", "A", "easy"), True), (q("h1", "A", "hard"), False)],
    )
    result = H.results(state)

    assert result.raw_accuracy == Fraction(1, 2)
    assert result.weighted_score == Fraction(1, 4)


def test_state_is_immutable_between_steps():
    first = H.start()
    second = H.record_answer(first, q("q1", "A", "medium"), True)

    assert first.answers == ()
    assert first.streak_count == 0
    assert len(second.answers) == 1
    with pytest.raises(AttributeError):
        first.current_level = "hard"


def test_rejects_invalid_questions_and_answers():
    with pytest.raises(ValueError):
        q("", "A", "medium")
    with pytest.raises(ValueError):
        q("q1", "A", "expert")
    with pytest.raises(TypeError):
        Question(question_id="q1", concept_id="A", difficulty="easy", approved=1)
    with pytest.raises(TypeError):
        H.record_answer(H.start(), q("q1", "A", "medium"), 1)
    with pytest.raises(TypeError):
        H.select_next(H.start(), [("not", "a question")])


def reference_level(start, answers):
    """Literal streak rule from report 5.4 with P0-04 E1 and the #34 choices."""
    order = ["easy", "medium", "hard"]
    level, last, count = start, None, 0
    for served, correct in answers:
        if served != level:
            last, count = None, 0
            continue
        count = count + 1 if last is correct else 1
        last = correct
        if count == 2:
            i = order.index(level)
            j = min(i + 1, 2) if correct else max(i - 1, 0)
            if j != i:
                level, last, count = order[j], None, 0
    return level


def test_streak_rule_matches_a_literal_reading_for_many_sequences():
    rng = random.Random(3434)
    for _ in range(500):
        start = rng.choice(["easy", "medium", "hard"])
        state = H.start(start)
        history = []
        for index in range(rng.randint(0, 15)):
            served = (
                state.current_level
                if rng.random() < 0.8
                else rng.choice(["easy", "medium", "hard"])
            )
            correct = rng.random() < 0.5
            state = H.record_answer(state, q(f"q{index}", "A", served), correct)
            history.append((served, correct))
        assert state.current_level == reference_level(start, history)
