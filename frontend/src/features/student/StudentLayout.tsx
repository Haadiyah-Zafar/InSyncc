import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { api } from "../../lib/insync";
import { initials, useLoad } from "./useLoad";

// Student shell (design V1 "01 Home"): sidebar with the main places, the class
// and the learner. Access is decided by the API on every request (#21).
export function StudentLayout({ children }: { children: ReactNode }) {
  const { displayName, user, signOut } = useAuth();
  const navigate = useNavigate();
  const [classes] = useLoad(() => api.classes(), []);
  const name = displayName ?? user?.email ?? "Student";
  const current =
    classes.state === "ready"
      ? classes.data.find((c) => c.relation === "enrolled")
      : undefined;
  return (
    <div className="v1 v1-shell">
      <aside className="v1-sidebar">
        <NavLink to="/student" className="v1-brand" end>
          <span className="v1-brand-mark" aria-hidden="true">
            in
          </span>
          InSync
        </NavLink>
        <nav className="v1-nav" aria-label="Main">
          <NavLink to="/student" end>
            Home
          </NavLink>
          <NavLink to="/student/board">Personal board</NavLink>
          <NavLink to="/student/group">
            Group work <span className="chip chip-shared">Live</span>
          </NavLink>
          <NavLink to="/student/progress">My progress</NavLink>
          <NavLink to="/student/history">Session history</NavLink>
        </nav>
        <div className="v1-side-card">
          <p className="eyebrow-v1">Your class</p>
          {current ? (
            <>
              <strong>{current.name}</strong>
              <p className="caption">{current.teacher_name}</p>
            </>
          ) : (
            <p className="caption">
              {classes.state === "loading"
                ? "Loading…"
                : "No class yet. Accept your teacher's invitation on Home."}
            </p>
          )}
        </div>
        <div className="v1-user">
          <span className="avatar" aria-hidden="true">
            {initials(name)}
          </span>
          <div>
            <strong>{name}</strong>
            <p className="caption">Student</p>
          </div>
        </div>
        <button
          type="button"
          className="b b-txt"
          onClick={() => void signOut().then(() => navigate("/login"))}
        >
          Sign out
        </button>
      </aside>
      <main className="v1-main" id="main-content" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
