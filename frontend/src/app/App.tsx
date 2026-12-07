import { useEffect, useRef } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Button } from "../components/Button";
import { Home } from "../features/home/Home";
import { ServiceStatus } from "../features/status/ServiceStatus";
import { SharedEditorProof } from "../features/shared-editor/SharedEditorProof";
import { WhiteboardPreview } from "../features/whiteboard/WhiteboardPreview";
import { GroupingPreview } from "../features/grouping-preview/GroupingPreview";
import { QuizPreview } from "../features/quiz-preview/QuizPreview";
import { ProgressPreview } from "../features/progress-preview/ProgressPreview";
import { AuthProvider, useAuth } from "../features/auth/AuthContext";
import {
  LoginPage,
  NewPasswordPage,
  ResetRequestPage,
  SignupPage,
} from "../features/auth/AuthPages";
import {
  Dashboard,
  RequireSignedIn,
  RequireTeacher,
  TeacherArea,
} from "../features/auth/RequireAuth";

export function App() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}

// Navigation follows the session only. Hiding a link is not access control; FastAPI decides (#21).
function AccountNav() {
  const { status, role, signOut } = useAuth();
  if (status === "loading") return null;
  if (status === "signed-out")
    return (
      <>
        <NavLink to="/login">Sign in</NavLink>
        <NavLink to="/signup">Create account</NavLink>
      </>
    );
  return (
    <>
      <NavLink to="/dashboard">Dashboard</NavLink>
      {role === "teacher" && <NavLink to="/teacher-area">Teacher area</NavLink>}
      <Button onClick={() => void signOut()}>Sign out</Button>
    </>
  );
}

function AppShell() {
  const { pathname } = useLocation();
  const previous = useRef(pathname);
  const content = useRef<HTMLElement>(null);
  useEffect(() => {
    const titles: Record<string, string> = {
      "/": "Welcome",
      "/status": "Service status",
      "/whiteboard-preview": "Whiteboard preview",
      "/shared-editor-proof": "Shared editing proof",
      "/grouping-preview": "Grouping preview",
      "/quiz-preview": "Quiz preview",
      "/progress-preview": "Progress preview",
      "/login": "Sign in",
      "/signup": "Create account",
      "/reset-password": "Reset password",
      "/account/new-password": "Set a new password",
      "/dashboard": "Dashboard",
      "/teacher-area": "Teacher area",
    };
    document.title = `${titles[pathname] ?? "Page not found"} | InSync`;
    if (previous.current !== pathname) content.current?.focus();
    previous.current = pathname;
  }, [pathname]);
  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="site-header">
        <Link to="/" className="brand" aria-label="InSync home">
          <span aria-hidden="true" className="brand-mark">
            in
          </span>
          InSync
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Home
          </NavLink>
          <NavLink to="/status">Service status</NavLink>
          <NavLink to="/whiteboard-preview">Whiteboard preview</NavLink>
          <NavLink to="/shared-editor-proof">Shared editing proof</NavLink>
          <NavLink to="/grouping-preview">Grouping preview</NavLink>
          <NavLink to="/quiz-preview">Quiz preview</NavLink>
          <NavLink to="/progress-preview">Progress preview</NavLink>
          <AccountNav />
        </nav>
      </header>
      <main ref={content} tabIndex={-1} id="main-content">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/status" element={<ServiceStatus />} />
          <Route path="/whiteboard-preview" element={<WhiteboardPreview />} />
          <Route path="/shared-editor-proof" element={<SharedEditorProof />} />
          <Route path="/grouping-preview" element={<GroupingPreview />} />
          <Route path="/quiz-preview" element={<QuizPreview />} />
          <Route path="/progress-preview" element={<ProgressPreview />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/reset-password" element={<ResetRequestPage />} />
          <Route path="/account/new-password" element={<NewPasswordPage />} />
          <Route
            path="/dashboard"
            element={
              <RequireSignedIn>
                <Dashboard />
              </RequireSignedIn>
            }
          />
          <Route
            path="/teacher-area"
            element={
              <RequireTeacher>
                <TeacherArea />
              </RequireTeacher>
            }
          />
          <Route
            path="*"
            element={
              <section className="page">
                <p className="eyebrow">404</p>
                <h1>Page not found</h1>
                <p>That page isn’t available.</p>
                <Link to="/">Return home</Link>
              </section>
            }
          />
        </Routes>
      </main>
      <footer className="site-footer">
        <span>InSync</span>
        <span>Learn. Reflect. Connect.</span>
      </footer>
    </>
  );
}
