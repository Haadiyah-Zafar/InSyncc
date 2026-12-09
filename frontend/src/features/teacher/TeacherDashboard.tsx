import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { api, type TutoringFlag } from "../../lib/insync";
import { greeting, useLoad } from "../student/useLoad";
import { NoClass, useTeacherClass } from "./TeacherLayout";

// Sample values until recommendations (#40), quiz review (#33, #35), groups
// (#47) and concept analysis (#39) exist. Material gaps below are live (#30).
const WAITING = [
  {
    count: 4,
    label: "Recommendations",
    detail: "1 has waited over a day",
    to: "/teacher/recommendations",
  },
  {
    count: 3,
    label: "Quiz questions",
    detail: "1 needed now · 2 for Thursday's quiz",
    to: "/teacher/questions",
  },
  {
    count: 1,
    label: "Group proposal",
    detail: "Loops lab · Thu · 1 student to place",
    to: "/teacher/groups",
  },
];
const SNAPSHOT = [
  { concept: "Iteration and state updates", counts: [4, 1, 3, 1] },
  { concept: "Termination and bounds", counts: [1, 4, 3, 1] },
  { concept: "Basic types and operators", counts: [4, 1, 1, 3] },
];
const STATES = [
  { label: "Strong", color: "var(--state-strong)" },
  { label: "Developing", color: "var(--state-developing)" },
  { label: "Weak", color: "var(--state-weak)" },
  { label: "Unassessed", color: "var(--state-unassessed)" },
];

async function loadGaps(classId: string) {
  const [flags, topics] = await Promise.all([
    api.tutoringFlags(classId),
    api.topics(classId),
  ]);
  const materials = (
    await Promise.all(topics.map((t) => api.materials(t.topic_id)))
  ).flat();
  return {
    flags: flags.filter((f) => !f.resolved_at),
    failed: materials.filter((m) => m.status === "failed").length,
    processing: materials.filter((m) => m.status === "processing").length,
    ready: materials.filter((m) => m.status === "ready").length,
  };
}

// Design V1 "T01 Dashboard".
export function TeacherDashboard() {
  const { current } = useTeacherClass();
  const { displayName } = useAuth();
  if (!current) return <NoClass />;
  const today = new Date().toLocaleDateString([], {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
  return (
    <>
      <header className="stack">
        <p className="eyebrow-v1">
          {today} · {current.name}
        </p>
        <h1 className="display display-l">
          {greeting()}
          {displayName ? `, ${displayName}` : ""}
        </h1>
      </header>
      <div className="banner banner-attention row" role="note">
        <span style={{ marginRight: "auto" }}>
          <strong>Priya Nair is waiting mid-quiz.</strong> Question 7 of 10 was
          generated during her attempt and needs your approval before she sees
          it.
        </span>
        <Link className="b b-s b-pri" to="/teacher/questions">
          Review now
        </Link>
      </div>
      <div className="v1-grid">
        <section className="card stack" aria-labelledby="waiting-heading">
          <h2 id="waiting-heading" className="display display-s">
            Waiting for you
          </h2>
          <ul className="list">
            {WAITING.map((w) => (
              <li key={w.label}>
                <Link
                  className="list-item"
                  to={w.to}
                  style={{ textDecoration: "none" }}
                >
                  <span className="row">
                    <strong className="display display-s">{w.count}</strong>
                    <span>
                      <strong>{w.label}</strong>
                      <span className="caption" style={{ display: "block" }}>
                        {w.detail}
                      </span>
                    </span>
                  </span>
                  <span aria-hidden="true">→</span>
                </Link>
              </li>
            ))}
          </ul>
          <p className="caption">
            Nothing here reaches students until you approve it. Items waiting
            more than a day also send you a reminder.
          </p>
        </section>
        <MaterialGaps key={current.class_id} classId={current.class_id} />
        <section className="card stack" aria-labelledby="snapshot-heading">
          <h2 id="snapshot-heading" className="display display-s">
            Loops
          </h2>
          <p className="caption">Current topic · students per concept state</p>
          <div className="state-grid caption" aria-hidden="true">
            <span>Concept</span>
            {STATES.map((s) => (
              <span key={s.label} style={{ textAlign: "center" }}>
                {s.label}
              </span>
            ))}
          </div>
          {SNAPSHOT.map((row) => (
            <div key={row.concept} className="state-grid">
              <span>{row.concept}</span>
              {row.counts.map((n, i) => (
                <span
                  key={STATES[i]!.label}
                  className="state-cell"
                  style={{ background: STATES[i]!.color }}
                  aria-label={`${STATES[i]!.label}: ${n}`}
                >
                  {n}
                </span>
              ))}
            </div>
          ))}
          <p className="caption">
            Strong is 0.70 or above, weak 0.50 or below. Unassessed means no
            answers yet, not a weak result.
          </p>
          <Link to="/teacher/insights">See every student and concept →</Link>
        </section>
        <section className="card stack" aria-labelledby="live-heading">
          <h2 id="live-heading" className="display display-s">
            Live now
          </h2>
          <p className="muted-v1">
            No session is running. Next: <strong>Loops lab, Thursday</strong>.
            Its groups are waiting for your approval.
          </p>
          <div className="row">
            <Link className="b b-s b-pri" to="/teacher/sessions">
              Set up the session
            </Link>
            <Link className="b b-s b-sec" to="/teacher/groups">
              Review groups
            </Link>
          </div>
        </section>
      </div>
    </>
  );
}

function MaterialGaps({ classId }: { classId: string }) {
  const [gaps, reload] = useLoad(() => loadGaps(classId), [classId]);
  const [busy, setBusy] = useState<string | null>(null);
  async function resolve(flag: TutoringFlag) {
    setBusy(flag.flag_id);
    try {
      await api.resolveFlag(flag.flag_id);
      reload();
    } finally {
      setBusy(null);
    }
  }
  const byTopic = new Map<string, TutoringFlag[]>();
  if (gaps.state === "ready")
    for (const flag of gaps.data.flags)
      byTopic.set(flag.topic_name, [
        ...(byTopic.get(flag.topic_name) ?? []),
        flag,
      ]);
  return (
    <section className="card card-tutor stack" aria-labelledby="gaps-heading">
      <h2 id="gaps-heading" className="display display-s">
        Material gaps
      </h2>
      {gaps.state === "loading" && <p className="caption">Loading…</p>}
      {gaps.state === "error" && (
        <p className="banner banner-danger" role="alert">
          {gaps.message}
        </p>
      )}
      {gaps.state === "ready" && (
        <>
          {byTopic.size === 0 ? (
            <p className="muted-v1">
              No uncovered questions. When students ask the tutor something your
              materials don't cover, it shows up here.
            </p>
          ) : (
            [...byTopic].map(([topic, flags]) => (
              <div key={topic} className="stack" style={{ gap: 6 }}>
                <p style={{ margin: 0 }}>
                  Students asked the tutor about <strong>{topic}</strong>{" "}
                  {flags.length === 1 ? "once" : `${flags.length} times`}, and
                  your materials don't cover it. Nobody was marked off-topic.
                </p>
                <ul className="list">
                  {flags.slice(0, 3).map((flag) => (
                    <li key={flag.flag_id} className="list-item">
                      <span>“{flag.question}”</span>
                      <button
                        type="button"
                        className="b b-s b-txt"
                        disabled={busy === flag.flag_id}
                        onClick={() => void resolve(flag)}
                      >
                        Mark handled
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))
          )}
          <p className="caption">
            Files: {gaps.data.ready} ready · {gaps.data.processing} processing ·{" "}
            {gaps.data.failed} failed
          </p>
          <Link className="b b-s b-qui" to="/teacher/materials">
            Open materials
          </Link>
        </>
      )}
    </section>
  );
}
