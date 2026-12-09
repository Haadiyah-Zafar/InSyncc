import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { WhiteboardPreview } from "../whiteboard/WhiteboardPreview";
import { api, type CheckResult, type TutorReply } from "../../lib/insync";
import { buildLesson } from "./lesson";
import { useLoad } from "./useLoad";
import { CheckPanel } from "./CheckPanel";

// Design V1 "02 Session welcome": start a personal session on a topic (#30).
export function SessionStart() {
  const { topicId = "" } = useParams();
  const navigate = useNavigate();
  const [topic] = useLoad(() => api.topic(topicId), [topicId]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function start() {
    setBusy(true);
    setError(null);
    try {
      const session = await api.startTutoring(topicId);
      navigate(`/student/sessions/${session.tutoring_session_id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The session could not start.");
      setBusy(false);
    }
  }
  return (
    <div className="v1">
      <header className="session-bar">
        <Link className="b b-s b-qui" to="/student">
          Home
        </Link>
        <span className="title">
          <strong>Personal session</strong>
          <span className="caption">Only you can see this board</span>
        </span>
      </header>
      <main className="v1-main" id="main-content" tabIndex={-1}>
        <section className="card stack" style={{ maxWidth: 760 }}>
          <p className="eyebrow-v1">
            {topic.state === "ready" ? topic.data.name : "Your topic"}
          </p>
          <h1 className="display display-xl">Ready when you are.</h1>
          <p className="muted-v1">
            This board is yours. Work things out, then circle anything confusing
            to ask your tutor. The tutor can suggest additions, but nothing goes
            on your board until you approve it.
          </p>
          <ol className="list">
            <li className="list-item">
              <span>
                <strong>1 · Pick a topic</strong> — or start on a blank scratch
                board.
              </span>
            </li>
            <li className="list-item">
              <span>
                <strong>2 · Work on the board</strong> with notes, code cards,
                shapes and the pen.
              </span>
            </li>
            <li className="list-item">
              <span>
                <strong>3 · Ask + circle</strong> what's unclear. Review the
                tutor's suggestion, then approve or dismiss.
              </span>
            </li>
          </ol>
          {error && (
            <p className="banner banner-danger" role="alert">
              {error}
            </p>
          )}
          <div className="row">
            <button
              type="button"
              className="b b-pri b-l"
              disabled={busy || topic.state !== "ready"}
              onClick={() => void start()}
            >
              {busy ? "Starting…" : "Start session"}
            </button>
            <Link className="b b-sec" to="/student/history">
              See past sessions
            </Link>
          </div>
        </section>
      </main>
    </div>
  );
}

// Design V1 "04 Lesson board" + "06 Check understanding": the board with Ask +
// circle wired to the live Tutor Agent, and the check panel.
export function SessionScreen() {
  const { sessionId = "" } = useParams();
  const navigate = useNavigate();
  const [loaded] = useLoad(async () => {
    const session = await api.tutoringSession(sessionId);
    const [topic, concepts] = await Promise.all([
      api.topic(session.topic_id),
      api.concepts(session.topic_id),
    ]);
    return { session, topic, concepts };
  }, [sessionId]);
  const [panel, setPanel] = useState<"tutor" | "check" | null>("tutor");
  const [lastReply, setLastReply] = useState<TutorReply | null>(null);
  const [level, setLevel] = useState<number | null>(null);

  if (loaded.state === "loading")
    return (
      <p className="v1 v1-main" role="status">
        Opening your session…
      </p>
    );
  if (loaded.state === "error")
    return (
      <div className="v1 v1-main">
        <p className="banner banner-danger" role="alert">
          {loaded.message}
        </p>
        <Link to="/student">Back to Home</Link>
      </div>
    );
  const { session, topic, concepts } = loaded.data;
  const ended = session.ended_at !== null;
  const currentLevel = level ?? lastReply?.level ?? session.level;

  return (
    <div className="v1">
      <header className="session-bar">
        <Link className="b b-s b-qui" to="/student">
          Exit session
        </Link>
        <span className="title">
          <strong>{topic.name}</strong>
          <span className="caption">
            Only you can see this board · Level {currentLevel}
          </span>
        </span>
        <button
          type="button"
          className={`b b-s ${panel === "check" ? "b-pri" : "b-qui"}`}
          onClick={() => setPanel(panel === "check" ? null : "check")}
        >
          Check understanding
        </button>
        <Link
          className="b b-s b-qui"
          to={`/student/sessions/${sessionId}/history`}
        >
          History
        </Link>
        <button
          type="button"
          className={`b b-s ${panel === "tutor" ? "b-pri" : "b-tut"}`}
          onClick={() => setPanel(panel === "tutor" ? null : "tutor")}
        >
          {panel === "tutor" ? "Tutor open" : "Ask tutor"}
        </button>
        {!ended && (
          <button
            type="button"
            className="b b-s b-txt"
            onClick={() =>
              void api
                .endTutoring(sessionId)
                .then(() => navigate(`/student/sessions/${sessionId}/history`))
            }
          >
            End session
          </button>
        )}
      </header>
      <div className="session-body">
        <nav className="session-topics" aria-label="Session topics">
          <p className="eyebrow-v1">This session</p>
          <Link to="/student/scratch">
            Scratch board
            <span className="caption" style={{ display: "block" }}>
              Your own space
            </span>
          </Link>
          <a href="#board" aria-current="page">
            {topic.name}
            <span className="caption" style={{ display: "block" }}>
              You are here
            </span>
          </a>
          {concepts.map((c) => (
            <p
              key={c.concept_id}
              className="caption"
              style={{ padding: "4px 12px" }}
            >
              · {c.name}
            </p>
          ))}
        </nav>
        <section className="session-stage" id="board" aria-label="Lesson board">
          <div className="stack" style={{ gap: 4 }}>
            <p className="eyebrow-v1">Topic</p>
            <h1 className="display display-l">{topic.name}</h1>
            {topic.description && (
              <p className="muted-v1">{topic.description}</p>
            )}
          </div>
          {ended ? (
            <p className="banner banner-attention">
              This session has ended.{" "}
              <Link to={`/student/topics/${topic.topic_id}/start`}>
                Start a new one
              </Link>{" "}
              to ask more.
            </p>
          ) : (
            <WhiteboardPreview
              lesson={buildLesson(topic, concepts)}
              sessionView
              tutorOpen={panel === "tutor"}
              onOpenTutor={() => setPanel("tutor")}
              onCloseTutor={() => setPanel(null)}
              askTutor={(question) => api.ask(sessionId, question)}
              onTutorReply={(reply) => {
                setLevel(reply.level);
                if (reply.check_question) setLastReply(reply);
              }}
            />
          )}
        </section>
        {panel === "check" && (
          <CheckPanel
            reply={lastReply}
            onClose={() => setPanel(null)}
            onResult={(result: CheckResult) => setLevel(result.level)}
          />
        )}
      </div>
    </div>
  );
}
