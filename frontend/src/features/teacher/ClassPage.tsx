import { useState, type FormEvent } from "react";
import { ApiError } from "../../lib/api";
import { api, type Member, type Topic } from "../../lib/insync";
import { useLoad } from "../student/useLoad";
import { NoClass, useTeacherClass } from "./TeacherLayout";

const STATUS_CHIP: Record<Member["status"], string> = {
  enrolled: "chip-success",
  pending: "chip-attention",
  declined: "chip-neutral",
};
const STATUS_LABEL: Record<Member["status"], string> = {
  enrolled: "Enrolled",
  pending: "Invited",
  declined: "Declined",
};

// Design V1 "T05 Class": students, invitations by email (P0-03 B3), topics and
// concepts (#23). Archived classes are read-only (409 class_archived).
export function ClassPage() {
  const { current, reload: reloadClasses } = useTeacherClass();
  if (!current) return <NoClass />;
  return <ClassView key={current.class_id} onClassChanged={reloadClasses} />;
}

function ClassView({ onClassChanged }: { onClassChanged: () => void }) {
  const { current } = useTeacherClass();
  const cls = current!;
  const archived = cls.status === "archived";
  const [members, reloadMembers] = useLoad(
    () => api.members(cls.class_id),
    [cls.class_id],
  );
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const counts =
    members.state === "ready"
      ? {
          enrolled: members.data.filter((m) => m.status === "enrolled").length,
          pending: members.data.filter((m) => m.status === "pending").length,
          declined: members.data.filter((m) => m.status === "declined").length,
        }
      : null;

  async function remove(member: Member) {
    const what =
      member.status === "pending" ? "withdraw the invitation for" : "remove";
    if (!window.confirm(`Do you want to ${what} ${member.full_name}?`)) return;
    setBusyId(member.student_id);
    try {
      await api.removeMember(cls.class_id, member.student_id);
      setNotice(
        `${member.full_name} ${member.status === "pending" ? "is no longer invited" : "was removed; their access ended at once"}.`,
      );
      reloadMembers();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "That didn't work.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      <header className="stack">
        <p className="eyebrow-v1">Class · students and invitations</p>
        <h1 className="display display-l">{cls.name}</h1>
        {archived && (
          <p className="banner banner-attention">
            This class is archived. Everything is kept and readable, but nothing
            can be changed.
          </p>
        )}
      </header>
      {notice && (
        <p className="banner" role="status">
          {notice}
        </p>
      )}
      <div className="split">
        <section className="card stack" aria-labelledby="students-heading">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 id="students-heading" className="display display-s">
              Students
            </h2>
            {counts && (
              <span className="caption">
                {counts.enrolled} enrolled · {counts.pending} invited ·{" "}
                {counts.declined} declined
              </span>
            )}
          </div>
          {members.state === "loading" && <p className="caption">Loading…</p>}
          {members.state === "error" && (
            <p className="banner banner-danger" role="alert">
              {members.message}
            </p>
          )}
          {members.state === "ready" && members.data.length > 0 && (
            <table className="table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Status</th>
                  <th>Joined</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {members.data.map((m) => (
                  <tr key={m.student_id}>
                    <td>
                      <strong>{m.full_name}</strong>
                      <div className="caption">{m.email}</div>
                    </td>
                    <td>
                      <span className={`chip ${STATUS_CHIP[m.status]}`}>
                        {STATUS_LABEL[m.status]}
                      </span>
                    </td>
                    <td className="caption">
                      {m.joined_at
                        ? new Date(m.joined_at).toLocaleDateString()
                        : "—"}
                    </td>
                    <td>
                      {!archived && m.status !== "declined" && (
                        <button
                          type="button"
                          className="b b-s b-txt"
                          disabled={busyId === m.student_id}
                          onClick={() => void remove(m)}
                        >
                          {m.status === "pending" ? "Withdraw" : "Remove"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {members.state === "ready" && !members.data.length && (
            <p className="muted-v1">No students yet. Invite them by email.</p>
          )}
          <p className="caption">
            A declined invitation stays in the list so you know, and you can
            invite them again.
          </p>
        </section>
        <InvitePanel
          classId={cls.class_id}
          disabled={archived}
          onInvited={reloadMembers}
        />
      </div>
      <Topics classId={cls.class_id} archived={archived} />
      <ClassSettings
        classId={cls.class_id}
        name={cls.name}
        archived={archived}
        onChanged={onClassChanged}
      />
    </>
  );
}

function InvitePanel({
  classId,
  disabled,
  onInvited,
}: {
  classId: string;
  disabled: boolean;
  onInvited: () => void;
}) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const emails = [
      ...new Set(
        text
          .split(/[\s,;]+/)
          .map((e) => e.trim())
          .filter(Boolean),
      ),
    ];
    setBusy(true);
    const sent: string[] = [];
    const missing: string[] = [];
    const failed: string[] = [];
    for (const email of emails) {
      try {
        await api.invite(classId, email);
        sent.push(email);
      } catch (e) {
        if (e instanceof ApiError && e.code === "student_not_found")
          missing.push(email);
        else failed.push(email);
      }
    }
    setBusy(false);
    setText(missing.concat(failed).join("\n"));
    setResult(
      [
        sent.length
          ? `${sent.length} invitation${sent.length > 1 ? "s" : ""} sent.`
          : "",
        missing.length
          ? `No student account for: ${missing.join(", ")}. They need to sign up first.`
          : "",
        failed.length ? `Could not invite: ${failed.join(", ")}.` : "",
      ]
        .filter(Boolean)
        .join(" "),
    );
    if (sent.length) onInvited();
  }
  return (
    <aside className="card stack" aria-labelledby="invite-heading">
      <h2 id="invite-heading" className="display display-s">
        Invite students
      </h2>
      <p className="muted-v1">
        Add their email addresses. Each student gets an invitation to accept or
        decline when they sign in.
      </p>
      <form className="stack" onSubmit={(e) => void submit(e)}>
        <label htmlFor="invite-emails" className="caption">
          Emails, one per line
        </label>
        <textarea
          id="invite-emails"
          className="field"
          placeholder="student@example.com"
          value={text}
          disabled={disabled}
          onChange={(e) => setText(e.target.value)}
        />
        <button
          type="submit"
          className="b b-pri"
          disabled={disabled || busy || !text.trim()}
        >
          {busy ? "Sending…" : "Send invitations"}
        </button>
      </form>
      {result && (
        <p role="status" className="caption">
          {result}
        </p>
      )}
      <p className="caption">Students see this class only after accepting.</p>
    </aside>
  );
}

function Topics({ classId, archived }: { classId: string; archived: boolean }) {
  const [topics, reload] = useLoad(() => api.topics(classId), [classId]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function add(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await api.createTopic(classId, name.trim(), null);
      setName("");
      reload();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "The topic could not be added.",
      );
    }
  }
  return (
    <section className="card stack" aria-labelledby="topics-heading">
      <h2 id="topics-heading" className="display display-s">
        Topics and concepts
      </h2>
      {topics.state === "ready" && (
        <ul className="list">
          {topics.data.map((t) => (
            <TopicRow key={t.topic_id} topic={t} archived={archived} />
          ))}
          {!topics.data.length && <li className="caption">No topics yet.</li>}
        </ul>
      )}
      {!archived && (
        <form className="row" onSubmit={(e) => void add(e)}>
          <label htmlFor="new-topic" className="sr-only">
            New topic
          </label>
          <input
            id="new-topic"
            className="field"
            style={{ maxWidth: 320 }}
            placeholder="New topic, e.g. Loops"
            value={name}
            maxLength={200}
            onChange={(e) => setName(e.target.value)}
          />
          <button type="submit" className="b b-s b-sec" disabled={!name.trim()}>
            Add topic
          </button>
          {error && (
            <span role="alert" className="caption">
              {error}
            </span>
          )}
        </form>
      )}
    </section>
  );
}

function TopicRow({ topic, archived }: { topic: Topic; archived: boolean }) {
  const [concepts, reload] = useLoad(
    () => api.concepts(topic.topic_id),
    [topic.topic_id],
  );
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function add(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      await api.createConcept(topic.topic_id, name.trim());
      setName("");
      reload();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "The concept could not be added.",
      );
    }
  }
  return (
    <li
      className="list-item"
      style={{ flexDirection: "column", alignItems: "stretch" }}
    >
      <strong>{topic.name}</strong>
      <div className="row">
        {concepts.state === "ready" &&
          concepts.data.map((c) => (
            <span key={c.concept_id} className="chip chip-neutral">
              {c.name}
            </span>
          ))}
        {!archived && (
          <form className="row" onSubmit={(e) => void add(e)}>
            <label className="sr-only" htmlFor={`concept-${topic.topic_id}`}>
              New concept for {topic.name}
            </label>
            <input
              id={`concept-${topic.topic_id}`}
              className="field"
              style={{ maxWidth: 220, minHeight: 36 }}
              placeholder="Add a concept"
              value={name}
              maxLength={200}
              onChange={(e) => setName(e.target.value)}
            />
            <button
              type="submit"
              className="b b-s b-txt"
              disabled={!name.trim()}
            >
              Add
            </button>
          </form>
        )}
      </div>
      {error && (
        <p role="alert" className="caption">
          {error}
        </p>
      )}
    </li>
  );
}

function ClassSettings({
  classId,
  name,
  archived,
  onChanged,
}: {
  classId: string;
  name: string;
  archived: boolean;
  onChanged: () => void;
}) {
  const [newName, setNewName] = useState(name);
  const [confirm, setConfirm] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  if (archived) return null;
  async function rename(event: FormEvent) {
    event.preventDefault();
    try {
      await api.renameClass(classId, newName.trim());
      setMessage("Class renamed.");
      onChanged();
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "The class could not be renamed.",
      );
    }
  }
  async function archive(event: FormEvent) {
    event.preventDefault();
    try {
      await api.archiveClass(classId, confirm);
      setMessage("Class archived. Its records are kept and read-only.");
      onChanged();
    } catch (e) {
      setMessage(
        e instanceof Error ? e.message : "The class could not be archived.",
      );
    }
  }
  return (
    <section className="card stack" aria-labelledby="settings-heading">
      <h2 id="settings-heading" className="display display-s">
        Class settings
      </h2>
      <form className="row" onSubmit={(e) => void rename(e)}>
        <label htmlFor="class-name" className="caption">
          Class name
        </label>
        <input
          id="class-name"
          className="field"
          style={{ maxWidth: 360 }}
          value={newName}
          maxLength={200}
          onChange={(e) => setNewName(e.target.value)}
        />
        <button
          type="submit"
          className="b b-s b-sec"
          disabled={!newName.trim() || newName.trim() === name}
        >
          Rename
        </button>
      </form>
      <form className="row" onSubmit={(e) => void archive(e)}>
        <label htmlFor="archive-confirm" className="caption">
          To archive, type the class name
        </label>
        <input
          id="archive-confirm"
          className="field"
          style={{ maxWidth: 360 }}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <button
          type="submit"
          className="b b-s b-sec"
          disabled={confirm.trim() !== name}
        >
          Archive class
        </button>
      </form>
      {message && (
        <p role="status" className="caption">
          {message}
        </p>
      )}
    </section>
  );
}
