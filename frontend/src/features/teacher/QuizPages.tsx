import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/insync";
import { useLoad } from "../student/useLoad";
import { NoClass, useTeacherClass } from "./TeacherLayout";
import { QUIZZES, type QuizSummary } from "./samples";

const STATUS_CHIP: Record<QuizSummary["status"], string> = {
  "In review": "chip-tutor",
  Open: "chip-success",
  "Needs retry": "chip-danger",
  Drafting: "chip-neutral",
  Closed: "chip-neutral",
};

// Design V1 "T09 Quizzes": in review, open, failed draft, closed. Sample
// values until #33-#38. Who takes a quiz is the whole class for now (Q12).
export function QuizzesPage() {
  const { current } = useTeacherClass();
  const [selected, setSelected] = useState(0);
  const [retried, setRetried] = useState(false);
  if (!current) return <NoClass />;
  const quizzes = QUIZZES.map((q) =>
    q.retry && retried
      ? {
          ...q,
          status: "Drafting" as const,
          sub: "Trying again now",
          questions: "Being drafted",
          retry: false,
          body: "The Quiz Agent is drafting this again. When it’s done the questions come to you for review; nothing is visible to students before that.",
        }
      : q,
  );
  const quiz = quizzes[selected]!;
  return (
    <>
      <header className="row" style={{ alignItems: "flex-end" }}>
        <div className="stack" style={{ gap: 4, marginRight: "auto" }}>
          <p className="eyebrow-v1">
            {current.name} · drafts, review and results
          </p>
          <h1 className="display display-l">Quizzes</h1>
          <p className="muted-v1">
            Write questions yourself or ask the Quiz Agent for drafts. Every AI
            draft comes to you for review.
          </p>
        </div>
        <Link className="b b-pri" to="/teacher/quizzes/new">
          New quiz
        </Link>
      </header>
      <div className="split split-left">
        <section className="stack" aria-label="Quizzes">
          {quizzes.map((q, i) => (
            <button
              key={q.title}
              type="button"
              className="pick-row"
              aria-pressed={i === selected}
              onClick={() => setSelected(i)}
            >
              <span className="row" style={{ gap: 8 }}>
                <strong>{q.title}</strong>
                <span className={`chip ${STATUS_CHIP[q.status]}`}>
                  {q.status}
                </span>
              </span>
              <span className="caption">{q.sub}</span>
            </button>
          ))}
        </section>
        <article className="card stack" aria-live="polite">
          <span className={`chip ${STATUS_CHIP[quiz.status]}`}>
            {quiz.status}
          </span>
          <h2 className="display display-m">{quiz.title}</h2>
          <dl className="facts">
            <div>
              <dt>Questions</dt>
              <dd>{quiz.questions}</dd>
            </div>
            <div>
              <dt>Per attempt</dt>
              <dd>{quiz.perAttempt}</dd>
            </div>
            <div>
              <dt>Attempts</dt>
              <dd>One each · you can reopen for a student</dd>
            </div>
          </dl>
          <p>{quiz.body}</p>
          <div className="row">
            {quiz.review && (
              <Link className="b b-s b-pri" to="/teacher/questions">
                Review questions
              </Link>
            )}
            {quiz.retry && (
              <>
                <button
                  type="button"
                  className="b b-s b-pri"
                  onClick={() => setRetried(true)}
                >
                  Try again
                </button>
                <Link className="b b-s b-sec" to="/teacher/quizzes/new">
                  Write them yourself
                </Link>
              </>
            )}
            {quiz.results && (
              <Link className="b b-s b-sec" to="/teacher/insights">
                See results in insights
              </Link>
            )}
          </div>
          <p className="caption">
            Who takes it: the whole class for now. Assigning a quiz to
            particular students or groups is still to be decided (Q12).
          </p>
        </article>
      </div>
    </>
  );
}

type Written = { text: string; concept: string; level: string };

// Design V1 "T10 New quiz". Topics and concepts are the class's real ones
// (#23); drafting is a sample until the Quiz Agent (#33) exists.
export function NewQuizPage() {
  const { current } = useTeacherClass();
  const [topics] = useLoad(
    () => (current ? api.topics(current.class_id) : Promise.resolve([])),
    [current?.class_id],
  );
  const [title, setTitle] = useState("Loops practice quiz");
  const [topicId, setTopicId] = useState("");
  const [concepts] = useLoad(
    () => (topicId ? api.concepts(topicId) : Promise.resolve([])),
    [topicId],
  );
  const [chosen, setChosen] = useState<string[]>([]);
  const [perAttempt, setPerAttempt] = useState(10);
  const [source, setSource] = useState<"agent" | "own">("agent");
  const [stage, setStage] = useState<
    "settings" | "drafting" | "drafted" | "writing"
  >("settings");
  const [written, setWritten] = useState<Written[]>([]);
  if (!current) return <NoClass />;
  const topicName =
    topics.state === "ready"
      ? topics.data.find((t) => t.topic_id === topicId)?.name
      : undefined;
  const conceptNames =
    concepts.state === "ready" ? concepts.data.map((c) => c.name) : [];
  const ready = title.trim() && topicId && chosen.length > 0;

  function go(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    if (source === "own") {
      setStage("writing");
      return;
    }
    setStage("drafting");
    window.setTimeout(() => setStage("drafted"), 1600);
  }

  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">{current.name} · quiz setup</p>
        <h1 className="display display-l">New quiz</h1>
      </header>
      <div className="split">
        <div className="stack">
          {stage === "settings" && (
            <form className="card stack" onSubmit={go} aria-label="Settings">
              <h2 className="display display-s">Settings</h2>
              <label className="stack" style={{ gap: 6 }}>
                <strong>Title</strong>
                <input
                  className="field"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              <label className="stack" style={{ gap: 6 }}>
                <strong>Topic</strong>
                <select
                  className="field"
                  value={topicId}
                  onChange={(e) => {
                    setTopicId(e.target.value);
                    setChosen([]);
                  }}
                >
                  <option value="">Choose a topic</option>
                  {topics.state === "ready" &&
                    topics.data.map((t) => (
                      <option key={t.topic_id} value={t.topic_id}>
                        {t.name}
                      </option>
                    ))}
                </select>
              </label>
              {!topicId ? (
                <p className="caption">
                  Choose a topic first. The quiz only uses material from that
                  topic.
                </p>
              ) : (
                <fieldset
                  className="stack"
                  style={{ gap: 6, border: 0, padding: 0 }}
                >
                  <legend>
                    <strong>Concepts to cover</strong>
                  </legend>
                  {conceptNames.map((name) => (
                    <label key={name} className="row" style={{ gap: 8 }}>
                      <input
                        type="checkbox"
                        checked={chosen.includes(name)}
                        onChange={(e) =>
                          setChosen(
                            e.target.checked
                              ? [...chosen, name]
                              : chosen.filter((c) => c !== name),
                          )
                        }
                      />
                      {name}
                    </label>
                  ))}
                  {conceptNames.length > 0 && !chosen.length && (
                    <p className="caption">Pick at least one concept.</p>
                  )}
                  {concepts.state === "ready" && !conceptNames.length && (
                    <p className="caption">
                      This topic has no concepts yet. Add them on Class.
                    </p>
                  )}
                </fieldset>
              )}
              <label className="stack" style={{ gap: 6, maxWidth: 200 }}>
                <strong>Questions per attempt</strong>
                <input
                  className="field"
                  type="number"
                  min={1}
                  max={50}
                  value={perAttempt}
                  onChange={(e) => setPerAttempt(Number(e.target.value))}
                />
              </label>
              <p className="caption">
                Each student answers this many. Difficulty adapts as they go, so
                keep more questions in the bank than this.
              </p>
              <fieldset
                className="stack"
                style={{ gap: 8, border: 0, padding: 0 }}
              >
                <legend>
                  <strong>Where the questions come from</strong>
                </legend>
                <label className="option">
                  <input
                    type="radio"
                    name="source"
                    checked={source === "agent"}
                    onChange={() => setSource("agent")}
                  />
                  <span>
                    <strong>Ask the Quiz Agent for drafts</strong>
                    <span className="caption" style={{ display: "block" }}>
                      It drafts 12 questions from your ready files on this
                      topic, each with one concept and a level. You review every
                      one.
                    </span>
                  </span>
                </label>
                <label className="option">
                  <input
                    type="radio"
                    name="source"
                    checked={source === "own"}
                    onChange={() => setSource("own")}
                  />
                  <span>
                    <strong>Write them yourself</strong>
                    <span className="caption" style={{ display: "block" }}>
                      Add questions one at a time. They’re approved as you save
                      them.
                    </span>
                  </span>
                </label>
              </fieldset>
              <div className="row">
                <button type="submit" className="b b-pri" disabled={!ready}>
                  {source === "agent" ? "Draft questions" : "Start writing"}
                </button>
                <Link className="b b-txt" to="/teacher/quizzes">
                  Cancel
                </Link>
              </div>
            </form>
          )}
          {stage === "drafting" && (
            <p className="banner banner-teacher" role="status">
              <strong>Drafting 12 questions…</strong> from the ready files on{" "}
              {topicName}. You can leave this page; the drafts will wait in
              Quizzes.
            </p>
          )}
          {stage === "drafted" && (
            <div className="banner banner-success stack" role="status">
              <p>
                <strong>12 drafts ready · 3 Easy, 5 Medium, 4 Hard.</strong>{" "}
                Nothing is visible to students. Approve, edit or reject each
                one; students can start once every question in the quiz is
                approved.
              </p>
              <div className="row">
                <Link className="b b-s b-pri" to="/teacher/questions">
                  Review drafts
                </Link>
                <button
                  type="button"
                  className="b b-s b-txt"
                  onClick={() => setStage("settings")}
                >
                  Back to settings
                </button>
              </div>
            </div>
          )}
          {stage === "writing" && (
            <WriteQuestion
              number={written.length + 1}
              concepts={chosen}
              saved={written.length}
              onSave={(q) => setWritten([...written, q])}
              onDone={() => setStage("settings")}
            />
          )}
        </div>
        <aside className="stack">
          <section className="card stack">
            <h2 className="display display-s">How it adapts</h2>
            <p className="caption">
              New students start at Medium; others start at the level they
              reached last time. Two right in a row at the current level moves
              up one; two wrong moves down one. Easy, Medium and Hard count 1, 2
              and 3 in the weighted score. Raw accuracy is kept separately. One
              attempt each. You can reopen it for a student.
            </p>
          </section>
          <section className="card stack">
            <h2 className="display display-s">Who takes it</h2>
            <p className="caption">
              The whole class for now. Assigning a quiz to particular students
              or groups is still to be decided (Q12).
            </p>
          </section>
        </aside>
      </div>
    </>
  );
}

function WriteQuestion({
  number,
  concepts,
  saved,
  onSave,
  onDone,
}: {
  number: number;
  concepts: string[];
  saved: number;
  onSave: (q: Written) => void;
  onDone: () => void;
}) {
  const [text, setText] = useState("");
  const [concept, setConcept] = useState(concepts[0] ?? "");
  const [level, setLevel] = useState("Medium");
  const [options, setOptions] = useState(["", "", "", ""]);
  const [correct, setCorrect] = useState<number | null>(null);
  const complete =
    text.trim() && options.every((o) => o.trim()) && correct !== null;
  return (
    <form
      className="card stack"
      aria-label={`Question ${number}`}
      onSubmit={(e) => {
        e.preventDefault();
        if (!complete) return;
        onSave({ text, concept, level });
        setText("");
        setOptions(["", "", "", ""]);
        setCorrect(null);
      }}
    >
      <p className="row" style={{ gap: 8 }}>
        <strong>Question {number}</strong>
        {saved > 0 && (
          <span className="chip chip-success">{saved} saved and approved</span>
        )}
      </p>
      <label className="stack" style={{ gap: 6 }}>
        <strong>Question</strong>
        <textarea
          className="field"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="How many times does the body of for i in range(3) run?"
        />
      </label>
      <div className="row">
        <label className="stack" style={{ gap: 6 }}>
          <strong>Concept</strong>
          <select
            className="field"
            value={concept}
            onChange={(e) => setConcept(e.target.value)}
          >
            {concepts.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="stack" style={{ gap: 6 }}>
          <strong>Level</strong>
          <select
            className="field"
            value={level}
            onChange={(e) => setLevel(e.target.value)}
          >
            <option value="Easy">Easy · weight 1</option>
            <option value="Medium">Medium · weight 2</option>
            <option value="Hard">Hard · weight 3</option>
          </select>
        </label>
      </div>
      <fieldset className="stack" style={{ gap: 6, border: 0, padding: 0 }}>
        <legend>
          <strong>Options · mark the correct one</strong>
        </legend>
        {options.map((option, i) => (
          <div key={i} className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
            <input
              type="radio"
              name="correct"
              aria-label={`Option ${String.fromCharCode(65 + i)} is correct`}
              checked={correct === i}
              onChange={() => setCorrect(i)}
            />
            <input
              className="field"
              aria-label={`Option ${String.fromCharCode(65 + i)}`}
              value={option}
              onChange={(e) =>
                setOptions(
                  options.map((o, j) => (j === i ? e.target.value : o)),
                )
              }
            />
          </div>
        ))}
      </fieldset>
      <p className="caption">
        The correct answer is stored separately and never sent to students.
      </p>
      <div className="row">
        <button type="submit" className="b b-pri" disabled={!complete}>
          Save and approve
        </button>
        <button type="button" className="b b-txt" onClick={onDone}>
          Done
        </button>
      </div>
    </form>
  );
}
