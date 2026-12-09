import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/insync";
import { useLoad } from "../student/useLoad";
import { INITIAL_STEPS, SharedSurfaces } from "../group/SharedSurfaces";
import { NoClass, useTeacherClass } from "./TeacherLayout";
import { GROUP_PROBLEM, LIVE_GROUPS } from "./samples";

const TEACHER = { key: "teacher", name: "You", colour: "#3f3b57" };

// Design V1 "T06 Observe a live group": students see a notice; the board and
// editor each have their own holder; the teacher can take and hand back
// control (P0-06 H1). Sample group until #49-#53. Whether a teacher can run
// code or post in group chat is still open, so chat is read only.
export function ObservePage() {
  const { current } = useTeacherClass();
  const [observing, setObserving] = useState(2);
  const [activity, setActivity] = useState([
    "Omar is moving n = 5 · now",
    "Omar took whiteboard control from Lena · 2:39",
    "Lena ran the code · 2:39",
    "Hint sent after the group asked · 2:38",
  ]);
  if (!current) return <NoClass />;
  const group = LIVE_GROUPS[observing]!;
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">
          Loops lab · Thu 10 Dec · 2:41 PM · observing
        </p>
        <h1 className="display display-l">{group.name} · live</h1>
      </header>
      <div className="banner banner-teacher row" role="note">
        <span style={{ marginRight: "auto" }}>
          {group.members.replace(/, ([^,]*)$/, " and $1")} can see that you’re
          observing. Your visit is logged. You see their board, code and chat;
          you don’t change anything unless you take control.
        </span>
        <Link className="b b-s b-sec" to="/teacher/sessions">
          Stop observing
        </Link>
      </div>
      <section className="stack" aria-label="Live groups">
        <p className="eyebrow-v1">{LIVE_GROUPS.length} groups live</p>
        <div className="row">
          {LIVE_GROUPS.map((g, i) => (
            <button
              key={g.name}
              type="button"
              className="pick-row"
              style={{ flex: "1 1 200px" }}
              aria-pressed={i === observing}
              onClick={() => setObserving(i)}
            >
              <strong>{g.name}</strong>
              <span className="caption">{g.members}</span>
              <span className="caption">
                {i === observing ? "You’re observing" : g.status}
              </span>
            </button>
          ))}
        </div>
        <p className="caption">
          Groups are fixed for this session. Hints come from the Discussion
          Agent and never name a student.
        </p>
      </section>
      <div className="split">
        <SharedSurfaces
          key={observing}
          viewer="teacher"
          you={TEACHER}
          steps={INITIAL_STEPS}
          onActivity={(text) =>
            setActivity((list) => [`${text} · now`, ...list])
          }
        />
        <aside className="stack">
          <section className="card stack" aria-labelledby="chat-ro">
            <h2 id="chat-ro" className="display display-s">
              Chat · read only
            </h2>
            <ol className="chat-list">
              <li>
                <div>
                  <p>
                    <strong>Lena</strong> <span className="caption">2:34</span>
                  </p>
                  <p>total starts at 0, so that's the first card.</p>
                </div>
              </li>
              <li>
                <div>
                  <p>
                    <strong>Alex</strong> <span className="caption">2:36</span>
                  </p>
                  <p>3 goes in first, so total is 3?</p>
                </div>
              </li>
              <li className="hint">
                <div>
                  <p>
                    <strong>Group hint · level 1</strong>{" "}
                    <span className="caption">2:38</span>
                  </p>
                  <p>What does total hold just before the loop adds 5?</p>
                </div>
              </li>
              <li>
                <div>
                  <p>
                    <strong>Omar</strong> <span className="caption">2:40</span>
                  </p>
                  <p>3! So 3 + 5 makes 8.</p>
                </div>
              </li>
            </ol>
            <p className="caption">
              Whether teachers can post in group chat isn’t decided yet.
            </p>
          </section>
          <section className="card stack" aria-labelledby="activity-ro">
            <h2 id="activity-ro" className="display display-s">
              Activity
            </h2>
            <ul className="activity" aria-live="polite">
              {activity.slice(0, 6).map((a, i) => (
                <li key={`${i}-${a}`}>{a}</li>
              ))}
            </ul>
          </section>
        </aside>
      </div>
    </>
  );
}

async function loadSetup(classId: string) {
  const topics = await api.topics(classId);
  const materials = await Promise.all(
    topics.map((t) => api.materials(t.topic_id)),
  );
  return topics.map((topic, i) => ({
    topic,
    ready: materials[i]!.filter((m) => m.status === "ready").length,
    processing: materials[i]!.filter((m) => m.status === "processing").length,
  }));
}

// Design V1 "T11 Learning session": set up, start, running, confirm end,
// ended; ending makes a draft quiz. Topics and their ready files are live
// (#23, #27); the session itself is a sample until #24. Whether a session can
// start before its groups are approved, and how boards are kept (#10), are
// still open.
export function SessionsPage() {
  const { current } = useTeacherClass();
  const [setup] = useLoad(
    () => (current ? loadSetup(current.class_id) : Promise.resolve([])),
    [current?.class_id],
  );
  const [topicId, setTopicId] = useState("");
  const [problem, setProblem] = useState(GROUP_PROBLEM);
  const [stage, setStage] = useState<"setup" | "running" | "confirm" | "ended">(
    "setup",
  );
  const [startedAt, setStartedAt] = useState<Date | null>(null);
  if (!current) return <NoClass />;
  const options = setup.state === "ready" ? setup.data : [];
  const chosen = options.find((o) => o.topic.topic_id === topicId);
  const time = (d: Date) =>
    d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const running = stage === "running" || stage === "confirm";
  return (
    <>
      <header className="stack" style={{ gap: 4 }}>
        <p className="eyebrow-v1">Learning session · {current.name}</p>
        <h1 className="display display-l">
          {stage === "setup"
            ? "Set up a session"
            : (chosen?.topic.name ?? "Session") + " lab"}
        </h1>
      </header>
      {running && startedAt && (
        <div className="banner banner-success row" role="status">
          <span style={{ marginRight: "auto" }}>
            <strong>Running since {time(startedAt)}.</strong>{" "}
            {chosen?.topic.name} · 3 groups · 9 students. Groups are fixed until
            you end the session.
          </span>
          {stage === "running" && (
            <button
              type="button"
              className="b b-s b-pri"
              onClick={() => setStage("confirm")}
            >
              End session
            </button>
          )}
        </div>
      )}
      {stage === "confirm" && (
        <section
          className="card stack card-tutor"
          role="alertdialog"
          aria-labelledby="end-title"
        >
          <h2 id="end-title" className="display display-s">
            End {chosen?.topic.name} lab?
          </h2>
          <p>
            Groups close and the Quiz Agent drafts a quiz on{" "}
            {chosen?.topic.name}. Students see nothing from it until you approve
            it.
          </p>
          <div className="row">
            <button
              type="button"
              className="b b-pri"
              onClick={() => setStage("ended")}
            >
              End session
            </button>
            <button
              type="button"
              className="b b-sec"
              onClick={() => setStage("running")}
            >
              Keep running
            </button>
          </div>
        </section>
      )}
      {stage === "ended" && (
        <div className="banner banner-teacher stack" role="status">
          <p>
            <strong>Ended at {time(new Date())}.</strong> The Quiz Agent is
            drafting a quiz from this session. It will wait in Quizzes for your
            review.
          </p>
          <div className="row">
            <Link className="b b-s b-pri" to="/teacher/quizzes">
              Go to Quizzes
            </Link>
            <button
              type="button"
              className="b b-s b-txt"
              onClick={() => {
                setStage("setup");
                setStartedAt(null);
              }}
            >
              Set up another
            </button>
          </div>
        </div>
      )}
      <div className="split">
        {stage === "setup" ? (
          <form
            className="card stack"
            aria-label="Session setup"
            onSubmit={(e) => {
              e.preventDefault();
              setStartedAt(new Date());
              setStage("running");
            }}
          >
            <label className="stack" style={{ gap: 6 }}>
              <strong>Topic</strong>
              <select
                className="field"
                value={topicId}
                onChange={(e) => setTopicId(e.target.value)}
              >
                <option value="">Choose a topic</option>
                {options.map((o) => (
                  <option key={o.topic.topic_id} value={o.topic.topic_id}>
                    {o.topic.name}
                  </option>
                ))}
              </select>
            </label>
            {setup.state === "error" && (
              <p className="banner banner-danger" role="alert">
                {setup.message}
              </p>
            )}
            {!chosen ? (
              <p className="caption">
                Choose a topic to start. The tutor and quiz only use material
                from it.
              </p>
            ) : chosen.ready === 0 ? (
              <p className="banner banner-attention">
                This topic has no ready material yet
                {chosen.processing
                  ? ` (${chosen.processing} still processing)`
                  : ""}
                . The tutor won’t have anything to quote.{" "}
                <Link to="/teacher/materials">Materials</Link>
              </p>
            ) : (
              <p className="caption">
                <span className="chip chip-success">
                  {chosen.ready} ready {chosen.ready === 1 ? "file" : "files"}
                </span>{" "}
                on this topic · <Link to="/teacher/materials">Materials</Link>
              </p>
            )}
            <label className="stack" style={{ gap: 6 }}>
              <strong>Problem for the groups</strong>
              <textarea
                className="field"
                value={problem}
                onChange={(e) => setProblem(e.target.value)}
              />
            </label>
            <p className="caption">
              Every group gets this on their shared board when the session
              starts.
            </p>
            <div className="row">
              <button
                type="submit"
                className="b b-pri"
                disabled={!chosen || !problem.trim()}
              >
                Start session
              </button>
              <span className="caption">
                Students in the class can join once it starts.
              </span>
            </div>
            <p className="caption">
              How the boards and code from this session are kept afterwards is
              still being decided (#10).
            </p>
          </form>
        ) : (
          <section className="card stack" aria-label="Session problem">
            <p className="eyebrow-v1">Problem for the groups</p>
            <p>{problem}</p>
          </section>
        )}
        <section className="card stack" aria-labelledby="groups-title">
          <div className="row" style={{ gap: 8 }}>
            <h2 id="groups-title" className="display display-s">
              Groups
            </h2>
            <span className="chip chip-success">Approved</span>
          </div>
          <ul className="list">
            {LIVE_GROUPS.map((g) => (
              <li key={g.name} className="list-item">
                <span>
                  <strong>{g.name}</strong>
                  <span className="caption" style={{ display: "block" }}>
                    {g.members}
                  </span>
                </span>
                {running && (
                  <Link className="b b-s b-qui" to="/teacher/live">
                    Observe
                  </Link>
                )}
              </li>
            ))}
          </ul>
          {stage === "setup" && (
            <Link className="b b-s b-sec" to="/teacher/groups">
              Edit groups
            </Link>
          )}
          <p className="caption">
            Students can still use the tutor on their own outside a session. How
            a student’s own tutoring links to a class session is Q12.
          </p>
        </section>
      </div>
    </>
  );
}
