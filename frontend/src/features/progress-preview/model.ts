// Browser copy of the progress calculations (#39) and recommendation rules
// (#40) for this preview only. The source of truth is
// backend/agents/heuristics/progress_analysis.py and teacher_recommendations.py
// (P0-05 B, C, D, E, I and K, approved 8 Nov 2026). Exact fractions are used,
// so 0.50, 0.70 and ±0.10 are never affected by rounding.

export type Mastery = "unassessed" | "weak" | "developing" | "strong";
export type TrendDirection = "improving" | "stable" | "declining";
export type InteractionKind = "quiz_answer" | "tutoring";
export type Executor = "teacher" | "tutor" | "quiz" | "teacher_assistant";
export type Priority = "high" | "medium" | "low";

export type Fraction = { n: number; d: number };

export type QuizAnswer = {
  questionId: string;
  conceptId: string;
  correct: boolean;
};
export type QuizRecord = {
  quizId: string;
  completed: boolean;
  answers: QuizAnswer[];
};
export type Interaction = {
  interactionId: string;
  conceptId: string;
  kind: InteractionKind;
  mistakeTypes: string[];
};
export type SupportEvent = { conceptId: string; afterQuizId: string | null };

export type Trend = {
  latestQuizId: string;
  previousQuizId: string;
  change: Fraction;
  direction: TrendDirection;
};
export type RecurringMistake = {
  conceptId: string;
  mistakeType: string;
  occurrences: number;
  latestInteractionId: string;
  evidence: string[];
};
export type ConceptProgress = {
  conceptId: string;
  correct: number;
  attempted: number;
  mastery: Mastery;
  lowEvidence: boolean;
  trend: Trend | null;
  quizWarning: boolean;
  warningQuizId: string | null;
  recurringMistakes: RecurringMistake[];
  recentInteractionIds: string[];
  recentTutoringIds: string[];
  decliningAfterSupport: boolean;
  declineEvidence: string[];
  quizEvidence: string[];
};
export type TopicProgress = {
  topicId: string;
  completedQuizzes: number;
  averageAccuracy: Fraction | null;
  latestAccuracy: Fraction | null;
  trend: Trend | null;
  concepts: ConceptProgress[];
};

export const MIN_ATTEMPTS = 2;
export const RECENT_INTERACTIONS = 5;
export const RECURRING_AT_LEAST = 3;
export const WEAK_AFTER_WRONG = 2;
export const REPEATED_TUTORING = 3;
export const SEVERAL_LEARNERS = 3;

function gcd(a: number, b: number): number {
  a = Math.abs(a);
  b = Math.abs(b);
  while (b) [a, b] = [b, a % b];
  return a || 1;
}
export function frac(n: number, d: number): Fraction {
  if (d <= 0) throw new Error("denominator must be positive");
  const g = gcd(n, d);
  return { n: n / g, d: d / g };
}
function sub(a: Fraction, b: Fraction): Fraction {
  return frac(a.n * b.d - b.n * a.d, a.d * b.d);
}
function add(a: Fraction, b: Fraction): Fraction {
  return frac(a.n * b.d + b.n * a.d, a.d * b.d);
}
export function toNumber(value: Fraction): number {
  return value.n / value.d;
}

/** P0-05 C1, compared as integers. */
export function classify(correct: number, attempted: number): Mastery {
  if (attempted < 0 || correct < 0 || correct > attempted)
    throw new Error("need 0 <= correct <= attempted");
  if (attempted === 0) return "unassessed";
  if (2 * correct <= attempted) return "weak";
  if (10 * correct >= 7 * attempted) return "strong";
  return "developing";
}

/** P0-05 D: +0.10 or more improving, -0.10 or less declining. */
export function trendDirection(change: Fraction): TrendDirection {
  if (10 * change.n >= change.d) return "improving";
  if (10 * change.n <= -change.d) return "declining";
  return "stable";
}

function accuracy(quiz: QuizRecord): Fraction {
  return frac(
    quiz.answers.filter((a) => a.correct).length,
    quiz.answers.length,
  );
}
function answersOn(quiz: QuizRecord, conceptId: string) {
  return quiz.answers.filter((a) => a.conceptId === conceptId);
}
function flagged(quiz: QuizRecord, conceptId: string) {
  return (
    answersOn(quiz, conceptId).filter((a) => !a.correct).length >=
    WEAK_AFTER_WRONG
  );
}
function trendOf(quizzes: QuizRecord[]): Trend | null {
  if (quizzes.length < 2) return null;
  const previous = quizzes[quizzes.length - 2];
  const latest = quizzes[quizzes.length - 1];
  const change = sub(accuracy(latest), accuracy(previous));
  return {
    latestQuizId: latest.quizId,
    previousQuizId: previous.quizId,
    change,
    direction: trendDirection(change),
  };
}

function dedupe<T>(items: T[], id: (item: T) => string, label: string): T[] {
  const seen = new Map<string, string>();
  const kept: T[] = [];
  for (const item of items) {
    const key = id(item);
    const body = JSON.stringify(item);
    if (seen.has(key)) {
      if (seen.get(key) !== body)
        throw new Error(`${label} ${key} appears with different content`);
      continue;
    }
    seen.set(key, body);
    kept.push(item);
  }
  return kept;
}

export function analyse(
  topicId: string,
  conceptIds: string[],
  quizzes: QuizRecord[],
  interactions: Interaction[] = [],
  supportEvents: SupportEvent[] = [],
  taxonomy: Record<string, string[]> = {},
): TopicProgress {
  const concepts = [...new Set(conceptIds)];
  const known = new Set(concepts);
  const completed = dedupe(quizzes, (q) => q.quizId, "quiz").filter(
    (q) => q.completed,
  );
  const withAnswers = completed.filter((q) => q.answers.length > 0);
  const order = new Map(completed.map((q, index) => [q.quizId, index]));
  const events = dedupe(interactions, (e) => e.interactionId, "interaction");

  for (const event of events) {
    if (!known.has(event.conceptId))
      throw new Error(`interaction on unknown concept ${event.conceptId}`);
    const allowed = new Set(taxonomy[event.conceptId] ?? []);
    const unknown = event.mistakeTypes.filter((m) => !allowed.has(m));
    if (unknown.length > 0)
      throw new Error(
        `mistake types ${unknown.join(", ")} are not in the approved list`,
      );
  }
  for (const quiz of completed)
    for (const answer of quiz.answers)
      if (!known.has(answer.conceptId))
        throw new Error(`answer on unknown concept ${answer.conceptId}`);
  for (const support of supportEvents)
    if (support.afterQuizId !== null && !order.has(support.afterQuizId))
      throw new Error(`support event refers to unknown completed quiz`);

  let average: Fraction | null = null;
  if (withAnswers.length > 0) {
    let total = frac(0, 1);
    for (const quiz of withAnswers) total = add(total, accuracy(quiz));
    average = frac(total.n, total.d * withAnswers.length);
  }

  return {
    topicId,
    completedQuizzes: completed.length,
    averageAccuracy: average,
    latestAccuracy:
      withAnswers.length > 0
        ? accuracy(withAnswers[withAnswers.length - 1])
        : null,
    trend: trendOf(withAnswers),
    concepts: concepts.map((conceptId) =>
      analyseConcept(conceptId, completed, events, supportEvents, order),
    ),
  };
}

function analyseConcept(
  conceptId: string,
  completed: QuizRecord[],
  events: Interaction[],
  supports: SupportEvent[],
  order: Map<string, number>,
): ConceptProgress {
  const comparable = completed.filter(
    (q) => answersOn(q, conceptId).length > 0,
  );
  const answers = comparable.flatMap((q) => answersOn(q, conceptId));
  const correct = answers.filter((a) => a.correct).length;
  const attempted = answers.length;

  let warningQuiz: string | null = null;
  for (const quiz of comparable) {
    if (flagged(quiz, conceptId)) warningQuiz = quiz.quizId;
    else if (
      warningQuiz !== null &&
      answersOn(quiz, conceptId).every((a) => a.correct)
    )
      warningQuiz = null;
  }

  const recent = events
    .filter((e) => e.conceptId === conceptId)
    .slice(-RECENT_INTERACTIONS);
  const types = [...new Set(recent.flatMap((e) => e.mistakeTypes))].sort();
  const recurringMistakes: RecurringMistake[] = [];
  for (const mistakeType of types) {
    const hits = recent
      .filter((e) => e.mistakeTypes.includes(mistakeType))
      .map((e) => e.interactionId);
    if (hits.length >= RECURRING_AT_LEAST)
      recurringMistakes.push({
        conceptId,
        mistakeType,
        occurrences: hits.length,
        latestInteractionId: hits[hits.length - 1],
        evidence: hits,
      });
  }

  let decliningAfterSupport = false;
  let declineEvidence: string[] = [];
  const conceptSupports = supports.filter((s) => s.conceptId === conceptId);
  if (conceptSupports.length > 0 && comparable.length >= 3) {
    const latestSupport = Math.max(
      ...conceptSupports.map((s) =>
        s.afterQuizId === null ? -1 : (order.get(s.afterQuizId) as number),
      ),
    );
    const [first, middle, last] = comparable.slice(-3);
    const after = (order.get(middle.quizId) as number) > latestSupport;
    const drops =
      trendDirection(sub(accuracy(middle), accuracy(first))) === "declining" &&
      trendDirection(sub(accuracy(last), accuracy(middle))) === "declining";
    if (after && drops) {
      decliningAfterSupport = true;
      declineEvidence = [first.quizId, middle.quizId, last.quizId];
    }
  }

  return {
    conceptId,
    correct,
    attempted,
    mastery: classify(correct, attempted),
    lowEvidence: attempted > 0 && attempted < MIN_ATTEMPTS,
    trend: trendOf(comparable),
    quizWarning: warningQuiz !== null,
    warningQuizId: warningQuiz,
    recurringMistakes,
    recentInteractionIds: recent.map((e) => e.interactionId),
    recentTutoringIds: recent
      .filter((e) => e.kind === "tutoring")
      .map((e) => e.interactionId),
    decliningAfterSupport,
    declineEvidence,
    quizEvidence: comparable.map((q) => q.quizId),
  };
}

export type Rule = {
  row: number;
  condition: string;
  action: string;
  executor: Executor;
  priority: Priority;
};

export const RULES: Record<number, Rule> = {
  1: {
    row: 1,
    condition: "Decline continues after support",
    action: "Direct teacher attention",
    executor: "teacher",
    priority: "high",
  },
  2: {
    row: 2,
    condition: "Recurring mistake",
    action: "Targeted tutoring on the misconception",
    executor: "tutor",
    priority: "high",
  },
  3: {
    row: 3,
    condition: "Weak concept",
    action: "Revise with additional explanation",
    executor: "tutor",
    priority: "high",
  },
  4: {
    row: 4,
    condition: "Developing concept",
    action: "Additional practice",
    executor: "quiz",
    priority: "medium",
  },
  5: {
    row: 5,
    condition: "Repeated tutoring on one concept",
    action: "Additional explanation or practice",
    executor: "tutor",
    priority: "medium",
  },
  6: {
    row: 6,
    condition: "Strong concept, no recurring mistake",
    action: "More advanced practice",
    executor: "quiz",
    priority: "low",
  },
  7: {
    row: 7,
    condition: "Same weak concept across several learners",
    action: "Consider class-level revision",
    executor: "teacher_assistant",
    priority: "low",
  },
};

export type Recommendation = {
  row: number;
  target: string;
  conceptId: string;
  action: string;
  executor: Executor;
  priority: Priority;
  evidence: string[];
};

/** Same row, target, concept and evidence = the same recommendation (P0-05 K). */
export function evidenceKey(item: Recommendation): string {
  return JSON.stringify([
    item.row,
    item.target,
    item.conceptId,
    [...item.evidence].sort(),
  ]);
}

export function matchingRows(concept: ConceptProgress): number[] {
  const enough = concept.attempted >= MIN_ATTEMPTS;
  const checks: [number, boolean][] = [
    [1, concept.decliningAfterSupport],
    [2, concept.recurringMistakes.length > 0],
    [3, enough && concept.mastery === "weak"],
    [4, enough && concept.mastery === "developing"],
    [5, concept.recentTutoringIds.length >= REPEATED_TUTORING],
    [
      6,
      enough &&
        concept.mastery === "strong" &&
        concept.recurringMistakes.length === 0,
    ],
  ];
  const matched = checks.filter(([, ok]) => ok).map(([row]) => row);
  if (matched.length === 0) return [];
  if (matched[0] === 1 && matched.includes(2)) return [1, 2];
  return [matched[0]];
}

function evidenceFor(row: number, concept: ConceptProgress): string[] {
  if (row === 1) return concept.declineEvidence;
  if (row === 2)
    return [...new Set(concept.recurringMistakes.flatMap((m) => m.evidence))];
  if (row === 5) return concept.recentTutoringIds;
  return concept.quizEvidence;
}

function make(
  row: number,
  target: string,
  conceptId: string,
  evidence: string[],
): Recommendation {
  const rule = RULES[row];
  return {
    row,
    target,
    conceptId,
    action: rule.action,
    executor: rule.executor,
    priority: rule.priority,
    evidence,
  };
}

export function forLearner(
  learnerId: string,
  progress: TopicProgress,
): Recommendation[] {
  return progress.concepts.flatMap((concept) =>
    matchingRows(concept).map((row) =>
      make(row, learnerId, concept.conceptId, evidenceFor(row, concept)),
    ),
  );
}

export function classRecommendations(
  classId: string,
  learners: Record<string, TopicProgress>,
): Recommendation[] {
  const weak = new Map<string, string[]>();
  for (const learnerId of Object.keys(learners).sort())
    for (const concept of learners[learnerId].concepts)
      if (concept.mastery === "weak" && concept.attempted >= MIN_ATTEMPTS)
        weak.set(concept.conceptId, [
          ...(weak.get(concept.conceptId) ?? []),
          learnerId,
        ]);
  return [...weak.keys()]
    .sort()
    .filter((conceptId) => weak.get(conceptId)!.length >= SEVERAL_LEARNERS)
    .map((conceptId) => make(7, classId, conceptId, weak.get(conceptId)!));
}

/** Two decimals for display only; rules always use the exact fraction. */
export function twoDecimals(value: Fraction): string {
  return toNumber(value).toFixed(2);
}

export function signedTwoDecimals(value: Fraction): string {
  const text = Math.abs(toNumber(value)).toFixed(2);
  if (value.n > 0) return `+${text}`;
  if (value.n < 0) return `−${text}`;
  return text;
}
