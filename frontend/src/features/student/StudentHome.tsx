import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { api } from "../../lib/insync";
import { loadClass } from "./classData";
import { SAMPLE_PROGRESS } from "./samples";
import { greeting, useLoad } from "./useLoad";

// Sample values for cards whose backend is not built yet (Progress #39, groups #47).
const PROGRESS_LABEL = {
  strong: "strong",
  developing: "developing",
  weak: "practise",
} as const;

export function StudentHome() {
  const { displayName } = useAuth();
  const [classes, reloadClasses] = useLoad(() => api.classes(), []);
  const [invitations, reloadInvitations] = useLoad(() => api.invitations(), []);
  const enrolled =
    classes.state === "ready"
      ? classes.data.filter((c) => c.relation === "enrolled")
      : [];
  const [chosen, setChosen] = useState<string | null>(null);
  const classId = chosen ?? enrolled[0]?.class_id ?? null;
  const [data] = useLoad(
    () => (classId ? loadClass(classId) : Promise.resolve(null)),
    [classId],
  );
  const firstName = (displayName ?? "").split(" ")[0];
  const current = enrolled.find((c) => c.class_id === classId);
  const latest = data.state === "ready" ? data.data?.sessions[0] : undefined;

  return (
    <>
      <header className="stack">
        <p className="eyebrow-v1">
          {current ? current.name : "Welcome to InSync"}
        </p>
        <h1 className="display display-l">
          {greeting()}
          {firstName ? `, ${firstName}.` : "."}
        </h1>
        <p className="muted-v1">
          Pick up your personal session or start a new one. Your tutor suggests;
          you decide what goes on your board.
        </p>
      </header>

      {invitations.state === "ready" &&
        invitations.data.map((invite) => (
          <Invitation
            key={invite.class_id}
            {...invite}
            onDone={() => {
              reloadInvitations();
              reloadClasses();
            }}
          />
        ))}

      {classes.state === "error" && (
        <p className="banner banner-danger" role="alert">
          {classes.message}
        </p>
      )}
      {classes.state === "ready" && !enrolled.length && (
        <section className="card stack">
          <h2 className="display display-s">No class yet</h2>
          <p className="muted-v1">
            Your teacher invites you by email. When they do, the invitation
            appears here for you to accept.
          </p>
        </section>
      )}
      {enrolled.length > 1 && (
        <div className="row" role="group" aria-label="Your classes">
          {enrolled.map((c) => (
            <button
              key={c.class_id}
              type="button"
              className={`b b-s ${c.class_id === classId ? "b-pri" : "b-qui"}`}
              onClick={() => setChosen(c.class_id)}
            >
              {c.name}
            </button>
          ))}
        </div>
      )}

      {classId && (
        <div className="v1-grid">
          <section className="card stack" aria-labelledby="personal-heading">
            <div className="row">
              <span className="chip chip-personal">Personal · only you</span>
              {latest && (
                <span className="caption">
                  {latest.ended_at ? "Ended" : "Started"}{" "}
                  {new Date(
                    latest.ended_at ?? latest.started_at,
                  ).toLocaleString()}
                </span>
              )}
            </div>
            <h2 id="personal-heading" className="display display-m">
              {latest ? latest.topic.name : "Start your first session"}
            </h2>
            {data.state === "loading" && <p className="caption">Loading…</p>}
            {latest ? (
              <p className="muted-v1">
                Level {latest.level}. Pick up where you left off, or start a
                fresh session on any topic below.
              </p>
            ) : (
              <p className="muted-v1">
                Choose a topic below. Your tutor answers from your class
                materials only.
              </p>
            )}
            <div className="row">
              {latest && !latest.ended_at && (
                <Link
                  className="b b-pri"
                  to={`/student/sessions/${latest.tutoring_session_id}`}
                >
                  Resume session
                </Link>
              )}
              {latest && (
                <Link
                  className="b b-sec"
                  to={`/student/topics/${latest.topic_id}/start`}
                >
                  Start a new session
                </Link>
              )}
            </div>
            {data.state === "ready" && data.data && (
              <div className="row" aria-label="Session numbers">
                <p className="stat">
                  <strong>
                    {new Set(data.data.sessions.map((s) => s.topic_id)).size}/
                    {data.data.topics.length}
                  </strong>
                  <span className="caption">topics opened</span>
                </p>
                <p className="stat">
                  <strong>{data.data.sessions.length}</strong>
                  <span className="caption">sessions</span>
                </p>
              </div>
            )}
          </section>

          <section className="card card-shared stack">
            <span className="chip chip-shared">Shared · Group Maple</span>
            <h2 className="display display-s">Trace a loop together</h2>
            <p className="muted-v1">
              Predict what the loop prints, then explain each step in chat.
            </p>
            <p className="caption">2 of 3 already in</p>
            <Link className="b b-sha" to="/student/group">
              Join the group board
            </Link>
          </section>

          <section className="card stack">
            <h2 className="display display-s">Topics</h2>
            {data.state === "ready" && data.data && (
              <ul className="list">
                {data.data.topics.map((topic) => (
                  <li key={topic.topic_id} className="list-item">
                    <span>
                      <strong>{topic.name}</strong>
                      {topic.description && (
                        <span className="caption"> · {topic.description}</span>
                      )}
                    </span>
                    <Link
                      className="b b-s b-qui"
                      to={`/student/topics/${topic.topic_id}/start`}
                    >
                      Start
                    </Link>
                  </li>
                ))}
                {!data.data.topics.length && (
                  <li className="caption">
                    Your teacher hasn't added topics yet.
                  </li>
                )}
              </ul>
            )}
          </section>

          <section className="card stack">
            <h2 className="display display-s">My progress</h2>
            <p className="caption">From quizzes</p>
            {SAMPLE_PROGRESS.map((p) => (
              <div key={p.concept} className="stack" style={{ gap: 4 }}>
                <div
                  className="row"
                  style={{ justifyContent: "space-between" }}
                >
                  <span>{p.concept}</span>
                  <span className="caption">
                    {Math.round((p.correct / p.total) * 100)}% ·{" "}
                    {PROGRESS_LABEL[p.state]}
                  </span>
                </div>
                <div className="bar">
                  <span style={{ width: `${(p.correct / p.total) * 100}%` }} />
                </div>
              </div>
            ))}
            <Link to="/student/progress">See all progress</Link>
          </section>

          <section className="card stack">
            <p className="eyebrow-v1">From your teacher</p>
            <h2 className="display display-s">Nothing from your teacher yet</h2>
            <p className="muted-v1">
              When your teacher approves extra practice or a review for you, it
              shows up here. You won't get any automatic assignments.
            </p>
          </section>

          <section className="card stack">
            <h2 className="display display-s">Class materials</h2>
            {data.state === "ready" && data.data && (
              <ul className="list">
                {data.data.materials.slice(0, 6).map((m) => (
                  <li key={m.material_id} className="list-item">
                    <span>
                      <strong>{m.title}</strong>
                      <span className="caption">
                        {" "}
                        · {m.topic.name} · {m.file_type.toUpperCase()}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="b b-s b-txt"
                      onClick={() =>
                        void api
                          .downloadLink(m.material_id)
                          .then((link) => window.open(link.url, "_blank"))
                      }
                    >
                      Open
                    </button>
                  </li>
                ))}
                {!data.data.materials.length && (
                  <li className="caption">No materials are ready yet.</li>
                )}
              </ul>
            )}
          </section>
        </div>
      )}
    </>
  );
}

function Invitation({
  class_id,
  class_name,
  teacher_name,
  onDone,
}: {
  class_id: string;
  class_name: string;
  teacher_name: string;
  onDone: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(action: "accept" | "decline") {
    setBusy(true);
    setError(null);
    try {
      if (action === "accept") await api.acceptInvitation(class_id);
      else await api.declineInvitation(class_id);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
      setBusy(false);
    }
  }
  return (
    <section
      className="banner banner-attention row"
      aria-label="Class invitation"
    >
      <span style={{ marginRight: "auto" }}>
        <strong>{teacher_name}</strong> invited you to{" "}
        <strong>{class_name}</strong>.
      </span>
      <button
        type="button"
        className="b b-s b-pri"
        disabled={busy}
        onClick={() => void act("accept")}
      >
        Accept
      </button>
      <button
        type="button"
        className="b b-s b-sec"
        disabled={busy}
        onClick={() => void act("decline")}
      >
        Decline
      </button>
      {error && (
        <p role="alert" className="caption">
          {error}
        </p>
      )}
    </section>
  );
}
