// Made-up values for student screens whose backend is not built yet
// (progress #39/#42, groups #47, board suggestions #70/#71). They match the
// teacher-side samples (features/teacher/samples.ts).

export type ProgressItem = {
  concept: string;
  topic: string;
  correct: number;
  total: number;
  state: "strong" | "developing" | "weak";
};

// Strong >= 0.70, weak <= 0.50, developing in between (P0-05).
export const SAMPLE_PROGRESS: ProgressItem[] = [
  {
    concept: "Iteration and state updates",
    topic: "Loops",
    correct: 13,
    total: 15,
    state: "strong",
  },
  {
    concept: "Termination and bounds",
    topic: "Loops",
    correct: 7,
    total: 11,
    state: "developing",
  },
  {
    concept: "Basic types and operators",
    topic: "Variables",
    correct: 6,
    total: 13,
    state: "weak",
  },
];

export const SAMPLE_QUIZZES = [
  { title: "Loops quiz", date: "3 Dec", accuracy: "0.70", weighted: "0.74" },
  {
    title: "Variables quiz",
    date: "1 Dec",
    accuracy: "0.55",
    weighted: "0.52",
  },
];

export const EXAMPLE_CODE = `total = 0
for n in [3, 5, 2]:
    total = total + n`;

export const EXAMPLE_NOTE =
  "3, then 8, then 10? But does the body run 3 times or 4?";

export const EXAMPLE_CHANGES = [
  {
    id: "trace",
    title: "Add a trace table",
    detail: "Beside your code card, one row per time round the loop",
    content: "n  | total\n–  | 0\n3  | 3\n5  | 8\n2  | 10",
  },
  {
    id: "note",
    title: "Add a note card",
    detail: "“The body runs once per item: 3 items, 3 runs.”",
    content: "The body runs once per item: 3 items, 3 runs.",
  },
];
