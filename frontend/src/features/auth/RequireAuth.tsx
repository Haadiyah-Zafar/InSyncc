import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";

function Checking() {
  return (
    <section className="page">
      <p role="status" className="muted">
        Checking your session…
      </p>
    </section>
  );
}

// Client-side routing only. FastAPI enforces access to the data behind these pages (#21).
export function RequireSignedIn({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const location = useLocation();
  if (status === "loading") return <Checking />;
  if (status === "signed-out")
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return children;
}

export function RequireTeacher({ children }: { children: ReactNode }) {
  const { status, role } = useAuth();
  const location = useLocation();
  if (status === "loading") return <Checking />;
  if (status === "signed-out")
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (role !== "teacher")
    return (
      <section className="page">
        <p className="eyebrow">Access denied</p>
        <h1>Teacher area</h1>
        <p role="alert" className="field-error">
          Your account does not have teacher access. If you are a teacher,
          contact the InSync team.
        </p>
        <p>
          <Link to="/dashboard">Back to your dashboard</Link>
        </p>
      </section>
    );
  return children;
}

export function Dashboard() {
  const { displayName, role } = useAuth();
  return (
    <section className="page">
      <p className="eyebrow">{role === "teacher" ? "Teacher" : "Student"}</p>
      <h1>
        Welcome
        {displayName ? `, ${displayName}` : ""}
      </h1>
      <p>Classes and learning activities are not available yet.</p>
      {role === "teacher" && (
        <p>
          <Link to="/teacher-area">Open the teacher area</Link>
        </p>
      )}
    </section>
  );
}

export function TeacherArea() {
  return (
    <section className="page">
      <p className="eyebrow">Teacher</p>
      <h1>Teacher area</h1>
      <p>Class management is not available yet.</p>
    </section>
  );
}
