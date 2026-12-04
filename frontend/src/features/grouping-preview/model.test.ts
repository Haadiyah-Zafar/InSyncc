import { describe, expect, it } from "vitest";
import {
  propose,
  toNumber,
  topicState,
  type Learner,
  type Strategy,
} from "./model";
import { SAMPLE_CLASSES } from "./samples";

const report = SAMPLE_CLASSES[0].learners;
const pf = SAMPLE_CLASSES[1].learners;
const ids = (learners: Learner[], size: number, strategy: Strategy) =>
  propose(learners, size, strategy).groups.map((g) =>
    g.members.map((m) => m.studentId),
  );

describe("grouping preview rules (same as #45/#46)", () => {
  it("reproduces the report §5.7 worked example", () => {
    const proposal = propose(report, 3, "balanced");
    expect(ids(report, 3, "balanced")).toEqual([
      ["s-090", "s-060", "s-048"],
      ["s-082", "s-075", "s-040"],
    ]);
    expect(toNumber(proposal.groups[0].mean)).toBeCloseTo(0.66, 12);
    expect(toNumber(proposal.groups[1].mean)).toBeCloseTo(197 / 300, 12);
    expect(toNumber(proposal.balance!)).toBeCloseTo(1 / 300, 12);
    expect(proposal.status).toBe("proposed");
  });

  it("uses sizes that differ by at most one, extra places first (P0-06 A2)", () => {
    const sizes = propose(pf, 3, "balanced").groups.map(
      (g) => g.members.length,
    );
    expect(sizes).toEqual([3, 3, 2, 2]);
    expect(
      propose(pf, 4, "balanced").groups.map((g) => g.members.length),
    ).toEqual([4, 3, 3]);
  });

  it("leaves students with no answers for the teacher (P0-06 C1)", () => {
    const proposal = propose(pf, 3, "strength_based");
    expect(proposal.noData.map((l) => l.studentId)).toEqual(["s11"]);
    expect(proposal.groups.flatMap((g) => g.members).length).toBe(10);
  });

  it("uses inclusive 0.70 / 0.50 cut-offs and skips unassessed topics", () => {
    expect(topicState({ topic: "t", correct: 7, attempted: 10 })).toBe(
      "strong",
    );
    expect(topicState({ topic: "t", correct: 5, attempted: 10 })).toBe("weak");
    expect(topicState({ topic: "t", correct: 6, attempted: 10 })).toBe(
      "neither",
    );
    expect(topicState({ topic: "t", correct: 0, attempted: 0 })).toBe(
      "unassessed",
    );
  });

  it("shows each strategy's goal on the sample class at size 3", () => {
    const balanced = propose(pf, 3, "balanced");
    const strength = propose(pf, 3, "strength_based");
    expect(toNumber(balanced.balance!)).toBeLessThan(
      toNumber(strength.balance!),
    );
    expect(strength.totalComplementarity).toBeGreaterThan(
      balanced.totalComplementarity,
    );
  });

  it("matches the Python #45/#46 results for every size and strategy", () => {
    // Expected values come from backend GroupFormationHeuristic run on the
    // same counts (4 Dec 2026): groups, balance B as a fraction, complementarity.
    for (const [key, expected] of Object.entries(PYTHON_RESULTS)) {
      const [size, strategy] = key.split("-") as [string, Strategy];
      const proposal = propose(pf, Number(size), strategy);
      expect(ids(pf, Number(size), strategy)).toEqual(expected.groups);
      expect(toNumber(proposal.balance!)).toBeCloseTo(
        expected.B[0] / expected.B[1],
        12,
      );
      expect(proposal.totalComplementarity).toBe(expected.C);
    }
  });

  it("does not depend on input order and rejects bad input", () => {
    const reversed = [...pf].reverse();
    expect(ids(reversed, 3, "strength_based")).toEqual(
      ids(pf, 3, "strength_based"),
    );
    expect(() => propose(pf, 0, "balanced")).toThrow();
    expect(() => propose([pf[0], pf[0]], 3, "balanced")).toThrow();
  });
});

const PYTHON_RESULTS: Record<
  string,
  { groups: string[][]; B: [number, number]; C: number }
> = {
  "2-balanced": {
    groups: [
      ["s01", "s08"],
      ["s04", "s03"],
      ["s06", "s07"],
      ["s10", "s09"],
      ["s02", "s05"],
    ],
    B: [1, 40],
    C: 4,
  },
  "2-strength_based": {
    groups: [
      ["s01", "s04"],
      ["s06", "s10"],
      ["s02", "s05"],
      ["s07", "s09"],
      ["s03", "s08"],
    ],
    B: [43, 240],
    C: 9,
  },
  "3-balanced": {
    groups: [
      ["s01", "s09", "s08"],
      ["s04", "s07", "s03"],
      ["s06", "s02"],
      ["s10", "s05"],
    ],
    B: [23, 720],
    C: 3,
  },
  "3-strength_based": {
    groups: [
      ["s01", "s04", "s06"],
      ["s10", "s02", "s05"],
      ["s07", "s09"],
      ["s03", "s08"],
    ],
    B: [1, 6],
    C: 14,
  },
  "4-balanced": {
    groups: [
      ["s01", "s05", "s09", "s08"],
      ["s04", "s02", "s07"],
      ["s06", "s10", "s03"],
    ],
    B: [7, 240],
    C: 4,
  },
  "4-strength_based": {
    groups: [
      ["s01", "s04", "s06", "s10"],
      ["s02", "s05", "s07"],
      ["s09", "s03", "s08"],
    ],
    B: [211, 1440],
    C: 16,
  },
  "5-balanced": {
    groups: [
      ["s01", "s10", "s05", "s09", "s08"],
      ["s04", "s06", "s02", "s07", "s03"],
    ],
    B: [1, 600],
    C: 8,
  },
  "5-strength_based": {
    groups: [
      ["s01", "s04", "s06", "s10", "s02"],
      ["s05", "s07", "s09", "s03", "s08"],
    ],
    B: [67, 600],
    C: 24,
  },
};
