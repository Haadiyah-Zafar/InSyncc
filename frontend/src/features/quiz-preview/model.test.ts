import { describe, expect, it } from "vitest";
import {
  explainStep,
  percent,
  recordAnswer,
  results,
  selectNext,
  startQuiz,
  type Level,
  type Question,
  type QuizState,
} from "./model";
import { REPORT_EXAMPLE, SAMPLE_BANK } from "./samples";

const q = (id: string, concept: string, difficulty: Level, approved = true) =>
  ({ id, concept, difficulty, approved }) satisfies Question;

function answerAll(state: QuizState, steps: [Question, boolean][]) {
  for (const [question, correct] of steps)
    state = recordAnswer(state, question, correct);
  return state;
}

describe("quiz preview rules (same as #34)", () => {
  it("reproduces the report §5.4 example", () => {
    let state = startQuiz();
    for (const { question, correct } of REPORT_EXAMPLE)
      state = recordAnswer(state, question, correct);
    expect(results(state)).toEqual({
      attempted: 6,
      correct: 3,
      correctWeight: 6,
      totalWeight: 14,
      finalLevel: "medium",
      weakConcepts: ["Concept B"],
    });
    expect(percent(3, 6)).toBe("50%");
    expect(percent(6, 14)).toBe("43%");
  });

  it("starts new learners at medium and returning learners at their level", () => {
    expect(startQuiz().currentLevel).toBe("medium");
    expect(startQuiz("hard").currentLevel).toBe("hard");
  });

  it("lets an opposite answer break the streak (P0-04 example 2)", () => {
    let state = answerAll(startQuiz(), [
      [q("q1", "A", "medium"), false],
      [q("q2", "A", "medium"), true],
      [q("q3", "A", "medium"), false],
    ]);
    expect(state.currentLevel).toBe("medium");
    state = recordAnswer(state, q("q4", "A", "medium"), false);
    expect(state.currentLevel).toBe("easy");
    expect(state.streakCount).toBe(0);
  });

  it("falls back to the lower level first, then waits for the teacher", () => {
    const medium = startQuiz();
    const both = [q("e", "A", "easy"), q("h", "A", "hard")];
    expect(selectNext(medium, both)).toEqual({
      question: both[0],
      isFallback: true,
    });
    expect(
      selectNext(startQuiz("hard"), [
        q("e", "A", "easy"),
        q("m", "A", "medium"),
      ])?.question.id,
    ).toBe("m");
    expect(selectNext(medium, [])).toBeNull();
  });

  it("counts a fallback answer at its own level and restarts the streak", () => {
    let state = recordAnswer(startQuiz("hard"), q("h1", "A", "hard"), true);
    state = recordAnswer(state, q("m1", "A", "medium"), true);
    expect(state.currentLevel).toBe("hard");
    expect(state.streakCount).toBe(0);
    expect(results(state).totalWeight).toBe(5);
  });

  it("never serves unapproved or already answered questions", () => {
    const state = recordAnswer(startQuiz(), q("q1", "A", "medium"), true);
    const bank = [
      q("q1", "A", "medium"),
      q("q0", "A", "medium", false),
      q("q2", "A", "medium"),
    ];
    expect(selectNext(state, bank)?.question.id).toBe("q2");
    expect(() => recordAnswer(state, bank[1], true)).toThrow();
    expect(() => recordAnswer(state, bank[0], true)).toThrow();
    expect(
      SAMPLE_BANK.filter((question) => !question.approved).map((x) => x.id),
    ).toEqual(["m-bounds-draft"]);
  });

  it("prefers weak concepts, then untested ones", () => {
    const state = answerAll(startQuiz("easy"), [
      [q("e1", "B", "easy"), false],
      [q("e2", "B", "easy"), false],
    ]);
    const bank = [q("e3", "A", "easy"), q("e4", "B", "easy")];
    expect(selectNext(state, bank)?.question.id).toBe("e4");
    expect(
      selectNext(
        startQuiz(),
        [q("m2", "A", "medium"), q("m3", "C", "medium")],
        [],
        ["A"],
      )?.question.id,
    ).toBe("m3");
  });

  it("shows no score instead of 0% before any answer", () => {
    const result = results(startQuiz());
    expect(percent(result.correct, result.attempted)).toBe("No answers yet");
  });

  it("explains level changes, bounds, fallbacks and weak concepts", () => {
    const start = startQuiz();
    const one = recordAnswer(start, q("m1", "A", "medium"), true);
    const two = recordAnswer(one, q("m2", "A", "medium"), true);
    expect(explainStep(start, one)).toBe(
      "That is 1 of 2 correct answers in a row needed to move up from Medium.",
    );
    expect(explainStep(one, two)).toMatch(/moves up to Hard/);
    const top = answerAll(startQuiz("hard"), [[q("h1", "A", "hard"), true]]);
    expect(
      explainStep(top, recordAnswer(top, q("h2", "A", "hard"), true)),
    ).toBe("Hard is already the highest level, so the level stays at Hard.");
    expect(
      explainStep(
        startQuiz("hard"),
        recordAnswer(startQuiz("hard"), q("h9", "A", "hard"), true),
      ),
    ).toBe("Hard is already the highest level, so the level stays at Hard.");
    expect(
      explainStep(
        startQuiz("easy"),
        recordAnswer(startQuiz("easy"), q("e9", "A", "easy"), false),
      ),
    ).toBe("Easy is already the lowest level, so the level stays at Easy.");
    const flip = recordAnswer(one, q("m3", "A", "medium"), false);
    expect(explainStep(one, flip)).toMatch(
      /It also breaks the earlier streak\.$/,
    );
    expect(
      explainStep(two, recordAnswer(two, q("x", "B", "medium"), false)),
    ).toMatch(/counts at Medium/);
    const wrongOnce = recordAnswer(start, q("w1", "B", "medium"), false);
    expect(
      explainStep(
        wrongOnce,
        recordAnswer(wrongOnce, q("w2", "B", "medium"), false),
      ),
    ).toMatch(/Weak concept: B \(2 wrong answers in this quiz\)\.$/);
  });

  it("gives each sample question one valid answer and a unique id", () => {
    const ids = new Set(SAMPLE_BANK.map((question) => question.id));
    expect(ids.size).toBe(SAMPLE_BANK.length);
    for (const question of SAMPLE_BANK) {
      expect(question.answer).toBeGreaterThanOrEqual(0);
      expect(question.answer).toBeLessThan(question.options.length);
      expect(new Set(question.options).size).toBe(question.options.length);
    }
  });
});
