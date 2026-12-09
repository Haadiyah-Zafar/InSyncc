import { useState } from "react";
import { NoClass, useTeacherClass } from "./TeacherLayout";
import {
  INSIGHTS,
  ITERATION,
  SAMPLE_TOPIC,
  TERMINATION,
  type ConceptCell,
} from "./samples";

const STATE_LABEL = {
  strong: "Strong",
  developing: "Developing",
  weak: "Weak",
  unassessed: "Unassessed",
} as const;

function Cell({ cell }: { cell: ConceptCell }) {
  if (cell.state === "unassessed" || cell.total === undefined)
    return <span className="concept-cell cell-unassessed">Unassessed</span>;
  const lowEvidence = cell.total < 2;
  return (
    <span className={`concept-cell cell-${cell.state}`}>
      <strong>
        {STATE_LABEL[cell.state]}
        {lowEvidence && " · low evidence"}
      </strong>
      <span className="mono caption">
        {cell.correct}/{cell.total} · {(cell.correct! / cell.total).toFixed(2)}
      </span>
    </span>
  );
}

// Design V1 "T07 Insights": students × concepts with exact fractions, quiz
// average, trend, an AI-written summary and a class-level proposal. Sample
// values until #39/#42. How many weak students trigger a class-level proposal
// is not decided; three is an example.
export function InsightsPage() {
  const { current } = useTeacherClass();
  const [proposal, setProposal] = useState<
    "pending" | "approved" | "dismissed"
  >("pending");
  if (!current) return <NoClass />;
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">Insights · {current.name} · current topic</p>
        <h1 className="display display-l">{SAMPLE_TOPIC}</h1>
      </header>
      <section className="card stack" aria-labelledby="matrix-title">
        <h2 id="matrix-title" className="display display-s">
          Students × concepts
        </h2>
        <p className="caption">
          Correct answers out of all answers on each concept, across every class
          the student is in
        </p>
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Student</th>
                <th scope="col">{ITERATION}</th>
                <th scope="col">{TERMINATION}</th>
                <th scope="col">Quiz average</th>
                <th scope="col">Trend</th>
              </tr>
            </thead>
            <tbody>
              {INSIGHTS.map((row) => (
                <tr key={row.name}>
                  <th scope="row" style={{ textTransform: "none" }}>
                    {row.name}
                  </th>
                  <td>
                    <Cell cell={row.iteration} />
                  </td>
                  <td>
                    <Cell cell={row.termination} />
                  </td>
                  <td className="mono">{row.quizAverage}</td>
                  <td>
                    <strong>{row.trend}</strong>
                    {row.trendDetail && (
                      <span
                        className="mono caption"
                        style={{ display: "block" }}
                      >
                        {row.trendDetail}
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="caption">
          Strong ≥ 0.70 · weak ≤ 0.50 · developing in between · fewer than two
          answers is low evidence. Average quiz accuracy is the mean of
          completed quizzes on this topic, not all answers pooled. Trend
          compares the two latest quizzes: a change of 0.10 or more either way.
        </p>
      </section>
      <div className="v1-grid">
        <section className="card stack" aria-labelledby="summary-title">
          <h2 id="summary-title" className="display display-s">
            Summary
          </h2>
          <p>
            Iteration is going well for four students. Termination and bounds is
            the weak spot: three students are weak on it and four are still
            developing. Mei hasn’t been assessed on this topic yet.
          </p>
          <p className="caption">
            Written by AI from the numbers in the table. The numbers themselves
            are calculated, not generated.
          </p>
        </section>
        <section
          className="card card-tutor stack"
          aria-labelledby="class-title"
        >
          <p className="eyebrow-v1">Class-level proposal · Teacher Assistant</p>
          <h2 id="class-title" className="display display-s">
            Revise termination and bounds with the class
          </h2>
          <p>
            Jordan, Noah and Omar are weak on termination and bounds. How many
            students it takes to raise this isn’t decided yet; three is an
            example.
          </p>
          {proposal === "pending" ? (
            <div className="row">
              <button
                type="button"
                className="b b-s b-pri"
                onClick={() => setProposal("approved")}
              >
                Approve
              </button>
              <button
                type="button"
                className="b b-s b-sec"
                onClick={() => setProposal("dismissed")}
              >
                Dismiss
              </button>
            </div>
          ) : (
            <p
              className={`banner ${proposal === "approved" ? "banner-success" : ""}`}
              role="status"
            >
              {proposal === "approved"
                ? "Approved. The Tutor Agent prepares a class revision of termination and bounds."
                : "Dismissed. Nothing changes for the class."}
            </p>
          )}
        </section>
        <section className="card stack" aria-labelledby="mistakes-title">
          <h2 id="mistakes-title" className="display display-s">
            Recurring mistakes
          </h2>
          <p>
            <strong>Loop runs one step too many</strong> · Noah, 3 of his last 5
            answers on termination and bounds
          </p>
          <p className="caption">
            Mistake types come from your approved list for each concept. Not set
            up yet for iteration.
          </p>
        </section>
      </div>
    </>
  );
}
