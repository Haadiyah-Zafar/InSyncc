// Made-up values for the teacher screens whose backend is not built yet
// (recommendations #40/#41, quiz review #33/#35, groups #47, insights #39/#42,
// live groups #49-#53, learning sessions #24). One roster and one topic
// (Loops, from the demo class) keep the numbers consistent across screens and
// with the dashboard snapshot. These are not fixtures and are never sent to the API.

export const SAMPLE_TOPIC = "Loops";
export const ITERATION = "Iteration and state updates";
export const TERMINATION = "Termination and bounds";

export type ConceptState = "strong" | "developing" | "weak" | "unassessed";
export type ConceptCell = {
  state: ConceptState;
  correct?: number;
  total?: number;
};
export type InsightRow = {
  name: string;
  iteration: ConceptCell;
  termination: ConceptCell;
  quizAverage: string;
  trend: string;
  trendDetail: string;
};

// Strong >= 0.70, weak <= 0.50, developing in between (P0-05).
export const INSIGHTS: InsightRow[] = [
  {
    name: "Alex Morgan",
    iteration: { state: "strong", correct: 7, total: 10 },
    termination: { state: "developing", correct: 6, total: 10 },
    quizAverage: "0.60",
    trend: "→ stable",
    trendDetail: "0.60, 0.60",
  },
  {
    name: "Amira Khan",
    iteration: { state: "weak", correct: 4, total: 10 },
    termination: { state: "developing", correct: 5, total: 9 },
    quizAverage: "0.45",
    trend: "↑ improving",
    trendDetail: "0.40 → 0.50",
  },
  {
    name: "Jordan Price",
    iteration: { state: "weak", correct: 6, total: 14 },
    termination: { state: "weak", correct: 5, total: 10 },
    quizAverage: "0.50",
    trend: "↓ declining",
    trendDetail: "0.60 → 0.50 → 0.40",
  },
  {
    name: "Lena Fischer",
    iteration: { state: "strong", correct: 8, total: 10 },
    termination: { state: "developing", correct: 7, total: 11 },
    quizAverage: "0.70",
    trend: "→ stable",
    trendDetail: "0.70, 0.70",
  },
  {
    name: "Mei Tan",
    iteration: { state: "unassessed" },
    termination: { state: "unassessed" },
    quizAverage: "no quizzes yet",
    trend: "",
    trendDetail: "",
  },
  {
    name: "Noah Lee",
    iteration: { state: "developing", correct: 6, total: 9 },
    termination: { state: "weak", correct: 5, total: 11 },
    quizAverage: "0.55",
    trend: "→ stable",
    trendDetail: "0.55, 0.55",
  },
  {
    name: "Omar Haddad",
    iteration: { state: "weak", correct: 3, total: 9 },
    termination: { state: "weak", correct: 4, total: 10 },
    quizAverage: "0.40",
    trend: "first result",
    trendDetail: "",
  },
  {
    name: "Priya Nair",
    iteration: { state: "strong", correct: 9, total: 10 },
    termination: { state: "strong", correct: 13, total: 16 },
    quizAverage: "0.85",
    trend: "→ stable",
    trendDetail: "0.85, 0.85",
  },
  {
    name: "Sam Okafor",
    iteration: { state: "strong", correct: 10, total: 12 },
    termination: { state: "developing", correct: 9, total: 13 },
    quizAverage: "0.75",
    trend: "↑ improving",
    trendDetail: "0.65 → 0.85",
  },
];

export type Recommendation = {
  who: string;
  concept: string;
  priority: "High" | "Medium";
  why: string;
  evidence: string[];
  action: string;
  carriedOutBy: string;
  age: string;
  old?: boolean;
};

export const RECOMMENDATIONS: Recommendation[] = [
  {
    who: "Noah Lee",
    concept: TERMINATION,
    priority: "High",
    why: "Recurring mistake",
    evidence: [
      "Same mistake in 3 of his last 5 answers on this concept: the loop runs one step too many (uses <= where the bound should stop it).",
      "Termination and bounds: 5 of 11 correct · 0.45 · Weak",
    ],
    action: "Targeted tutoring on the misconception",
    carriedOutBy: "Tutor Agent",
    age: "Waiting 1 day",
    old: true,
  },
  {
    who: "Jordan Price",
    concept: ITERATION,
    priority: "High",
    why: "Continued decline after support",
    evidence: [
      "Quiz accuracy fell in both quizzes since his tutoring on 1 Dec: 0.60 → 0.50 → 0.40.",
      "Iteration and state updates: 6 of 14 correct · 0.43 · Weak",
    ],
    action: "Direct teacher attention",
    carriedOutBy: "You. No agent acts on this one",
    age: "Today, 2:10 PM",
  },
  {
    who: "Amira Khan",
    concept: ITERATION,
    priority: "High",
    why: "Weak state",
    evidence: [
      "Iteration and state updates: 4 of 10 correct · 0.40 · Weak",
      "No recurring mistake found.",
    ],
    action: "Revise with additional explanation",
    carriedOutBy: "Tutor Agent",
    age: "Today, 1:45 PM",
  },
  {
    who: "Alex Morgan",
    concept: TERMINATION,
    priority: "Medium",
    why: "Developing state",
    evidence: [
      "Termination and bounds: 6 of 10 correct · 0.60 · Developing",
      "Trend: stable over his last two quizzes (0.60, 0.60).",
    ],
    action:
      "Additional practice: the Quiz Agent drafts questions for you to review",
    carriedOutBy: "Quiz Agent",
    age: "Today, 1:30 PM",
  },
];

export type ReviewQuestion = {
  id: string;
  number: number;
  level: "Easy" | "Medium" | "Hard";
  concept: string;
  text: string;
  options: string[];
  correct: number;
};

// Q05: the needed-now question is generated during an attempt and needs
// additional teacher approval; what the waiting student sees is still open.
export const NEEDED_NOW: ReviewQuestion & { student: string; quiz: string } = {
  id: "needed-7",
  number: 7,
  level: "Hard",
  concept: TERMINATION,
  student: "Priya Nair",
  quiz: "Loops quiz",
  text: "i starts at 10 and the loop is `while i > 0: i = i - 3`. How many times does the body run?",
  options: ["3", "4", "10", "It never stops"],
  correct: 1,
};

export const DRAFTS: ReviewQuestion[] = [
  {
    id: "draft-9",
    number: 9,
    level: "Medium",
    concept: ITERATION,
    text: "After `total = 0` and `for n in [2, 4, 6]: total = total + n`, what is total?",
    options: ["6", "12", "[2, 4, 6]", "0"],
    correct: 1,
  },
  {
    id: "draft-10",
    number: 10,
    level: "Easy",
    concept: TERMINATION,
    text: "Which values does `for i in range(5)` give i?",
    options: ["0, 1, 2, 3, 4", "1, 2, 3, 4, 5", "0, 1, 2, 3, 4, 5", "Only 5"],
    correct: 0,
  },
];

export type GroupMember = { name: string; score: string };
export const GROUP_NAMES = ["Group Oak", "Group Pine", "Group Maple"] as const;
// Balanced grouping (P0-06): highest score first, each to the open group
// with the lowest total. Mei has no answers on the topic, so the teacher
// places her.
export const PROPOSED_GROUPS: { name: string; members: GroupMember[] }[] = [
  {
    name: "Group Oak",
    members: [
      { name: "Priya Nair", score: "0.87 · 26/30" },
      { name: "Amira Khan", score: "0.50 · 10/20" },
    ],
  },
  {
    name: "Group Pine",
    members: [
      { name: "Sam Okafor", score: "0.76 · 22/29" },
      { name: "Noah Lee", score: "0.54 · 13/24" },
      { name: "Jordan Price", score: "0.46 · 11/24" },
    ],
  },
  {
    name: "Group Maple",
    members: [
      { name: "Lena Fischer", score: "0.71 · 20/28" },
      { name: "Alex Morgan", score: "0.65 · 15/23" },
      { name: "Omar Haddad", score: "0.37 · 7/19" },
    ],
  },
];
export const GROUP_MEANS = ["0.69", "0.59", "0.58"];
export const UNPLACED = "Mei Tan";

export const LIVE_GROUPS = [
  {
    name: "Group Oak",
    members: "Priya, Amira, Mei",
    status: "Quiet 3 min · hint sent",
  },
  {
    name: "Group Pine",
    members: "Sam, Noah, Jordan",
    status: "Talking · 3 steps placed",
  },
  {
    name: "Group Maple",
    members: "Lena, Alex, Omar",
    status: "Talking · 4 steps placed",
  },
];

export const GROUP_PROBLEM =
  "Trace this loop together: total starts at 0, then add each of 3, 5 and 2. Put one step each on the board and explain it in chat.";

export const GROUP_CODE = `numbers = [3, 5, 2]
total = 0
for n in numbers:
    total = total + n
    print(n, total)
print("done", total)`;

export const GROUP_OUTPUT = `3 3
5 8
2 10
done 10`;

export type QuizSummary = {
  title: string;
  status: "In review" | "Open" | "Needs retry" | "Drafting" | "Closed";
  sub: string;
  questions: string;
  perAttempt: string;
  body: string;
  review: boolean;
  results: boolean;
  retry?: boolean;
};

export const QUIZZES: QuizSummary[] = [
  {
    title: "Loops lab quiz",
    status: "In review",
    sub: "For Thu 10 Dec · 8 of 10 approved",
    questions: "10 · 8 approved",
    perAttempt: "10, set by you",
    review: true,
    results: false,
    body: "Two questions are waiting for your review. Students can start it only after every question in it is approved.",
  },
  {
    title: "Loops quiz",
    status: "Open",
    sub: "6 of 9 students finished · Priya is mid-attempt",
    questions: "24 in the bank",
    perAttempt: "10, set by you",
    review: true,
    results: true,
    body: "Adaptive: students start at Medium, two right in a row moves them up a level, two wrong moves them down. One new question generated during Priya’s attempt is waiting for you.",
  },
  {
    title: "Draft from the 3 Dec session",
    status: "Needs retry",
    sub: "Drafts couldn’t be made when the session ended",
    questions: "None yet",
    perAttempt: "Not set",
    review: false,
    results: false,
    retry: true,
    body: "When the session ended, every model InSync can use was busy, so no questions were drafted. Nothing was lost. Try again, or write the questions yourself.",
  },
  {
    title: "Variables quiz",
    status: "Closed",
    sub: "Closed 1 Dec · 9 of 9 finished",
    questions: "20 in the bank",
    perAttempt: "8, set by you",
    review: false,
    results: true,
    body: "Results are in insights. Raw accuracy and weighted score are kept separately; weighted score counts Easy, Medium and Hard as 1, 2 and 3.",
  },
];
