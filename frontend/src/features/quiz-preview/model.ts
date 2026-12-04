// Browser copy of the #34 rules in backend/agents/heuristics/quiz_difficulty.py,
// used only by the local quiz preview. Report §5.4, context §6.2, P0-04 §12.

export type Level = "easy" | "medium" | "hard";

export const LEVELS: readonly Level[] = ["easy", "medium", "hard"];
export const WEIGHTS: Record<Level, number> = { easy: 1, medium: 2, hard: 3 };
export const STARTING_LEVEL: Level = "medium";
export const STREAK_TO_CHANGE = 2;
export const WEAK_AFTER_WRONG = 2;

const FALLBACK_ORDER: Record<Level, readonly Level[]> = {
  easy: ["easy", "medium", "hard"],
  medium: ["medium", "easy", "hard"],
  hard: ["hard", "medium", "easy"],
};

export type Question = {
  id: string;
  concept: string;
  difficulty: Level;
  approved: boolean;
};

export type Answer = {
  questionId: string;
  concept: string;
  servedLevel: Level;
  currentLevel: Level;
  correct: boolean;
};

export type QuizState = {
  currentLevel: Level;
  answers: readonly Answer[];
  streakCorrect: boolean | null;
  streakCount: number;
};

export type Selection<Q extends Question = Question> = {
  question: Q;
  isFallback: boolean;
};

export type QuizResult = {
  attempted: number;
  correct: number;
  correctWeight: number;
  totalWeight: number;
  finalLevel: Level;
  weakConcepts: string[];
};

export function isFallback(answer: Answer) {
  return answer.servedLevel !== answer.currentLevel;
}

export function weakConcepts(state: QuizState): string[] {
  const wrong = new Map<string, number>();
  for (const answer of state.answers)
    if (!answer.correct)
      wrong.set(answer.concept, (wrong.get(answer.concept) ?? 0) + 1);
  return [...wrong]
    .filter(([, count]) => count >= WEAK_AFTER_WRONG)
    .map(([concept]) => concept)
    .sort();
}

export function startQuiz(storedLevel?: Level): QuizState {
  return {
    currentLevel: storedLevel ?? STARTING_LEVEL,
    answers: [],
    streakCorrect: null,
    streakCount: 0,
  };
}

export function selectNext<Q extends Question>(
  state: QuizState,
  bank: readonly Q[],
  priorWeak: readonly string[] = [],
  priorTested: readonly string[] = [],
): Selection<Q> | null {
  const answered = new Set(state.answers.map((answer) => answer.questionId));
  const available = bank.filter((q) => q.approved && !answered.has(q.id));
  const weak = new Set([...weakConcepts(state), ...priorWeak]);
  const tested = new Set([
    ...priorTested,
    ...state.answers.map((answer) => answer.concept),
  ]);
  const rank = (q: Q) =>
    weak.has(q.concept) ? 0 : tested.has(q.concept) ? 2 : 1;
  for (const level of FALLBACK_ORDER[state.currentLevel]) {
    const atLevel = available
      .filter((q) => q.difficulty === level)
      .sort(
        (a, b) => rank(a) - rank(b) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
      );
    if (atLevel.length > 0)
      return { question: atLevel[0], isFallback: level !== state.currentLevel };
  }
  return null;
}

export function recordAnswer(
  state: QuizState,
  question: Question,
  correct: boolean,
): QuizState {
  if (!question.approved)
    throw new Error("An unapproved question cannot be answered.");
  if (state.answers.some((answer) => answer.questionId === question.id))
    throw new Error(`Question ${question.id} was already answered.`);
  const answer: Answer = {
    questionId: question.id,
    concept: question.concept,
    servedLevel: question.difficulty,
    currentLevel: state.currentLevel,
    correct,
  };
  const answers = [...state.answers, answer];
  if (isFallback(answer))
    return { ...state, answers, streakCorrect: null, streakCount: 0 };

  const count = state.streakCorrect === correct ? state.streakCount + 1 : 1;
  if (count >= STREAK_TO_CHANGE) {
    const index = LEVELS.indexOf(state.currentLevel);
    const next = correct ? Math.min(index + 1, 2) : Math.max(index - 1, 0);
    if (next !== index)
      return {
        currentLevel: LEVELS[next],
        answers,
        streakCorrect: null,
        streakCount: 0,
      };
  }
  return {
    currentLevel: state.currentLevel,
    answers,
    streakCorrect: correct,
    streakCount: count,
  };
}

export function results(state: QuizState): QuizResult {
  let correct = 0;
  let correctWeight = 0;
  let totalWeight = 0;
  for (const answer of state.answers) {
    const weight = WEIGHTS[answer.servedLevel];
    totalWeight += weight;
    if (answer.correct) {
      correct += 1;
      correctWeight += weight;
    }
  }
  return {
    attempted: state.answers.length,
    correct,
    correctWeight,
    totalWeight,
    finalLevel: state.currentLevel,
    weakConcepts: weakConcepts(state),
  };
}

// P0-04 G: whole percentages for display; no answers is not 0%.
export function percent(part: number, whole: number): string {
  return whole === 0
    ? "No answers yet"
    : `${Math.round((part / whole) * 100)}%`;
}

const NAMES: Record<Level, string> = {
  easy: "Easy",
  medium: "Medium",
  hard: "Hard",
};
export function levelName(level: Level) {
  return NAMES[level];
}

// One plain sentence about what the latest answer did to the level.
export function explainStep(before: QuizState, after: QuizState): string {
  const answer = after.answers[after.answers.length - 1];
  if (!answer) return "";
  const served = levelName(answer.servedLevel);
  const current = levelName(before.currentLevel);
  const parts: string[] = [];
  if (isFallback(answer)) {
    parts.push(
      `No unanswered ${current} question was left, so an approved ${served} question was used. It counts at ${served} (weight ${WEIGHTS[answer.servedLevel]}) and restarts the ${current} streak.`,
    );
  } else if (after.currentLevel !== before.currentLevel) {
    parts.push(
      `Two ${answer.correct ? "correct" : "wrong"} answers in a row at ${current}, so the level moves ${answer.correct ? "up" : "down"} to ${levelName(after.currentLevel)}.`,
    );
  } else if (answer.correct && before.currentLevel === "hard") {
    parts.push(
      "Hard is already the highest level, so the level stays at Hard.",
    );
  } else if (!answer.correct && before.currentLevel === "easy") {
    parts.push("Easy is already the lowest level, so the level stays at Easy.");
  } else {
    const broke =
      before.streakCorrect !== null && before.streakCorrect !== answer.correct;
    parts.push(
      `That is 1 of 2 ${answer.correct ? "correct" : "wrong"} answers in a row needed to move ${answer.correct ? "up" : "down"} from ${current}.${broke ? " It also breaks the earlier streak." : ""}`,
    );
  }
  const newlyWeak = weakConcepts(after).filter(
    (concept) => !weakConcepts(before).includes(concept),
  );
  for (const concept of newlyWeak)
    parts.push(
      `Weak concept: ${concept} (${WEAK_AFTER_WRONG} wrong answers in this quiz).`,
    );
  return parts.join(" ");
}
