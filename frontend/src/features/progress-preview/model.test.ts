import { describe, expect, it } from "vitest";
import {
  analyse,
  classRecommendations,
  classify,
  forLearner,
  frac,
  matchingRows,
  trendDirection,
  type QuizRecord,
} from "./model";
import { BOUNDS, ITERATION, LEARNERS, progressAt } from "./samples";

function quiz(id: string, right: number, wrong: number, concept = "loops") {
  const answers = [
    ...Array.from({ length: right }, (_, n) => ({
      questionId: `${id}-r${n}`,
      conceptId: concept,
      correct: true,
    })),
    ...Array.from({ length: wrong }, (_, n) => ({
      questionId: `${id}-w${n}`,
      conceptId: concept,
      correct: false,
    })),
  ];
  return { quizId: id, completed: true, answers } satisfies QuizRecord;
}
const run = (quizzes: QuizRecord[]) => analyse("t", ["loops"], quizzes);

describe("progress rules (same as #39)", () => {
  it("follows the P0-05 C worked examples", () => {
    expect(classify(0, 0)).toBe("unassessed");
    expect(classify(5, 10)).toBe("weak");
    expect(classify(51, 100)).toBe("developing");
    expect(classify(9, 13)).toBe("developing");
    expect(classify(7, 10)).toBe("strong");
    expect(classify(1, 1)).toBe("strong");
  });

  it("uses exact ±0.10 trend boundaries", () => {
    expect(trendDirection(frac(1, 10))).toBe("improving");
    expect(trendDirection(frac(-1, 10))).toBe("declining");
    expect(trendDirection(frac(9, 100))).toBe("stable");
    expect(run([quiz("q1", 1, 1), quiz("q2", 3, 2)]).trend?.direction).toBe(
      "improving",
    );
  });

  it("keeps average quiz accuracy separate from pooled accuracy", () => {
    const result = run([quiz("q1", 1, 1), quiz("q2", 9, 1)]);
    expect(result.averageAccuracy).toEqual(frac(7, 10));
    expect(result.concepts[0].correct / result.concepts[0].attempted).toBe(
      10 / 12,
    );
  });

  it("shows the quiz warning without changing a strong state", () => {
    const concept = run([quiz("q1", 5, 0), quiz("q2", 2, 3)]).concepts[0];
    expect(concept.mastery).toBe("strong");
    expect(concept.quizWarning).toBe(true);
    expect(matchingRows(concept)).toEqual([6]);
  });

  it("gives no state recommendation below two attempts", () => {
    expect(matchingRows(run([quiz("q1", 0, 1)]).concepts[0])).toEqual([]);
  });
});

describe("sample learners", () => {
  const final = Object.fromEntries(
    LEARNERS.map((l) => [l.id, progressAt(l, l.steps.length)]),
  );
  const rows = (id: string, concept: string) =>
    forLearner(id, final[id])
      .filter((r) => r.conceptId === concept)
      .map((r) => r.row);

  it("tell the stories they describe", () => {
    expect(final.sara.concepts[0]).toMatchObject({
      mastery: "strong",
      lowEvidence: true,
    });
    expect(final.sara.concepts[1].mastery).toBe("unassessed");
    expect(forLearner("sara", final.sara)).toEqual([]);

    expect(final.ali.trend?.direction).toBe("improving");
    expect(final.ali.concepts[1]).toMatchObject({
      correct: 3,
      attempted: 6,
      mastery: "weak",
      quizWarning: false,
    });
    expect(rows("ali", ITERATION)).toEqual([6]);
    expect(rows("ali", BOUNDS)).toEqual([3]);

    expect(rows("hina", BOUNDS)).toEqual([1, 2]);
    expect(rows("hina", ITERATION)).toEqual([6]);

    expect(rows("bilal", BOUNDS)).toEqual([5]);

    expect(final.zara.concepts[1]).toMatchObject({
      correct: 7,
      attempted: 10,
      mastery: "strong",
      quizWarning: true,
    });
    expect(final.zara.trend?.direction).toBe("declining");
    expect(rows("zara", BOUNDS)).toEqual([6]);

    expect(rows("daniyal", ITERATION)).toEqual([3]);
    expect(rows("daniyal", BOUNDS)).toEqual([3]);
  });

  it("raise one class-level recommendation for Bounds", () => {
    const items = classRecommendations("class", final);
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ row: 7, conceptId: BOUNDS });
    expect(items[0].evidence).toEqual(["ali", "daniyal", "hina"]);
  });

  it("start with every concept unassessed before any event", () => {
    for (const learner of LEARNERS)
      expect(
        progressAt(learner, 0).concepts.every(
          (c) => c.mastery === "unassessed",
        ),
      ).toBe(true);
  });
});
