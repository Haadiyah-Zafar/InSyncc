import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { initials } from "../student/useLoad";
import {
  ALEX,
  INITIAL_STEPS,
  SharedSurfaces,
  type Step,
} from "./SharedSurfaces";

type ChatMessage = { id: string; name: string; time: string; text: string };

function now() {
  return new Date().toLocaleTimeString([], {
    hour: "numeric",
    minute: "2-digit",
  });
}

// Design V1 "08 Shared group workspace": shared board and Python editor, each
// with its own control holder, group chat and the teacher-observing notice.
// Sample group (Group Maple) until shared workspaces exist (#49-#53).
export function GroupWorkspace() {
  const { displayName } = useAuth();
  const you = { ...ALEX, name: displayName ?? "You" };
  const [steps, setSteps] = useState<Step[]>(INITIAL_STEPS);
  const [activity, setActivity] = useState([
    "Omar is moving n = 5 · now",
    "Omar took whiteboard control from Lena · 2:39",
    "You placed n = 3 → total = 3 · 2:36",
    "Lena placed total = 0 · 2:30",
  ]);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "m1",
      name: "Lena Fischer",
      time: "2:34",
      text: "total starts at 0, so that's the first card.",
    },
    {
      id: "m2",
      name: "Omar Haddad",
      time: "2:38",
      text: "Then 3, then 3 + 5 = 8. I'm placing that one.",
    },
  ]);
  const [draft, setDraft] = useState("");
  const log = (text: string) =>
    setActivity((list) => [`${text} · ${now()}`, ...list]);

  function send(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    setMessages((list) => [
      ...list,
      {
        id: crypto.randomUUID(),
        name: you.name,
        time: now(),
        text: draft.trim(),
      },
    ]);
    setDraft("");
  }

  const members = [
    { name: `${you.name} (you)`, status: "Active · viewing" },
    { name: "Lena Fischer", status: "Active" },
    { name: "Omar Haddad", status: "Active · editing whiteboard" },
  ];

  return (
    <div className="v1">
      <header className="session-bar">
        <Link className="b b-s b-qui" to="/student">
          Leave activity
        </Link>
        <span className="title">
          <strong>Trace a loop together</strong>
          <span className="caption">
            Shared · everyone in Group Maple sees changes · 18 min elapsed
          </span>
        </span>
        <Link className="b b-s b-qui" to="/student/board">
          My personal board
        </Link>
      </header>
      <p
        className="banner banner-teacher"
        role="note"
        style={{ margin: "16px 24px 0" }}
      >
        Your teacher is viewing this group. They see the board, code and chat.
      </p>
      <div className="group-layout">
        <aside className="stack group-side">
          <section className="stack" aria-labelledby="members-title">
            <h2 id="members-title" className="eyebrow-v1">
              Group Maple · 4 here
            </h2>
            <ul className="list">
              {members.map((m) => (
                <li key={m.name} className="list-item">
                  <span className="row" style={{ gap: 8, flexWrap: "nowrap" }}>
                    <span className="avatar" aria-hidden="true">
                      {initials(m.name)}
                    </span>
                    <span>
                      <strong>{m.name}</strong>
                      <span className="caption" style={{ display: "block" }}>
                        {m.status}
                      </span>
                    </span>
                  </span>
                </li>
              ))}
              <li className="list-item">
                <span>
                  <strong>Your teacher</strong>
                  <span className="caption" style={{ display: "block" }}>
                    Teacher · viewing only
                  </span>
                </span>
              </li>
            </ul>
          </section>
          <section className="stack" aria-labelledby="activity-title">
            <h2 id="activity-title" className="eyebrow-v1">
              Live activity
            </h2>
            <ul className="activity" aria-live="polite">
              {activity.slice(0, 6).map((a, i) => (
                <li key={`${i}-${a}`}>{a}</li>
              ))}
            </ul>
          </section>
        </aside>
        <div className="group-main">
          <SharedSurfaces
            viewer="student"
            you={you}
            steps={steps}
            onAddStep={(text) => {
              setSteps((list) => [
                ...list.map((s) => ({ ...s, moving: false })),
                { id: crypto.randomUUID(), text, by: you },
              ]);
              log(`You placed ${text}`);
            }}
            onActivity={log}
          />
        </div>
        <section className="side-panel chat" aria-labelledby="chat-title">
          <h2 id="chat-title" className="display display-s">
            Group chat
          </h2>
          <p className="caption">Seen by everyone here</p>
          <ol className="chat-list" aria-live="polite">
            {messages.map((m) => (
              <li key={m.id}>
                <span className="avatar" aria-hidden="true">
                  {initials(m.name)}
                </span>
                <div>
                  <p>
                    <strong>{m.name}</strong>{" "}
                    <span className="caption">{m.time}</span>
                  </p>
                  <p>{m.text}</p>
                </div>
              </li>
            ))}
          </ol>
          <form className="stack" onSubmit={send}>
            <label htmlFor="chat-message" className="caption">
              Message Group Maple
            </label>
            <textarea
              id="chat-message"
              className="field"
              style={{ minHeight: 80 }}
              placeholder="Explain your placement…"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <button
              type="submit"
              className="b b-s b-sha"
              disabled={!draft.trim()}
            >
              Send
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
