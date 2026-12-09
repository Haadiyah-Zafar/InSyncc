import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { api, type SessionMessage } from "../../lib/insync";
import { useLoad } from "./useLoad";
import { loadClass } from "./classData";

type Filter = "all" | "questions" | "tutor" | "checks";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "questions", label: "Your questions" },
  { id: "tutor", label: "Tutor replies" },
  { id: "checks", label: "Check answers" },
];
const KIND_LABEL: Record<string, string> = {
  answer: "Explained",
  not_covered: "Not covered by material",
  off_topic: "Off topic",
  unclear: "Asked to clarify",
  not_ready: "Material processing",
  unavailable: "Tutor unavailable",
  quiz_protected: "Quiz answer protected",
};

// Design V1 "07 Session history" for one session (#30: every question, reply
// and check result is kept with the session).
export function SessionHistory() {
  const { sessionId = "" } = useParams();
  const [filter, setFilter] = useState<Filter>("all");
  const [loaded] = useLoad(async () => {
    const session = await api.tutoringSession(sessionId);
    const topic = await api.topic(session.topic_id);
    return { session, topic };
  }, [sessionId]);
  if (loaded.state === "loading") return <p role="status">Loading…</p>;
  if (loaded.state === "error")
    return (
      <p className="banner banner-danger" role="alert">
        {loaded.message}
      </p>
    );
  const { session, topic } = loaded.data;
  const messages = session.messages;
  const questions = messages.filter((m) => m.role === "student");
  const checks = messages.filter(
    (m) => m.check_selected !== null || m.check_correct !== null,
  );
  const correct = checks.filter((m) => m.check_correct).length;
  const end = session.ended_at ? new Date(session.ended_at) : new Date();
  const minutes = Math.max(
    1,
    Math.round(
      (end.getTime() - new Date(session.started_at).getTime()) / 60000,
    ),
  );
  const shown = messages.filter((m) =>
    filter === "all"
      ? true
      : filter === "questions"
        ? m.role === "student"
        : filter === "tutor"
          ? m.role === "tutor"
          : m.correct_option !== null,
  );
  return (
    <>
      <div className="row">
        {!session.ended_at && (
          <Link className="b b-s b-qui" to={`/student/sessions/${sessionId}`}>
            Back to board
          </Link>
        )}
        <span className="caption">
          {topic.name} · only you and your teacher can see this
        </span>
      </div>
      <header className="stack">
        <p className="eyebrow-v1">
          {new Date(session.started_at).toLocaleString()}
          {session.ended_at ? " · ended" : " · in progress"}
        </p>
        <h1 className="display display-l">What happened this session</h1>
      </header>
      <section
        className="card row"
        aria-label="Session summary"
        style={{ gap: 32 }}
      >
        <p className="stat">
          <strong>{questions.length}</strong>
          <span className="caption">questions asked</span>
        </p>
        <p className="stat">
          <strong>
            {correct}/{checks.length}
          </strong>
          <span className="caption">checks correct</span>
        </p>
        <p className="stat">
          <strong>{session.level}</strong>
          <span className="caption">current level</span>
        </p>
        <p className="stat">
          <strong>{minutes}</strong>
          <span className="caption">minutes</span>
        </p>
      </section>
      <section className="stack">
        <h2 className="display display-s">Timeline</h2>
        <div className="tabs" role="group" aria-label="Filter the timeline">
          {FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              className="b b-s b-qui"
              aria-pressed={filter === f.id}
              onClick={() => setFilter(f.id)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <ol className="timeline">
          {shown.map((m, i) => (
            <TimelineEntry key={`${m.created_at}-${i}`} message={m} />
          ))}
          {!shown.length && (
            <li className="caption">Nothing of this kind yet this session.</li>
          )}
        </ol>
      </section>
    </>
  );
}

function TimelineEntry({ message }: { message: SessionMessage }) {
  const time = new Date(message.created_at).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
  if (message.role === "student")
    return (
      <li>
        <span className="caption">{time}</span>
        <div className="stack" style={{ gap: 4 }}>
          <span className="chip chip-personal">You asked</span>
          <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>
            {message.content.text}
          </p>
        </div>
      </li>
    );
  const reply = message.content;
  const options = reply.check_question?.options ?? [];
  return (
    <li>
      <span className="caption">{time}</span>
      <div className="stack" style={{ gap: 6 }}>
        <div className="row">
          <span className="chip chip-tutor">Tutor</span>
          <span className="chip chip-neutral">
            {KIND_LABEL[reply.kind ?? ""] ?? reply.kind}
          </span>
          {reply.level && <span className="caption">Level {reply.level}</span>}
        </div>
        <p style={{ margin: 0 }}>{reply.explanation ?? reply.message}</p>
        {reply.check_question && (
          <p className="caption">
            Check: {reply.check_question.question}
            {message.correct_option !== null &&
              (message.check_selected === null
                ? " · skipped"
                : message.check_correct
                  ? " · answered correctly"
                  : ` · answered “${options[message.check_selected] ?? "?"}”, correct was “${options[message.correct_option]}”`)}
          </p>
        )}
      </div>
    </li>
  );
}

// "/student/history": every tutoring session of the learner's class, newest first.
export function AllSessions() {
  const [classes] = useLoad(() => api.classes(), []);
  const enrolled =
    classes.state === "ready"
      ? classes.data.filter((c) => c.relation === "enrolled")
      : [];
  const classId = enrolled[0]?.class_id;
  const [data] = useLoad(
    () => (classId ? loadClass(classId) : Promise.resolve(null)),
    [classId],
  );
  return (
    <>
      <header className="stack">
        <p className="eyebrow-v1">Personal sessions</p>
        <h1 className="display display-l">Session history</h1>
      </header>
      {data.state === "ready" && data.data && (
        <ul className="list">
          {data.data.sessions.map((s) => (
            <li key={s.tutoring_session_id} className="list-item">
              <span>
                <strong>{s.topic.name}</strong>
                <span className="caption">
                  {" "}
                  · {new Date(s.started_at).toLocaleString()} · level {s.level}
                  {s.ended_at ? " · ended" : " · in progress"}
                </span>
              </span>
              <Link
                className="b b-s b-qui"
                to={`/student/sessions/${s.tutoring_session_id}/history`}
              >
                Open
              </Link>
            </li>
          ))}
          {!data.data.sessions.length && (
            <li className="caption">No sessions yet. Start one from Home.</li>
          )}
        </ul>
      )}
    </>
  );
}

// "/student/board": resume the newest open session, or pick a topic on Home.
export function BoardRedirect() {
  const [classes] = useLoad(() => api.classes(), []);
  const classId =
    classes.state === "ready"
      ? classes.data.find((c) => c.relation === "enrolled")?.class_id
      : undefined;
  const [data] = useLoad(
    () => (classId ? loadClass(classId) : Promise.resolve(null)),
    [classId],
  );
  const [target, setTarget] = useState<string | null>(null);
  useEffect(() => {
    if (classes.state === "ready" && !classId) setTarget("/student");
    if (data.state !== "ready" || !data.data) return;
    const open = data.data.sessions.find((s) => !s.ended_at);
    const first = data.data.topics[0];
    setTarget(
      open
        ? `/student/sessions/${open.tutoring_session_id}`
        : first
          ? `/student/topics/${first.topic_id}/start`
          : "/student",
    );
  }, [classes.state, classId, data]);
  return target ? (
    <Navigate to={target} replace />
  ) : (
    <p role="status">Opening your board…</p>
  );
}
