import {
  createContext,
  useContext,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { api, type ClassSummary } from "../../lib/insync";
import { initials, useLoad } from "../student/useLoad";

type TeacherClass = {
  classes: ClassSummary[];
  current: ClassSummary | null;
  choose: (classId: string) => void;
  reload: () => void;
};
const ClassContext = createContext<TeacherClass | null>(null);
const STORAGE_KEY = "insync.teacher.class";

export function useTeacherClass(): TeacherClass {
  const value = useContext(ClassContext);
  if (!value) throw new Error("useTeacherClass must be used in TeacherLayout");
  return value;
}

function remembered(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

// Teacher shell (design V1 "Teacher" pages): class switcher and navigation.
// The API checks the teacher on every request (#21); this only lays out pages.
// Counts beside Recommendations, Quiz questions and Group proposals are sample
// values until those features exist (#33-#47).
export function TeacherLayout({ children }: { children: ReactNode }) {
  const { displayName, user, signOut } = useAuth();
  const navigate = useNavigate();
  const [loaded, reload] = useLoad(() => api.classes(), []);
  const [chosen, setChosen] = useState<string | null>(remembered);
  const classes =
    loaded.state === "ready"
      ? loaded.data.filter((c) => c.relation === "teacher")
      : [];
  const current =
    classes.find((c) => c.class_id === chosen) ??
    classes.find((c) => c.status === "active") ??
    classes[0] ??
    null;
  function choose(classId: string) {
    setChosen(classId);
    try {
      localStorage.setItem(STORAGE_KEY, classId);
    } catch {
      /* the choice just isn't remembered */
    }
  }
  const name = displayName ?? user?.email ?? "Teacher";
  return (
    <ClassContext.Provider value={{ classes, current, choose, reload }}>
      <div className="v1 v1-shell v1-teacher">
        <nav className="v1-sidebar" aria-label="Teacher">
          <NavLink to="/teacher" className="v1-brand" end>
            <span className="v1-brand-mark" aria-hidden="true">
              in
            </span>
            InSync
          </NavLink>
          <div className="stack" style={{ gap: 6 }}>
            <p className="eyebrow-v1" style={{ color: "#C9C5E8" }}>
              Class
            </p>
            {loaded.state === "loading" && (
              <span className="caption">Loading…</span>
            )}
            {classes.map((c) => (
              <button
                key={c.class_id}
                type="button"
                className="class-pick"
                aria-pressed={c.class_id === current?.class_id}
                onClick={() => choose(c.class_id)}
              >
                {c.name}
                {c.status === "archived" && " · archived"}
              </button>
            ))}
            <NewClass
              onCreated={(c) => {
                reload();
                choose(c.class_id);
              }}
            />
          </div>
          <div className="v1-nav">
            <NavLink to="/teacher" end>
              Dashboard
            </NavLink>
            <NavLink to="/teacher/recommendations">
              Recommendations <span className="chip chip-attention">4</span>
            </NavLink>
            <NavLink to="/teacher/questions">
              Quiz questions <span className="chip chip-attention">3</span>
            </NavLink>
            <NavLink to="/teacher/groups">
              Group proposals <span className="chip chip-attention">1</span>
            </NavLink>
            <NavLink to="/teacher/class">Class · students</NavLink>
            <NavLink to="/teacher/sessions">Sessions</NavLink>
            <NavLink to="/teacher/live">Live groups</NavLink>
            <NavLink to="/teacher/insights">Insights</NavLink>
            <NavLink to="/teacher/materials">Materials</NavLink>
            <NavLink to="/teacher/quizzes">Quizzes</NavLink>
          </div>
          <div className="v1-user">
            <span className="avatar" aria-hidden="true">
              {initials(name)}
            </span>
            <strong>{name}</strong>
          </div>
          <button
            type="button"
            className="b b-txt"
            style={{ color: "#fff" }}
            onClick={() => void signOut().then(() => navigate("/login"))}
          >
            Sign out
          </button>
        </nav>
        <main className="v1-main" id="main-content" tabIndex={-1}>
          {loaded.state === "error" ? (
            <p className="banner banner-danger" role="alert">
              {loaded.message}
            </p>
          ) : (
            children
          )}
        </main>
      </div>
    </ClassContext.Provider>
  );
}

// Creating a class is not designed yet (design/README.md); this is the
// smallest form for it: a name (#23 POST /classes).
function NewClass({ onCreated }: { onCreated: (c: ClassSummary) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => setError(null), [name]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const created = await api.createClass(name.trim());
      setName("");
      setOpen(false);
      onCreated(created);
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "The class could not be created.",
      );
    } finally {
      setBusy(false);
    }
  }
  if (!open)
    return (
      <button
        type="button"
        className="b b-txt"
        style={{ color: "#fff" }}
        onClick={() => setOpen(true)}
      >
        + New class
      </button>
    );
  return (
    <form className="stack" onSubmit={(e) => void submit(e)}>
      <label
        className="caption"
        style={{ color: "#fff" }}
        htmlFor="new-class-name"
      >
        Class name
      </label>
      <input
        id="new-class-name"
        className="field"
        value={name}
        maxLength={200}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      {error && (
        <p role="alert" className="caption" style={{ color: "#FFD0CC" }}>
          {error}
        </p>
      )}
      <div className="row">
        <button
          type="submit"
          className="b b-s b-tut"
          disabled={!name.trim() || busy}
        >
          Create
        </button>
        <button
          type="button"
          className="b b-s b-txt"
          style={{ color: "#fff" }}
          onClick={() => setOpen(false)}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

export function NoClass() {
  return (
    <section className="card stack">
      <h1 className="display display-m">Create your first class</h1>
      <p className="muted-v1">
        Use <strong>+ New class</strong> in the sidebar, or run{" "}
        <span className="mono">npm run demo:seed</span> to set up the demo class
        with its topics and materials.
      </p>
    </section>
  );
}
