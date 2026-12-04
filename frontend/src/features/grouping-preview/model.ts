// Browser copy of the #45/#46 rules in backend/agents/heuristics/group_formation.py,
// used only by the local grouping preview. Report §5.7, context §6.5, P0-06 §7.

export type Strategy = "balanced" | "strength_based";

export type TopicResult = { topic: string; correct: number; attempted: number };
export type Learner = {
  studentId: string;
  name: string;
  topics: TopicResult[];
};

// Exact fraction, so ties and thresholds match the Python Fraction results.
export type Ratio = { n: bigint; d: bigint };

const ratio = (n: number | bigint, d: number | bigint): Ratio => ({
  n: BigInt(n),
  d: BigInt(d),
});
const add = (a: Ratio, b: Ratio): Ratio =>
  ratio(a.n * b.d + b.n * a.d, a.d * b.d);
export const compare = (a: Ratio, b: Ratio) => {
  const left = a.n * b.d;
  const right = b.n * a.d;
  return left < right ? -1 : left > right ? 1 : 0;
};
export const toNumber = (r: Ratio) => Number(r.n) / Number(r.d);

const STRONG = ratio(70, 100);
const WEAK = ratio(50, 100);

export type TopicState = "strong" | "weak" | "neither" | "unassessed";

export function topicState(result: TopicResult): TopicState {
  if (result.attempted === 0) return "unassessed";
  const accuracy = ratio(result.correct, result.attempted);
  if (compare(accuracy, STRONG) >= 0) return "strong";
  if (compare(accuracy, WEAK) <= 0) return "weak";
  return "neither";
}

export type PlacedLearner = {
  studentId: string;
  name: string;
  score: Ratio;
  strong: string[];
  weak: string[];
};

export type ProposedGroup = {
  number: number;
  members: PlacedLearner[];
  total: Ratio;
  mean: Ratio;
  complementarity: number;
};

export type GroupProposal = {
  strategy: Strategy;
  status: "proposed";
  maxGroupSize: number;
  groups: ProposedGroup[];
  noData: Learner[];
  balance: Ratio | null;
  totalComplementarity: number;
};

export function complementarity(a: PlacedLearner, b: PlacedLearner) {
  const topics = new Set<string>();
  for (const t of a.strong) if (b.weak.includes(t)) topics.add(t);
  for (const t of b.strong) if (a.weak.includes(t)) topics.add(t);
  return topics.size;
}

export function groupComplementarity(members: PlacedLearner[]) {
  let sum = 0;
  for (let i = 0; i < members.length; i += 1)
    for (let j = i + 1; j < members.length; j += 1)
      sum += complementarity(members[i], members[j]);
  return sum;
}

function totalOf(members: PlacedLearner[]): Ratio {
  return members.reduce((sum, m) => add(sum, m.score), ratio(0, 1));
}

export function propose(
  learners: Learner[],
  maxGroupSize: number,
  strategy: Strategy,
): GroupProposal {
  if (!Number.isInteger(maxGroupSize) || maxGroupSize < 1)
    throw new Error("Group size must be at least 1.");
  const ids = new Set(learners.map((l) => l.studentId));
  if (ids.size !== learners.length) throw new Error("Duplicate student id.");

  const noData = learners.filter(
    (l) => l.topics.reduce((s, t) => s + t.attempted, 0) === 0,
  );
  const ordered: PlacedLearner[] = learners
    .filter((l) => !noData.includes(l))
    .map((l) => ({
      studentId: l.studentId,
      name: l.name,
      score: ratio(
        l.topics.reduce((s, t) => s + t.correct, 0),
        l.topics.reduce((s, t) => s + t.attempted, 0),
      ),
      strong: l.topics
        .filter((t) => topicState(t) === "strong")
        .map((t) => t.topic),
      weak: l.topics
        .filter((t) => topicState(t) === "weak")
        .map((t) => t.topic),
    }))
    .sort(
      (a, b) =>
        compare(b.score, a.score) ||
        (a.studentId < b.studentId ? -1 : a.studentId > b.studentId ? 1 : 0),
    );

  const groups: PlacedLearner[][] = [];
  const count = ordered.length;
  if (count > 0) {
    // P0-06 A2: fewest groups within the size; sizes differ by at most one,
    // lower-numbered groups take the extra place (#45 choice).
    const groupCount = Math.ceil(count / maxGroupSize);
    const smaller = Math.floor(count / groupCount);
    const larger = count % groupCount;
    const capacity = Array.from({ length: groupCount }, (_, i) =>
      i < larger ? smaller + 1 : smaller,
    );
    for (let i = 0; i < groupCount; i += 1) groups.push([]);

    for (const learner of ordered) {
      let best = -1;
      for (let i = 0; i < groupCount; i += 1) {
        if (groups[i].length >= capacity[i]) continue;
        if (best === -1 || better(learner, groups[i], groups[best])) best = i;
      }
      groups[best].push(learner);
    }
  }

  function better(
    learner: PlacedLearner,
    a: PlacedLearner[],
    b: PlacedLearner[],
  ) {
    // Best selection score, then fewer members (report 5.7.4); the loop order
    // keeps the lower group number on a full tie (P0-06 C).
    let order: number;
    if (strategy === "balanced") order = compare(totalOf(a), totalOf(b));
    else {
      const gain = (members: PlacedLearner[]) =>
        members.reduce((s, m) => s + complementarity(learner, m), 0);
      order = gain(b) - gain(a);
    }
    return order < 0 || (order === 0 && a.length < b.length);
  }

  const proposed = groups.map((members, index) => {
    const total = totalOf(members);
    return {
      number: index + 1,
      members,
      total,
      mean: ratio(total.n, total.d * BigInt(members.length)),
      complementarity: groupComplementarity(members),
    };
  });
  let balance: Ratio | null = null;
  if (proposed.length > 0) {
    let max = proposed[0].mean;
    let min = proposed[0].mean;
    for (const g of proposed) {
      if (compare(g.mean, max) > 0) max = g.mean;
      if (compare(g.mean, min) < 0) min = g.mean;
    }
    balance = add(max, ratio(-min.n, min.d));
  }
  return {
    strategy,
    status: "proposed",
    maxGroupSize,
    groups: proposed,
    noData,
    balance,
    totalComplementarity: proposed.reduce((s, g) => s + g.complementarity, 0),
  };
}

export function percent(r: Ratio) {
  return `${Math.round(toNumber(r) * 100)}%`;
}
