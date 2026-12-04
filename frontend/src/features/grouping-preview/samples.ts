import type { Learner } from "./model";

export type SampleClass = {
  id: string;
  label: string;
  note: string;
  defaultSize: number;
  topics: string[];
  learners: Learner[];
};

const one = (correct: number, attempted: number) => [
  { topic: "Overall", correct, attempted },
];

type Counts = [number, number];
const pf = (
  studentId: string,
  name: string,
  v: Counts,
  c: Counts,
  l: Counts,
  f: Counts,
): Learner => ({
  studentId,
  name,
  topics: [
    { topic: "Variables", correct: v[0], attempted: v[1] },
    { topic: "Conditionals", correct: c[0], attempted: c[1] },
    { topic: "Loops", correct: l[0], attempted: l[1] },
    { topic: "Functions", correct: f[0], attempted: f[1] },
  ].filter((t) => t.attempted > 0),
});

export const SAMPLE_CLASSES: SampleClass[] = [
  {
    id: "report",
    label: "Report example (6 students)",
    note: "Report §5.7 worked example: scores 0.90, 0.82, 0.75, 0.60, 0.48 and 0.40 with groups of three.",
    defaultSize: 3,
    topics: ["Overall"],
    learners: [
      { studentId: "s-090", name: "Student A", topics: one(9, 10) },
      { studentId: "s-082", name: "Student B", topics: one(41, 50) },
      { studentId: "s-075", name: "Student C", topics: one(3, 4) },
      { studentId: "s-060", name: "Student D", topics: one(3, 5) },
      { studentId: "s-048", name: "Student E", topics: one(12, 25) },
      { studentId: "s-040", name: "Student F", topics: one(2, 5) },
    ],
  },
  {
    id: "pf",
    label: "Programming Fundamentals section (11 students)",
    note: "Four topics. Zainab has no Functions answers yet, and Daniyal has no answers at all.",
    defaultSize: 3,
    topics: ["Variables", "Conditionals", "Loops", "Functions"],
    learners: [
      pf("s01", "Ali", [9, 10], [6, 10], [4, 10], [8, 10]),
      pf("s02", "Sara", [5, 10], [8, 10], [3, 10], [6, 10]),
      pf("s03", "Hamza", [2, 10], [10, 10], [6, 10], [2, 10]),
      pf("s04", "Fatima", [5, 10], [9, 10], [7, 10], [5, 10]),
      pf("s05", "Usman", [9, 10], [3, 10], [3, 10], [7, 10]),
      pf("s06", "Ayesha", [5, 10], [8, 10], [9, 10], [3, 10]),
      pf("s07", "Bilal", [6, 10], [7, 10], [2, 10], [6, 10]),
      pf("s08", "Zainab", [7, 10], [4, 10], [3, 10], [0, 0]),
      pf("s09", "Omar", [8, 10], [4, 10], [3, 10], [6, 10]),
      pf("s10", "Hira", [6, 10], [3, 10], [10, 10], [6, 10]),
      pf("s11", "Daniyal", [0, 0], [0, 0], [0, 0], [0, 0]),
    ],
  },
];
