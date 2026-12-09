import { useState } from "react";
import { initials } from "../student/useLoad";
import { NoClass, useTeacherClass } from "./TeacherLayout";
import {
  DRAFTS,
  GROUP_MEANS,
  NEEDED_NOW,
  PROPOSED_GROUPS,
  RECOMMENDATIONS,
  SAMPLE_TOPIC,
  UNPLACED,
  type ReviewQuestion,
} from "./samples";

// Design V1 "T02 Recommendations": evidence with exact fractions, what happens
// on approval and who carries it out. Approve / Dismiss (P0-05). Sample values
// until #40/#41/#43; decisions stay on this page.
export function RecommendationsPage() {
  const { current } = useTeacherClass();
  const [selected, setSelected] = useState(0);
  const [decided, setDecided] = useState<
    Record<number, "approved" | "dismissed">
  >({});
  if (!current) return <NoClass />;
  const waiting = RECOMMENDATIONS.filter((_, i) => !decided[i]).length;
  const rec = RECOMMENDATIONS[selected]!;
  const decision = decided[selected];
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">
          Review · {current.name} · from the progress analysis
        </p>
        <h1 className="display display-l">Recommendations</h1>
      </header>
      <div className="split split-left">
        <section className="stack" aria-label="Waiting recommendations">
          <p className="eyebrow-v1">
            {waiting
              ? `${waiting} waiting · oldest first`
              : "All done · nothing waiting"}
          </p>
          {RECOMMENDATIONS.map((r, i) => {
            const d = decided[i];
            return (
              <button
                key={r.who}
                type="button"
                className="pick-row"
                aria-pressed={i === selected}
                onClick={() => setSelected(i)}
              >
                <span className="row" style={{ gap: 8 }}>
                  <strong>{r.who}</strong>
                  <span
                    className={`chip ${d === "approved" ? "chip-success" : d ? "chip-neutral" : r.old ? "chip-attention" : "chip-tutor"}`}
                  >
                    {d === "approved"
                      ? "Approved"
                      : d === "dismissed"
                        ? "Dismissed"
                        : r.old
                          ? "Waiting over a day"
                          : "Waiting for you"}
                  </span>
                </span>
                <span className="caption">
                  {r.why} · {r.concept}
                </span>
                <span className="caption">{r.age}</span>
              </button>
            );
          })}
        </section>
        <article className="card stack" aria-live="polite">
          <p className="row" style={{ gap: 8 }}>
            <span
              className={`chip ${rec.priority === "High" ? "chip-danger" : "chip-attention"}`}
            >
              {rec.priority} priority
            </span>
            <span className="caption">
              {rec.why} · {rec.age}
            </span>
          </p>
          <h2 className="display display-m">
            {rec.who} · {rec.concept}
          </h2>
          <div className="stack" style={{ gap: 8 }}>
            <p className="eyebrow-v1">Evidence</p>
            <ul className="list">
              {rec.evidence.map((e) => (
                <li key={e} className="list-item">
                  {e}
                </li>
              ))}
            </ul>
            <p className="caption">
              Numbers come from saved answers and are calculated the same way
              every time. Only the wording is written by AI.
            </p>
          </div>
          <div className="banner banner-teacher stack" style={{ gap: 4 }}>
            <p className="eyebrow-v1">If you approve</p>
            <strong>{rec.action}</strong>
            <span className="caption">Carried out by: {rec.carriedOutBy}</span>
          </div>
          {!decision && (
            <>
              <div className="row">
                <button
                  type="button"
                  className="b b-pri"
                  onClick={() =>
                    setDecided({ ...decided, [selected]: "approved" })
                  }
                >
                  Approve
                </button>
                <button
                  type="button"
                  className="b b-sec"
                  onClick={() =>
                    setDecided({ ...decided, [selected]: "dismissed" })
                  }
                >
                  Dismiss
                </button>
              </div>
              <p className="caption">
                While it waits, nothing happens for the student. Dismissing is
                final for this evidence; new evidence can raise a new
                recommendation.
              </p>
            </>
          )}
          {decision === "approved" && (
            <p className="banner banner-success" role="status">
              <strong>Approved.</strong> Sent to {rec.carriedOutBy}.
            </p>
          )}
          {decision === "dismissed" && (
            <p className="banner" role="status">
              <strong>Dismissed.</strong> Nothing will happen for the student,
              and this won’t come back for the same evidence.
            </p>
          )}
        </article>
      </div>
    </>
  );
}

const LEVEL_WEIGHT = { Easy: 1, Medium: 2, Hard: 3 } as const;

// One question with Approve / Edit (new version) / Reject (P0-04). The correct
// answer is visible to the teacher only.
function QuestionReview({
  question,
  heading,
  urgent,
}: {
  question: ReviewQuestion;
  heading: string;
  urgent?: boolean;
}) {
  const [state, setState] = useState<
    "pending" | "editing" | "approved" | "rejected"
  >("pending");
  const [text, setText] = useState(question.text);
  const [version, setVersion] = useState(1);
  return (
    <article className={`card stack ${urgent ? "card-tutor" : ""}`}>
      <p className="row" style={{ gap: 8 }}>
        <span className={`chip ${urgent ? "chip-tutor" : "chip-neutral"}`}>
          {urgent ? "Needed now" : "Draft"}
        </span>
        <strong>{heading}</strong>
        <span className="caption">
          {question.level} (weight {LEVEL_WEIGHT[question.level]}) · concept:{" "}
          {question.concept} · v{version}
        </span>
      </p>
      {state === "editing" ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            setVersion(version + 1);
            setState("approved");
          }}
        >
          <label className="stack" style={{ gap: 6 }}>
            <strong>Question text</strong>
            <textarea
              className="field"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </label>
          <p className="caption">
            Saving makes version {version + 1}. Students only ever see an
            approved version.
          </p>
          <div className="row">
            <button
              type="submit"
              className="b b-s b-pri"
              disabled={!text.trim()}
            >
              Save as v{version + 1} and approve
            </button>
            <button
              type="button"
              className="b b-s b-txt"
              onClick={() => {
                setText(question.text);
                setState("pending");
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <p className="body-l">{text}</p>
      )}
      <ol className="list" aria-label="Options">
        {question.options.map((option, i) => (
          <li
            key={option}
            className={`list-item ${i === question.correct ? "is-correct" : ""}`}
          >
            <span>
              {String.fromCharCode(65 + i)}. {option}
            </span>
            {i === question.correct && (
              <span className="caption">
                Correct answer · hidden from students
              </span>
            )}
          </li>
        ))}
      </ol>
      {state === "pending" && (
        <div className="row">
          <button
            type="button"
            className="b b-s b-pri"
            onClick={() => setState("approved")}
          >
            Approve
          </button>
          <button
            type="button"
            className="b b-s b-sec"
            onClick={() => setState("editing")}
          >
            Edit
          </button>
          <button
            type="button"
            className="b b-s b-txt"
            onClick={() => setState("rejected")}
          >
            Reject
          </button>
        </div>
      )}
      {state === "approved" && (
        <p className="banner banner-success" role="status">
          <strong>Approved.</strong>{" "}
          {urgent
            ? "It goes to the waiting student as their next question."
            : `Version ${version} is in the quiz.`}
        </p>
      )}
      {state === "rejected" && (
        <p className="banner" role="status">
          <strong>Rejected and discarded.</strong>{" "}
          {urgent
            ? "The student’s answers so far stay saved."
            : "Students never see it."}
        </p>
      )}
    </article>
  );
}

// Design V1 "T03 Quiz question review". Sample values until #33/#35. What a
// student waiting mid-quiz sees is still open (Q05).
export function QuestionsPage() {
  const { current } = useTeacherClass();
  if (!current) return <NoClass />;
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">
          Review · {current.name} · AI-drafted questions
        </p>
        <h1 className="display display-l">Quiz questions</h1>
      </header>
      <section className="stack" aria-label="Needed now">
        <p className="banner banner-attention">
          <strong>Generated during {NEEDED_NOW.student}’s attempt</strong> ·{" "}
          {NEEDED_NOW.quiz} · question {NEEDED_NOW.number} of 10. Priya is
          waiting. No approved {NEEDED_NOW.level} question was left for this
          concept, and no nearby level had one either. Her answers so far are
          saved.
        </p>
        <QuestionReview
          question={NEEDED_NOW}
          heading={`Question ${NEEDED_NOW.number}`}
          urgent
        />
      </section>
      <section className="stack" aria-labelledby="thursday-quiz">
        <h2 id="thursday-quiz" className="display display-s">
          For Thursday’s quiz
        </h2>
        <p className="muted-v1">
          Loops lab quiz · 10 questions set by you · 8 approved, 2 to review
        </p>
        {DRAFTS.map((q) => (
          <QuestionReview
            key={q.id}
            question={q}
            heading={`Question ${q.number}`}
          />
        ))}
      </section>
    </>
  );
}

// Design V1 "T04 Group proposal": balanced groups from topic scores; the
// student with no data is placed by the teacher. Approve / Edit (P0-06).
// Balanced vs strength-based grouping is still open; this shows balanced.
export function GroupsPage() {
  const { current } = useTeacherClass();
  const [placement, setPlacement] = useState("");
  const [state, setState] = useState<"pending" | "editing" | "approved">(
    "pending",
  );
  if (!current) return <NoClass />;
  const placed = placement === "0";
  const fullChoice = placement === "1" || placement === "2";
  const groups = PROPOSED_GROUPS.map((g, i) => ({
    ...g,
    members:
      placed && i === 0
        ? [...g.members, { name: UNPLACED, score: "no data" }]
        : g.members,
    mean:
      placed && i === 0
        ? `${GROUP_MEANS[i]} (Mei not counted)`
        : GROUP_MEANS[i],
  }));
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">
          Loops lab · Thu 10 Dec · from the Teacher Assistant
        </p>
        <h1 className="display display-l">Group proposal</h1>
        <p className="row" style={{ gap: 8 }}>
          <span className="chip chip-neutral">
            Balanced groups · 3 groups of 3 · sizes differ by at most one
          </span>
          {state === "approved" ? (
            <span className="chip chip-success">Approved</span>
          ) : (
            !placed && (
              <span className="chip chip-attention">1 student to place</span>
            )
          )}
        </p>
        <p className="caption">
          Score = correct answers out of all answers on {SAMPLE_TOPIC}, across
          every class. Each student, highest score first, goes to the open group
          with the lowest total.
        </p>
      </header>
      <div className="v1-grid">
        {groups.map((g) => (
          <section key={g.name} className="card stack" aria-label={g.name}>
            <h2 className="display display-s">{g.name}</h2>
            <p className="caption">
              {g.members.length} students · mean {g.mean}
            </p>
            <ul className="list">
              {g.members.map((m) => (
                <li key={m.name} className="list-item">
                  <span className="row" style={{ gap: 8 }}>
                    <span className="avatar" aria-hidden="true">
                      {initials(m.name)}
                    </span>
                    {m.name}
                  </span>
                  <span className="mono caption">{m.score}</span>
                </li>
              ))}
              {g.members.length < 3 && (
                <li className="list-item caption">Open place</li>
              )}
            </ul>
          </section>
        ))}
      </div>
      {!placed && state !== "approved" && (
        <section
          className="card stack card-tutor"
          aria-label="Student to place"
        >
          <p className="row" style={{ gap: 8 }}>
            <span className="avatar" aria-hidden="true">
              {initials(UNPLACED)}
            </span>
            <strong>{UNPLACED} · no data yet</strong>
          </p>
          <p className="muted-v1">
            Mei hasn’t answered anything on this topic, so she isn’t treated as
            weak. You choose her group.
          </p>
          <label className="stack" style={{ gap: 6, maxWidth: 320 }}>
            <strong>Place in</strong>
            <select
              className="field"
              value={placement}
              onChange={(e) => setPlacement(e.target.value)}
            >
              <option value="">Choose a group</option>
              <option value="0">Group Oak · 1 open</option>
              <option value="1">Group Pine (full)</option>
              <option value="2">Group Maple (full)</option>
            </select>
          </label>
          {fullChoice && (
            <p className="banner banner-danger" role="alert">
              That group is full. Group Pine and Group Maple already have 3
              students. Put Mei in Group Oak, or edit the groups first.
            </p>
          )}
        </section>
      )}
      {state === "editing" && (
        <div className="banner banner-teacher stack" role="status">
          <p>
            <strong>Editing groups.</strong> Move a student to another group, or
            start an empty group by hand. A student can only be in one group per
            session.
          </p>
          <div>
            <button
              type="button"
              className="b b-s b-sec"
              onClick={() => setState("pending")}
            >
              Done editing
            </button>
          </div>
        </div>
      )}
      {state === "pending" && (
        <div className="stack">
          <div className="row">
            <button
              type="button"
              className="b b-pri"
              disabled={!placed}
              onClick={() => setState("approved")}
            >
              Approve groups
            </button>
            <button
              type="button"
              className="b b-sec"
              onClick={() => setState("editing")}
            >
              Edit
            </button>
          </div>
          <p className="caption">
            Students get access only after you approve. You can still edit until
            the session starts; then groups are fixed.
          </p>
        </div>
      )}
      {state === "approved" && (
        <p className="banner banner-success" role="status">
          <strong>Groups approved.</strong> Students see their group when the
          Loops lab starts on Thursday.
        </p>
      )}
    </>
  );
}
