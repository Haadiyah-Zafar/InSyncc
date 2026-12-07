import { useState } from "react";
import { Button } from "../../components/Button";
import {
  MIN_ATTEMPTS,
  RECENT_INTERACTIONS,
  RULES,
  SEVERAL_LEARNERS,
  classRecommendations,
  evidenceKey,
  forLearner,
  frac,
  signedTwoDecimals,
  twoDecimals,
  type ConceptProgress,
  type Executor,
  type Mastery,
  type Recommendation,
  type TopicProgress,
  type Trend,
} from "./model";
import {
  CLASS_NAME,
  CONCEPTS,
  LEARNERS,
  MISTAKES,
  TOPIC,
  progressAt,
  quizLabel,
  type SampleLearner,
} from "./samples";
import "./progress-preview.css";

type Decision = "approved" | "dismissed";

const MASTERY_LABEL: Record<Mastery, string> = {
  unassessed: "Not assessed yet",
  weak: "Weak",
  developing: "Developing",
  strong: "Strong",
};
const MASTERY_RULE: Record<Mastery, string> = {
  unassessed: "No answers on this concept yet, so it is not labelled weak.",
  weak: "0.50 or below.",
  developing: "Above 0.50 and below 0.70.",
  strong: "0.70 or above.",
};
const EXECUTOR_LABEL: Record<Executor, string> = {
  teacher: "Teacher",
  tutor: "Tutor Agent",
  quiz: "Quiz Agent (draft for teacher review)",
  teacher_assistant: "Teacher Assistant Agent (proposal)",
};
const ARROW = { improving: "↑", stable: "→", declining: "↓" } as const;
const PRIORITY_ORDER = { high: 0, medium: 1, low: 2 } as const;

// Highest priority first for the teacher; rule order is kept within a priority.
function byPriority(items: Recommendation[]) {
  return [...items].sort(
    (a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority],
  );
}

function shortConcept(conceptId: string) {
  return conceptId.split(" ")[0];
}

function evidenceName(id: string): string {
  const learner = LEARNERS.find((l) => l.id === id || l.name === id);
  if (learner) return learner.name;
  const answer = /^q(\d+)-(it|bo)(\d+)$/.exec(id);
  if (answer)
    return `Quiz ${answer[1]}, ${answer[2] === "it" ? "Iteration" : "Bounds"} question ${answer[3]}`;
  if (/^t\d+$/.test(id)) return `Tutoring session ${id.slice(1)}`;
  return quizLabel(id);
}

function TrendText({ trend }: { trend: Trend | null }) {
  if (!trend) return <>No trend yet (needs two quizzes)</>;
  const word = trend.direction[0].toUpperCase() + trend.direction.slice(1);
  return (
    <>
      <span aria-hidden="true">{ARROW[trend.direction]} </span>
      {word} ({signedTwoDecimals(trend.change)},{" "}
      {quizLabel(trend.previousQuizId)} to {quizLabel(trend.latestQuizId)})
    </>
  );
}

function ConceptCard({ concept }: { concept: ConceptProgress }) {
  const accuracy =
    concept.attempted > 0
      ? `${concept.correct}/${concept.attempted} = ${twoDecimals(frac(concept.correct, concept.attempted))}`
      : "No answers yet";
  return (
    <article
      className={`concept-card ${concept.mastery}`}
      aria-labelledby={`concept-${shortConcept(concept.conceptId)}`}
    >
      <header>
        <h3 id={`concept-${shortConcept(concept.conceptId)}`}>
          {concept.conceptId}
        </h3>
        <span className={`mastery-tag ${concept.mastery}`}>
          {MASTERY_LABEL[concept.mastery]}
        </span>
      </header>
      <dl className="concept-facts">
        <div>
          <dt>Concept accuracy</dt>
          <dd>{accuracy}</dd>
        </div>
        <div>
          <dt>Trend</dt>
          <dd>
            <TrendText trend={concept.trend} />
          </dd>
        </div>
      </dl>
      <p className="concept-rule">{MASTERY_RULE[concept.mastery]}</p>
      <ul className="signal-list">
        {concept.lowEvidence && (
          <li className="signal info">
            Low evidence: fewer than {MIN_ATTEMPTS} answers, so no
            recommendation is made from this state.
          </li>
        )}
        {concept.quizWarning && (
          <li className="signal warn">
            Quiz warning: two or more wrong answers in{" "}
            {quizLabel(concept.warningQuizId as string)}. Shown as a warning
            only; it does not change the state.
          </li>
        )}
        {concept.recurringMistakes.map((mistake) => (
          <li className="signal alert" key={mistake.mistakeType}>
            Recurring mistake: {MISTAKES[mistake.mistakeType]} in{" "}
            {mistake.occurrences} of the last {RECENT_INTERACTIONS}{" "}
            interactions.
          </li>
        ))}
        {concept.recentTutoringIds.length > 0 && (
          <li className="signal info">
            Tutoring: {concept.recentTutoringIds.length} of the last{" "}
            {concept.recentInteractionIds.length} interactions.
          </li>
        )}
        {concept.decliningAfterSupport && (
          <li className="signal alert">
            Declined in two quizzes in a row after extra support.
          </li>
        )}
      </ul>
    </article>
  );
}

function TopicSummary({ progress }: { progress: TopicProgress }) {
  return (
    <dl className="topic-summary">
      <div>
        <dt>Completed quizzes</dt>
        <dd>{progress.completedQuizzes}</dd>
      </div>
      <div>
        <dt>Average quiz accuracy</dt>
        <dd>
          {progress.averageAccuracy
            ? twoDecimals(progress.averageAccuracy)
            : "No quizzes yet"}
        </dd>
      </div>
      <div>
        <dt>Latest quiz accuracy</dt>
        <dd>
          {progress.latestAccuracy
            ? twoDecimals(progress.latestAccuracy)
            : "No quizzes yet"}
        </dd>
      </div>
      <div>
        <dt>Topic trend</dt>
        <dd>
          <TrendText trend={progress.trend} />
        </dd>
      </div>
    </dl>
  );
}

function RecommendationCard({
  item,
  decision,
  onDecide,
}: {
  item: Recommendation;
  decision: Decision | undefined;
  onDecide: (decision: Decision) => void;
}) {
  const rule = RULES[item.row];
  return (
    <li className={`rec-card ${decision ?? "pending"}`}>
      <div className="rec-top">
        <span className={`priority-tag ${item.priority}`}>
          {item.priority[0].toUpperCase() + item.priority.slice(1)} priority
        </span>
        <span className="rec-status">
          {decision === "approved"
            ? "Approved"
            : decision === "dismissed"
              ? "Dismissed"
              : "Pending"}
        </span>
      </div>
      <p className="rec-action">
        {item.action}: <strong>{item.conceptId}</strong>
      </p>
      <dl className="rec-facts">
        <div>
          <dt>Why</dt>
          <dd>
            Rule {item.row}, {rule.condition.toLowerCase()}
            {(item.row === 1 || item.row === 7) &&
              " (threshold as recorded 8 Nov 2026)"}
          </dd>
        </div>
        <div>
          <dt>Who acts</dt>
          <dd>{EXECUTOR_LABEL[item.executor]}</dd>
        </div>
        <div>
          <dt>Evidence</dt>
          <dd>{item.evidence.map(evidenceName).join("; ")}</dd>
        </div>
      </dl>
      {decision === undefined ? (
        <div className="rec-actions">
          <Button onClick={() => onDecide("approved")}>Approve</Button>
          <Button
            className="rec-secondary"
            onClick={() => onDecide("dismissed")}
          >
            Dismiss
          </Button>
        </div>
      ) : (
        <p className="rec-result" role="status">
          {decision === "approved"
            ? `In the full system this goes to the ${EXECUTOR_LABEL[item.executor]} through the LangGraph router. That step is not part of this preview.`
            : "No learning activity. It stays on the dashboard for reference and does not come back for the same evidence."}
        </p>
      )}
    </li>
  );
}

function TeacherPanel({
  items,
  decisions,
  decide,
  heading,
  empty,
}: {
  items: Recommendation[];
  decisions: Record<string, Decision>;
  decide: (key: string, decision: Decision) => void;
  heading: string;
  empty: string;
}) {
  return (
    <section aria-label={heading}>
      <h2 className="panel-heading">{heading}</h2>
      {items.length === 0 ? (
        <p className="progress-note">{empty}</p>
      ) : (
        <ul className="rec-list">
          {items.map((item) => {
            const key = evidenceKey(item);
            return (
              <RecommendationCard
                key={key}
                item={item}
                decision={decisions[key]}
                onDecide={(decision) => decide(key, decision)}
              />
            );
          })}
        </ul>
      )}
    </section>
  );
}

function History({
  learner,
  count,
  setCount,
}: {
  learner: SampleLearner;
  count: number;
  setCount: (count: number) => void;
}) {
  const total = learner.steps.length;
  return (
    <section className="history-card" aria-labelledby="history-heading">
      <div className="history-head">
        <h2 id="history-heading">{learner.name}’s history</h2>
        <p className="progress-note" aria-live="polite">
          Showing {count} of {total} {total === 1 ? "event" : "events"}
        </p>
      </div>
      <ol className="history-steps">
        {learner.steps.map((step, index) => (
          <li
            key={step.label + index}
            className={index < count ? "done" : "later"}
          >
            {step.label}
            {index >= count && (
              <span className="progress-visually-hidden"> (not shown yet)</span>
            )}
          </li>
        ))}
      </ol>
      <div className="history-actions">
        <Button
          className="rec-secondary"
          onClick={() => setCount(0)}
          disabled={count === 0}
        >
          Start
        </Button>
        <Button
          className="rec-secondary"
          onClick={() => setCount(count - 1)}
          disabled={count === 0}
        >
          Back
        </Button>
        <Button onClick={() => setCount(count + 1)} disabled={count === total}>
          Next event
        </Button>
      </div>
    </section>
  );
}

export function ProgressPreview() {
  const [learnerId, setLearnerId] = useState(LEARNERS[1].id);
  const learner = LEARNERS.find((l) => l.id === learnerId) as SampleLearner;
  const [counts, setCounts] = useState<Record<string, number>>({});
  const count = counts[learner.id] ?? learner.steps.length;
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});

  const progress = progressAt(learner, count);
  const recommendations = byPriority(forLearner(learner.name, progress));
  const everyone = Object.fromEntries(
    LEARNERS.map((l) => [l.name, progressAt(l, l.steps.length)]),
  );
  const classItems = classRecommendations(CLASS_NAME, everyone);
  const decide = (key: string, decision: Decision) =>
    setDecisions((current) => ({ ...current, [key]: decision }));

  return (
    <div className="progress-page">
      <header className="progress-heading">
        <div>
          <p className="eyebrow">Progress and recommendations</p>
          <h1>From quiz results to the teacher’s next step.</h1>
          <p>
            The Progress Agent turns a learner’s quizzes and tutoring into
            concept states, trends and recurring mistakes. The Teacher Assistant
            Agent turns that into recommendations. The teacher decides.
          </p>
        </div>
        <span className="progress-tag">Interactive preview</span>
      </header>
      <p className="progress-notice">
        Sample learners on the {TOPIC} topic · Calculated with the approved
        progress and recommendation rules · No live agents or AI-written text ·
        Mistake types are samples, not a teacher-approved list · Nothing is
        saved after you leave or reload this page.
      </p>

      <div className="learner-switch" role="group" aria-label="Sample learner">
        {LEARNERS.map((item) => (
          <Button
            key={item.id}
            aria-pressed={item.id === learner.id}
            onClick={() => setLearnerId(item.id)}
          >
            {item.name}
          </Button>
        ))}
      </div>
      <p className="learner-story">{learner.story}</p>

      <div className="progress-layout">
        <div className="progress-main">
          <History
            learner={learner}
            count={count}
            setCount={(next) =>
              setCounts((current) => ({ ...current, [learner.id]: next }))
            }
          />
          <section className="progress-card" aria-labelledby="analysis-heading">
            <h2 id="analysis-heading">Progress Agent analysis</h2>
            <TopicSummary progress={progress} />
            <p className="progress-note">
              Average quiz accuracy is the mean of each quiz’s accuracy. It is
              not the pooled score used for grouping.
            </p>
            <div className="concept-grid">
              {progress.concepts.map((concept) => (
                <ConceptCard key={concept.conceptId} concept={concept} />
              ))}
            </div>
          </section>
        </div>
        <aside className="progress-panel">
          <TeacherPanel
            heading={`Recommendations for ${learner.name}`}
            items={recommendations}
            decisions={decisions}
            decide={decide}
            empty="No recommendation. There is not enough evidence yet, or no rule applies."
          />
        </aside>
      </div>

      <section
        className="progress-card class-card"
        aria-labelledby="class-heading"
      >
        <h2 id="class-heading">Across the sample class</h2>
        <p className="progress-note">
          Uses every sample learner’s full history. A class-level recommendation
          needs {SEVERAL_LEARNERS} or more learners who are weak on the same
          concept with at least {MIN_ATTEMPTS} answers.
        </p>
        <table className="class-table">
          <thead>
            <tr>
              <th scope="col">Concept</th>
              <th scope="col">Weak learners</th>
            </tr>
          </thead>
          <tbody>
            {CONCEPTS.map((conceptId) => {
              const names = Object.keys(everyone)
                .sort()
                .filter((name) => {
                  const item = everyone[name].concepts.find(
                    (c) => c.conceptId === conceptId,
                  ) as ConceptProgress;
                  return (
                    item.mastery === "weak" && item.attempted >= MIN_ATTEMPTS
                  );
                });
              return (
                <tr key={conceptId}>
                  <td>{conceptId}</td>
                  <td>
                    {names.length} {names.length > 0 && `(${names.join(", ")})`}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <TeacherPanel
          heading="Class-level recommendations"
          items={classItems}
          decisions={decisions}
          decide={decide}
          empty="No concept is weak for enough learners."
        />
      </section>

      <details className="rules-card">
        <summary>How the rules work</summary>
        <table className="rules-table">
          <thead>
            <tr>
              <th scope="col">Rule</th>
              <th scope="col">When</th>
              <th scope="col">Recommendation</th>
              <th scope="col">Who acts</th>
              <th scope="col">Priority</th>
            </tr>
          </thead>
          <tbody>
            {Object.values(RULES).map((rule) => (
              <tr key={rule.row}>
                <td>{rule.row}</td>
                <td>{rule.condition}</td>
                <td>{rule.action}</td>
                <td>{EXECUTOR_LABEL[rule.executor]}</td>
                <td>{rule.priority}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="progress-note">
          The first matching rule wins for each concept; rules 1 and 2 are shown
          together. Rules 3, 4, 6 and 7 need at least {MIN_ATTEMPTS} answers. A
          quiz warning alone never makes a recommendation. Every recommendation
          starts pending and does nothing until the teacher approves it.
        </p>
      </details>
    </div>
  );
}
