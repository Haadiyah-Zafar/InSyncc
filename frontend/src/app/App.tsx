import { useEffect, useRef, type ReactNode } from "react";
import {
  Link,
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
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
import { StudentLayout } from "../features/student/StudentLayout";
import { TeacherLayout } from "../features/teacher/TeacherLayout";
import { TeacherDashboard } from "../features/teacher/TeacherDashboard";
import { ClassPage } from "../features/teacher/ClassPage";
import { MaterialsPage } from "../features/teacher/MaterialsPage";
import { StudentHome } from "../features/student/StudentHome";
import { SessionScreen, SessionStart } from "../features/student/Session";
import {
  AllSessions,
  BoardRedirect,
  SessionHistory,
} from "../features/student/History";
import {
  MyProgress,
  ScratchBoard,
  SuggestionExample,
} from "../features/student/SampleScreens";
import { GroupWorkspace } from "../features/group/GroupWorkspace";
import {
  GroupsPage,
  QuestionsPage,
  RecommendationsPage,
} from "../features/teacher/ReviewPages";
import { InsightsPage } from "../features/teacher/InsightsPage";
import { NewQuizPage, QuizzesPage } from "../features/teacher/QuizPages";
import { ObservePage, SessionsPage } from "../features/teacher/SessionPages";

export function App() {
  return (
    <AuthProvider>
      <Routes>
        {/* V1 design screens (design/README.md): no legacy header. */}
        <Route
          path="/login"
          element={
            <AuthLayout>
              <LoginPage />
            </AuthLayout>
          }
        />
        <Route
          path="/signup"
          element={
            <AuthLayout>
              <SignupPage />
            </AuthLayout>
          }
        />
        <Route
          path="/reset-password"
          element={
            <AuthLayout>
              <ResetRequestPage />
            </AuthLayout>
          }
        />
        <Route
          path="/account/new-password"
          element={
            <AuthLayout>
              <NewPasswordPage />
            </AuthLayout>
          }
        />
        <Route path="/dashboard" element={<RoleHome />} />
        <Route
          path="/student/*"
          element={
            <RequireSignedIn>
              <StudentRoutes />
            </RequireSignedIn>
          }
        />
        <Route
          path="/teacher/*"
          element={
            <RequireTeacher>
              <TeacherRoutes />
            </RequireTeacher>
          }
        />
        <Route path="*" element={<AppShell />} />
      </Routes>
    </AuthProvider>
  );
}

// Design V1 "00 Sign in": the hero panel beside the existing account forms.
function AuthLayout({ children }: { children: ReactNode }) {
  useEffect(() => {
    document.title = "Sign in | InSync";
  }, []);
  return (
    <div className="v1 auth-v1">
      <aside className="auth-hero">
        <Link to="/" className="v1-brand">
          <span className="v1-brand-mark" aria-hidden="true">
            in
          </span>
          InSync
        </Link>
        <div className="stack">
          <p className="eyebrow-v1">InSync · Programming Fundamentals</p>
          <h1 className="display display-xl">
            Your board.
            <br />
            Your tutor.
            <br />
            Your group.
          </h1>
          <p>
            Work through CS topics on your own board, ask the tutor when you're
            stuck, and solve problems with your group.
          </p>
        </div>
        <div className="auth-tree" aria-hidden="true">
          <span>50</span>
          <span>30</span>
          <span>70</span>
        </div>
      </aside>
      <div className="auth-panel">
        <main id="main-content" tabIndex={-1}>
          {children}
        </main>
      </div>
    </div>
  );
}

// Sends each role to its own home. Hiding links is not access control; the API
// checks every request (#21).
function RoleHome() {
  const { status, role } = useAuth();
  if (status === "loading") return <p role="status">Loading…</p>;
  if (status === "signed-out") return <Navigate to="/login" replace />;
  if (role === "student") return <Navigate to="/student" replace />;
  return <Navigate to="/teacher" replace />;
}

// Teacher screens (design V1 "Teacher"). Dashboard material gaps, Class and
// Materials are live; the other screens use sample values until their
// backends exist (see docs/demo-pathway.md).
function TeacherRoutes() {
  const page = (content: ReactNode) => <TeacherLayout>{content}</TeacherLayout>;
  return (
    <Routes>
      <Route index element={page(<TeacherDashboard />)} />
      <Route path="class" element={page(<ClassPage />)} />
      <Route path="materials" element={page(<MaterialsPage />)} />
      <Route path="recommendations" element={page(<RecommendationsPage />)} />
      <Route path="questions" element={page(<QuestionsPage />)} />
      <Route path="groups" element={page(<GroupsPage />)} />
      <Route path="insights" element={page(<InsightsPage />)} />
      <Route path="sessions" element={page(<SessionsPage />)} />
      <Route path="live" element={page(<ObservePage />)} />
      <Route path="quizzes" element={page(<QuizzesPage />)} />
      <Route path="quizzes/new" element={page(<NewQuizPage />)} />
      <Route path="*" element={<Navigate to="/teacher" replace />} />
    </Routes>
  );
}

function StudentRoutes() {
  const { role } = useAuth();
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = "InSync";
  }, [pathname]);
  if (role === "teacher") return <Navigate to="/teacher" replace />;
  const withLayout = (page: ReactNode) => <StudentLayout>{page}</StudentLayout>;
  return (
    <Routes>
      <Route index element={withLayout(<StudentHome />)} />
      <Route path="history" element={withLayout(<AllSessions />)} />
      <Route path="board" element={<BoardRedirect />} />
      <Route path="group" element={<GroupWorkspace />} />
      <Route path="progress" element={withLayout(<MyProgress />)} />
      <Route path="scratch" element={<ScratchBoard />} />
      <Route path="example" element={<SuggestionExample />} />
      <Route path="topics/:topicId/start" element={<SessionStart />} />
      <Route path="sessions/:sessionId" element={<SessionScreen />} />
      <Route
        path="sessions/:sessionId/history"
        element={withLayout(<SessionHistory />)}
      />
      <Route path="*" element={<Navigate to="/student" replace />} />
    </Routes>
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
