import type { Question } from "./model";

export type SampleQuestion = Question & {
  prompt: string;
  code?: string;
  options: string[];
  answer: number;
};

// One topic from the approved pilot syllabus (P0-01 §4) with its two concept
// units, and two questions per concept per level, as in the approved fixture
// plan. Questions and answers are illustrative samples, not reviewed content.
export const TOPIC = "Loops";
export const ITERATION = "Iteration and state updates";
export const BOUNDS = "Termination and bounds";
export const QUIZ_LENGTH = 6;

export const SAMPLE_BANK: SampleQuestion[] = [
  {
    id: "e-bounds-1",
    concept: BOUNDS,
    difficulty: "easy",
    approved: true,
    prompt: "How many times does the body of for i in range(3): run?",
    options: ["2", "3", "4", "It never stops"],
    answer: 1,
  },
  {
    id: "e-bounds-2",
    concept: BOUNDS,
    difficulty: "easy",
    approved: true,
    prompt: "In for i in range(5):, what is the last value of i?",
    options: ["5", "6", "4", "0"],
    answer: 2,
  },
  {
    id: "e-iter-1",
    concept: ITERATION,
    difficulty: "easy",
    approved: true,
    prompt: "Which loop keeps running while its condition is true?",
    options: ["for", "if", "repeat", "while"],
    answer: 3,
  },
  {
    id: "e-iter-2",
    concept: ITERATION,
    difficulty: "easy",
    approved: true,
    prompt: "In for x in [4, 7]:, what is x the first time the body runs?",
    options: ["4", "7", "0", "[4, 7]"],
    answer: 0,
  },
  {
    id: "m-bounds-1",
    concept: BOUNDS,
    difficulty: "medium",
    approved: true,
    prompt: "What does this code print?",
    code: 'for i in range(1, 4):\n    print(i, end=" ")',
    options: ["0 1 2 3", "1 2 3 4", "1 2 3", "0 1 2"],
    answer: 2,
  },
  {
    id: "m-bounds-2",
    concept: BOUNDS,
    difficulty: "medium",
    approved: true,
    prompt: "What does this code print?",
    code: "n = 10\nwhile n > 0:\n    n -= 3\nprint(n)",
    options: ["0", "1", "-1", "-2"],
    answer: 3,
  },
  {
    id: "m-iter-1",
    concept: ITERATION,
    difficulty: "medium",
    approved: true,
    prompt: "What does this code print?",
    code: "count = 0\nwhile count < 3:\n    count += 1\nprint(count)",
    options: ["3", "2", "4", "0"],
    answer: 0,
  },
  {
    id: "m-iter-2",
    concept: ITERATION,
    difficulty: "medium",
    approved: true,
    prompt: "What does this code print?",
    code: "total = 0\nfor n in [2, 3, 5]:\n    total += n\nprint(total)",
    options: ["5", "10", "8", "235"],
    answer: 1,
  },
  {
    id: "m-bounds-draft",
    concept: BOUNDS,
    difficulty: "medium",
    approved: false,
    prompt: "Draft question still waiting for teacher review.",
    options: ["A", "B"],
    answer: 0,
  },
  {
    id: "h-bounds-1",
    concept: BOUNDS,
    difficulty: "hard",
    approved: true,
    prompt:
      "This code should print the numbers 1 to 5, but it has an off-by-one error. Which loop header fixes it?",
    code: "for i in range(1, 5):\n    print(i)",
    options: [
      "for i in range(0, 5):",
      "for i in range(1, 6):",
      "for i in range(1, 5, 1):",
      "for i in range(2, 6):",
    ],
    answer: 1,
  },
  {
    id: "h-bounds-2",
    concept: BOUNDS,
    difficulty: "hard",
    approved: true,
    prompt: "What does this code print?",
    code: "count = 0\nfor i in range(2, 11, 3):\n    count += 1\nprint(count)",
    options: ["4", "9", "3", "2"],
    answer: 2,
  },
  {
    id: "h-iter-1",
    concept: ITERATION,
    difficulty: "hard",
    approved: true,
    prompt: "What does this code print?",
    code: "total = 0\nfor n in range(1, 6):\n    if n % 2 == 1:\n        total += n\nprint(total)",
    options: ["15", "6", "9", "5"],
    answer: 2,
  },
  {
    id: "h-iter-2",
    concept: ITERATION,
    difficulty: "hard",
    approved: true,
    prompt: "What does this code print?",
    code: 'words = ["hi", "code", "py"]\nlongest = ""\nfor w in words:\n    if len(w) > len(longest):\n        longest = w\nprint(longest)',
    options: ["hi", "py", "code", "Nothing"],
    answer: 2,
  },
];

// Report §5.4 worked example: six answers starting at Medium.
export const REPORT_EXAMPLE: { question: Question; correct: boolean }[] = [
  { question: q("r1", "Concept A", "medium"), correct: true },
  { question: q("r2", "Concept A", "medium"), correct: true },
  { question: q("r3", "Concept B", "hard"), correct: false },
  { question: q("r4", "Concept B", "hard"), correct: false },
  { question: q("r5", "Concept C", "medium"), correct: true },
  { question: q("r6", "Concept A", "medium"), correct: false },
];

function q(id: string, concept: string, difficulty: Question["difficulty"]) {
  return { id, concept, difficulty, approved: true };
}
