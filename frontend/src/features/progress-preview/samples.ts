import type {
  Interaction,
  QuizAnswer,
  QuizRecord,
  SupportEvent,
  TopicProgress,
} from "./model";
import { analyse } from "./model";

// One topic from the approved pilot syllabus (P0-01 §4) with its two concept
// units, as in the quiz preview. Learners, answers and mistake types are
// samples. The mistake types are not a teacher-approved list (P0-05 E).
export const TOPIC = "Loops";
export const ITERATION = "Iteration and state updates";
export const BOUNDS = "Termination and bounds";
export const CONCEPTS = [ITERATION, BOUNDS];
export const CLASS_NAME = "Sample class";

export const MISTAKES: Record<string, string> = {
  update_missing: "Loop variable not updated",
  wrong_accumulator: "Wrong running total",
  off_by_one: "Off-by-one in the range",
  wrong_stop: "Wrong stopping condition",
};
export const TAXONOMY: Record<string, string[]> = {
  [ITERATION]: ["update_missing", "wrong_accumulator"],
  [BOUNDS]: ["off_by_one", "wrong_stop"],
};

type Mark = "right" | string; // "right", or "wrong" plus an optional mistake type

/** One step of a learner's history, oldest first. */
export type Step =
  | {
      kind: "quiz";
      label: string;
      quiz: QuizRecord;
      interactions: Interaction[];
    }
  | { kind: "tutoring"; label: string; interaction: Interaction }
  | { kind: "support"; label: string; conceptId: string };

function quizStep(id: string, marks: [string, Mark[]][]): Step {
  const answers: QuizAnswer[] = [];
  const interactions: Interaction[] = [];
  for (const [conceptId, list] of marks)
    list.forEach((mark, index) => {
      const questionId = `${id}-${conceptId === ITERATION ? "it" : "bo"}${index + 1}`;
      const correct = mark === "right";
      answers.push({ questionId, conceptId, correct });
      interactions.push({
        interactionId: questionId,
        conceptId,
        kind: "quiz_answer",
        mistakeTypes: correct || mark === "wrong" ? [] : [mark],
      });
    });
  const number = id.replace(/\D/g, "");
  return {
    kind: "quiz",
    label: `Quiz ${number} completed`,
    quiz: { quizId: id, completed: true, answers },
    interactions,
  };
}

function tutoring(id: string, conceptId: string, mistake?: string): Step {
  return {
    kind: "tutoring",
    label: `Tutoring on ${conceptId}`,
    interaction: {
      interactionId: id,
      conceptId,
      kind: "tutoring",
      mistakeTypes: mistake ? [mistake] : [],
    },
  };
}

const R = "right";
const W = "wrong";

export type SampleLearner = {
  id: string;
  name: string;
  story: string;
  steps: Step[];
};

export const LEARNERS: SampleLearner[] = [
  {
    id: "sara",
    name: "Sara",
    story: "New learner: one short quiz so far.",
    steps: [quizStep("q1", [[ITERATION, [R]]])],
  },
  {
    id: "ali",
    name: "Ali",
    story: "Improving quiz after quiz, but Bounds is still exactly 0.50.",
    steps: [
      quizStep("q1", [
        [ITERATION, [R, R, W, W]],
        [BOUNDS, ["off_by_one", "wrong_stop"]],
      ]),
      quizStep("q2", [
        [ITERATION, [R, R, R, W]],
        [BOUNDS, [R, W]],
      ]),
      quizStep("q3", [
        [ITERATION, [R, R, R, R]],
        [BOUNDS, [R, R]],
      ]),
    ],
  },
  {
    id: "hina",
    name: "Hina",
    story: "Got extra tutoring on Bounds, then dropped two quizzes in a row.",
    steps: [
      quizStep("q1", [
        [ITERATION, [R, R, R, R, W]],
        [BOUNDS, [R, R, R, R, W]],
      ]),
      {
        kind: "support",
        label: "Teacher approved extra tutoring on Bounds",
        conceptId: BOUNDS,
      },
      tutoring("t1", BOUNDS),
      quizStep("q2", [
        [ITERATION, [R, R, R, R, W]],
        [BOUNDS, [R, R, W, "wrong_stop", W]],
      ]),
      quizStep("q3", [
        [ITERATION, [R, R, R, W, W]],
        [BOUNDS, [R, "off_by_one", "off_by_one", W, "off_by_one"]],
      ]),
    ],
  },
  {
    id: "bilal",
    name: "Bilal",
    story: "Scores well on Bounds but keeps asking the tutor about it.",
    steps: [
      quizStep("q1", [
        [ITERATION, [R, R, R, R, W]],
        [BOUNDS, [R, R, R, R, W]],
      ]),
      tutoring("t1", BOUNDS),
      tutoring("t2", BOUNDS),
      tutoring("t3", BOUNDS),
    ],
  },
  {
    id: "zara",
    name: "Zara",
    story:
      "Strong overall, but three wrong answers on Bounds in her last quiz.",
    steps: [
      quizStep("q1", [
        [ITERATION, [R, R, R, W, W]],
        [BOUNDS, [R, R, R, R, R]],
      ]),
      quizStep("q2", [
        [ITERATION, [R, R, R, R, W]],
        [BOUNDS, [R, R, W, W, W]],
      ]),
    ],
  },
  {
    id: "daniyal",
    name: "Daniyal",
    story: "Finding both concepts hard.",
    steps: [
      quizStep("q1", [
        [ITERATION, [R, W, "update_missing"]],
        [BOUNDS, [R, W, W]],
      ]),
      quizStep("q2", [
        [ITERATION, [R, R, W, "wrong_accumulator"]],
        [BOUNDS, [R, W, "off_by_one", W]],
      ]),
    ],
  },
];

/** The analysis after the first `count` steps of a learner's history. */
export function progressAt(
  learner: SampleLearner,
  count: number,
): TopicProgress {
  const quizzes: QuizRecord[] = [];
  const interactions: Interaction[] = [];
  const supports: SupportEvent[] = [];
  for (const step of learner.steps.slice(0, count)) {
    if (step.kind === "quiz") {
      quizzes.push(step.quiz);
      interactions.push(...step.interactions);
    } else if (step.kind === "tutoring") {
      interactions.push(step.interaction);
    } else {
      const last = quizzes[quizzes.length - 1];
      supports.push({
        conceptId: step.conceptId,
        afterQuizId: last ? last.quizId : null,
      });
    }
  }
  return analyse(TOPIC, CONCEPTS, quizzes, interactions, supports, TAXONOMY);
}

export function quizLabel(quizId: string): string {
  return `Quiz ${quizId.replace(/\D/g, "")}`;
}
