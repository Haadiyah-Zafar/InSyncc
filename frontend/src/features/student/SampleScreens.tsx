import { useState } from "react";
import { Link } from "react-router-dom";
import { WhiteboardPreview } from "../whiteboard/WhiteboardPreview";
import {
  EXAMPLE_CHANGES,
  EXAMPLE_CODE,
  EXAMPLE_NOTE,
  SAMPLE_PROGRESS,
  SAMPLE_QUIZZES,
} from "./samples";

const STATE_LABEL = {
  strong: "Strong",
  developing: "Developing",
  weak: "Practise this",
} as const;

function SessionTopics({ current }: { current: "scratch" | "example" }) {
  return (
    <nav className="session-topics" aria-label="Session topics">
      <p className="eyebrow-v1">This session</p>
      <Link
        to="/student/scratch"
        aria-current={current === "scratch" ? "page" : undefined}
      >
        Scratch board
        <span className="caption" style={{ display: "block" }}>
          Your own space
        </span>
      </Link>
      <Link
        to="/student/example"
        aria-current={current === "example" ? "page" : undefined}
      >
        01 · Loop tracing
        <span className="caption" style={{ display: "block" }}>
          {current === "example" ? "You are here" : "Opened"}
        </span>
      </Link>
      <p className="caption" style={{ padding: "4px 12px" }}>
        02 · Stopping a loop · Not opened
      </p>
      <p className="caption" style={{ padding: "4px 12px" }}>
        03 · Try it yourself · Not opened
      </p>
    </nav>
  );
}

// Design V1 "03 Scratch board": an empty personal board with the board tools.
export function ScratchBoard() {
  const [tutorOpen, setTutorOpen] = useState(false);
  return (
    <div className="v1">
      <header className="session-bar">
        <Link className="b b-s b-qui" to="/student">
          Exit session
        </Link>
        <span className="title">
          <strong>Scratch board</strong>
          <span className="caption">Only you can see this board</span>
        </span>
        <Link className="b b-s b-qui" to="/student/history">
          History
        </Link>
        <button
          type="button"
          className={`b b-s ${tutorOpen ? "b-pri" : "b-tut"}`}
          onClick={() => setTutorOpen(!tutorOpen)}
        >
          {tutorOpen ? "Tutor open" : "Ask tutor"}
        </button>
      </header>
      <div className="session-body">
        <SessionTopics current="scratch" />
        <section className="session-stage" aria-label="Scratch board">
          <WhiteboardPreview
            sessionView
            tutorOpen={tutorOpen}
            onOpenTutor={() => setTutorOpen(true)}
            onCloseTutor={() => setTutorOpen(false)}
          />
        </section>
      </div>
    </div>
  );
}

// Design V1 "05 Tutor suggestion": the suggestion sits in its own review card
// and nothing reaches the board before approval; an out-of-date suggestion
// cannot be approved. Each change is approved on its own here, because whether
// one approval may cover several changes is still open (design/README.md).
export function SuggestionExample() {
  const [note, setNote] = useState(EXAMPLE_NOTE);
  const [suggestedFor, setSuggestedFor] = useState(EXAMPLE_NOTE);
  const [approved, setApproved] = useState<string[]>([]);
  const [dismissed, setDismissed] = useState(false);
  const outOfDate = note !== suggestedFor;
  const pending = EXAMPLE_CHANGES.filter((c) => !approved.includes(c.id));
  return (
    <div className="v1">
      <header className="session-bar">
        <Link className="b b-s b-qui" to="/student">
          Exit session
        </Link>
        <span className="title">
          <strong>01 · Loop tracing</strong>
          <span className="caption">Only you can see this board</span>
        </span>
        <Link className="b b-s b-qui" to="/student/history">
          History
        </Link>
        <span className="b b-s b-pri" aria-hidden="true">
          Tutor open
        </span>
      </header>
      <div className="session-body">
        <SessionTopics current="example" />
        <section className="session-stage" aria-label="Lesson board">
          <div className="example-board">
            <article className="board-card">
              <p className="eyebrow-v1">Lesson · Follow total</p>
              <p>
                Each time round, n takes the next item and total adds it. What
                is total after the loop?
              </p>
            </article>
            <article className="board-card">
              <p className="eyebrow-v1">Code</p>
              <pre className="code-block">{EXAMPLE_CODE}</pre>
            </article>
            <article className="board-card board-card-you">
              <label className="eyebrow-v1" htmlFor="example-note">
                You · asked about
              </label>
              <textarea
                id="example-note"
                className="field"
                style={{ minHeight: 80 }}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </article>
            {EXAMPLE_CHANGES.filter((c) => approved.includes(c.id)).map((c) => (
              <article
                key={c.id}
                className="board-card board-card-tutor m-applied"
              >
                <p className="eyebrow-v1">Tutor · you approved</p>
                <pre
                  className="mono"
                  style={{ margin: 0, whiteSpace: "pre-wrap" }}
                >
                  {c.content}
                </pre>
              </article>
            ))}
          </div>
        </section>
        <aside className="side-panel" aria-labelledby="tutor-title">
          <h2 id="tutor-title" className="display display-s">
            Tutor
          </h2>
          <span className="chip chip-neutral">From your Loops notes</span>
          <div className="stack" style={{ gap: 4 }}>
            <p className="eyebrow-v1">You circled</p>
            <p className="caption">Code card · Your note</p>
            <p>
              <strong>Does the body run 3 times or 4?</strong>
            </p>
          </div>
          <p>
            Three times: once for each item in the list. total goes 0 → 3 → 8 →
            10, so it ends at 10. The line{" "}
            <span className="mono">total = 0</span> runs once, before the loop
            starts.
          </p>
          {!dismissed ? (
            <section
              className="card card-tutor stack suggestion-card m-suggest"
              aria-labelledby="changes-title"
            >
              <h3 id="changes-title" className="eyebrow-v1">
                Suggested board changes · {EXAMPLE_CHANGES.length}
              </h3>
              <ul className="list">
                {EXAMPLE_CHANGES.map((c) => (
                  <li key={c.id} className="list-item">
                    <span>
                      <strong>{c.title}</strong>
                      <span className="caption" style={{ display: "block" }}>
                        {c.detail}
                      </span>
                    </span>
                    {approved.includes(c.id) ? (
                      <span className="chip chip-success">On your board</span>
                    ) : (
                      <button
                        type="button"
                        className="b b-s b-tut"
                        disabled={outOfDate}
                        aria-label={`Approve: ${c.title}`}
                        onClick={() => setApproved([...approved, c.id])}
                      >
                        Approve
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {outOfDate && pending.length > 0 ? (
                <div className="banner banner-attention stack" role="status">
                  <p>
                    <strong>Out of date.</strong> Your note changed after this
                    was suggested, so Approve is off and nothing gets
                    overwritten.
                  </p>
                  <div>
                    <button
                      type="button"
                      className="b b-s b-sec"
                      onClick={() => setSuggestedFor(note)}
                    >
                      Get an updated suggestion
                    </button>
                  </div>
                </div>
              ) : (
                <p className="caption">
                  Approve the changes you want. Your board stays as it is unless
                  you approve.
                </p>
              )}
              {pending.length > 0 && (
                <div>
                  <button
                    type="button"
                    className="b b-s b-txt"
                    onClick={() => setDismissed(true)}
                  >
                    Dismiss
                  </button>
                </div>
              )}
            </section>
          ) : (
            <div className="banner stack" role="status">
              <p>
                <strong>Dismissed.</strong> Your board is unchanged, and the
                explanation stays here.
              </p>
              <div>
                <button
                  type="button"
                  className="b b-s b-txt"
                  onClick={() => setDismissed(false)}
                >
                  Show it again
                </button>
              </div>
            </div>
          )}
          <div className="row">
            <Link className="b b-s b-sec" to="/student/board">
              Ask a follow-up
            </Link>
            <Link className="b b-s b-txt" to="/student/board">
              Try a check question →
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}

// Student "My progress": strength per concept with exact fractions, from quiz
// answers (P0-05). Not drawn on the V1 canvas; built from the Home progress
// card. Sample values until #39/#42.
export function MyProgress() {
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">From your quizzes</p>
        <h1 className="display display-l">My progress</h1>
        <p className="muted-v1">
          Each concept shows your correct answers out of all your quiz answers
          on it.
        </p>
      </header>
      <div className="v1-grid">
        {SAMPLE_PROGRESS.map((p) => {
          const value = p.correct / p.total;
          return (
            <section
              key={p.concept}
              className="card stack"
              aria-label={p.concept}
            >
              <p className="eyebrow-v1">{p.topic}</p>
              <h2 className="display display-s">{p.concept}</h2>
              <p className="row" style={{ gap: 8 }}>
                <span className={`concept-cell cell-${p.state}`}>
                  <strong>{STATE_LABEL[p.state]}</strong>
                </span>
                <span className="mono">
                  {p.correct}/{p.total} · {value.toFixed(2)}
                </span>
              </p>
              <div className="bar">
                <span style={{ width: `${value * 100}%` }} />
              </div>
              {p.state !== "strong" && (
                <Link className="b b-s b-tut" to="/student/board">
                  Practise with the tutor
                </Link>
              )}
            </section>
          );
        })}
      </div>
      <section className="card stack" aria-labelledby="quiz-history">
        <h2 id="quiz-history" className="display display-s">
          Quizzes
        </h2>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Quiz</th>
              <th scope="col">Finished</th>
              <th scope="col">Accuracy</th>
              <th scope="col">Weighted score</th>
            </tr>
          </thead>
          <tbody>
            {SAMPLE_QUIZZES.map((q) => (
              <tr key={q.title}>
                <td>{q.title}</td>
                <td>{q.date}</td>
                <td className="mono">{q.accuracy}</td>
                <td className="mono">{q.weighted}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="caption">
          Strong is 0.70 or more, practise this is 0.50 or less. Weighted score
          counts Easy, Medium and Hard questions as 1, 2 and 3; accuracy counts
          every answer the same.
        </p>
      </section>
    </>
  );
}
