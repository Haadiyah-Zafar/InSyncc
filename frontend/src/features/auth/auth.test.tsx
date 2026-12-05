import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Session, SupabaseClient, User } from "@supabase/supabase-js";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { authorizationHeader } from "../../lib/supabase";
import { AuthProvider, useAuth } from "./AuthContext";
import {
  LoginPage,
  NewPasswordPage,
  ResetRequestPage,
  SignupPage,
} from "./AuthPages";
import {
  Dashboard,
  RequireTeacher,
  TeacherArea,
  RequireSignedIn,
} from "./RequireAuth";

type Listener = (event: string, session: Session | null) => void;

// A fake of the Supabase auth methods the screens use. Events are emitted by the test.
function fakeClient(overrides: Record<string, unknown> = {}) {
  let listener: Listener | null = null;
  const auth = {
    onAuthStateChange: vi.fn((callback: Listener) => {
      listener = callback;
      return { data: { subscription: { unsubscribe: vi.fn() } } };
    }),
    getSession: vi
      .fn()
      .mockResolvedValue({ data: { session: null }, error: null }),
    signInWithPassword: vi.fn().mockResolvedValue({ data: {}, error: null }),
    signUp: vi
      .fn()
      .mockResolvedValue({ data: { session: null, user: {} }, error: null }),
    signOut: vi.fn(async () => {
      listener?.("SIGNED_OUT", null);
      return { error: null };
    }),
    resetPasswordForEmail: vi.fn().mockResolvedValue({ data: {}, error: null }),
    updateUser: vi.fn().mockResolvedValue({ data: {}, error: null }),
    ...overrides,
  };
  const client = { auth } as unknown as SupabaseClient;
  const emit = (event: string, session: Session | null) =>
    listener?.(event, session);
  return { client, auth, emit };
}

function sessionFor(
  appMetadata: Record<string, unknown>,
  userMetadata: Record<string, unknown> = {},
) {
  const user = {
    id: "user-1",
    email: "ada@example.com",
    app_metadata: appMetadata,
    user_metadata: userMetadata,
  } as unknown as User;
  return { access_token: "token-1", user } as unknown as Session;
}

function renderAt(
  path: string,
  client: SupabaseClient | null,
  state?: unknown,
) {
  // Same routes as App, under a test provider, so the pages can be exercised without the real client.
  return render(
    <AuthProvider client={client}>
      <MemoryRouter initialEntries={[state ? { pathname: path, state } : path]}>
        <Routes>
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
        </Routes>
      </MemoryRouter>
    </AuthProvider>,
  );
}

it("says sign-in is not configured instead of pretending to work", () => {
  renderAt("/login", null);
  expect(
    screen.getByText("Sign-in is not configured for this build."),
  ).toBeInTheDocument();
});

it("shows one generic failure for a wrong password and reveals nothing about the account", async () => {
  const { client, auth, emit } = fakeClient({
    signInWithPassword: vi.fn().mockResolvedValue({
      data: {},
      error: {
        status: 400,
        code: "invalid_credentials",
        message: "Invalid login credentials",
      },
    }),
  });
  const user = userEvent.setup();
  renderAt("/login", client);
  emit("INITIAL_SESSION", null);
  await user.type(screen.getByLabelText(/email/i), "ada@example.com");
  await user.type(screen.getByLabelText(/password/i), "wrong-password");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Email or password is incorrect. Check them and try again.",
  );
  expect(screen.queryByText(/Invalid login/)).not.toBeInTheDocument();
  expect(auth.signInWithPassword).toHaveBeenCalledWith({
    email: "ada@example.com",
    password: "wrong-password",
  });
});

it("signs in and goes to the dashboard with the name and student navigation", async () => {
  const { client, emit } = fakeClient();
  const user = userEvent.setup();
  renderAt("/login", client);
  emit("INITIAL_SESSION", null);
  await user.type(screen.getByLabelText(/email/i), "ada@example.com");
  await user.type(screen.getByLabelText(/password/i), "correct-password");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  emit("SIGNED_IN", sessionFor({ role: "student" }, { display_name: "Ada" }));
  expect(
    await screen.findByRole("heading", { name: "Welcome, Ada" }),
  ).toBeInTheDocument();
});

it("keeps protected pages closed until a session is known", async () => {
  const { client, emit } = fakeClient();
  renderAt("/dashboard", client);
  expect(screen.getByRole("status")).toHaveTextContent("Checking your session");
  emit("INITIAL_SESSION", null);
  expect(
    await screen.findByRole("heading", { name: "Sign in" }),
  ).toBeInTheDocument();
});

it("removes protected state and explains when the session ends without the user signing out", async () => {
  const { client, emit } = fakeClient();
  renderAt("/dashboard", client);
  emit(
    "INITIAL_SESSION",
    sessionFor({ role: "student" }, { display_name: "Ada" }),
  );
  expect(
    await screen.findByRole("heading", { name: "Welcome, Ada" }),
  ).toBeInTheDocument();
  emit("SIGNED_OUT", null);
  expect(
    await screen.findByRole("heading", { name: "Sign in" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Your session has ended. Sign in again to continue.",
  );
});

it("signs out this browser without the session-ended message", async () => {
  const { client, auth, emit } = fakeClient();
  const user = userEvent.setup();
  render(
    <AuthProvider client={client}>
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Routes>
          <Route
            path="/dashboard"
            element={
              <RequireSignedIn>
                <Dashboard />
              </RequireSignedIn>
            }
          />
          <Route path="/login" element={<LoginPage />} />
        </Routes>
        <SignOutButton />
      </MemoryRouter>
    </AuthProvider>,
  );
  emit(
    "INITIAL_SESSION",
    sessionFor({ role: "student" }, { display_name: "Ada" }),
  );
  await user.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(auth.signOut).toHaveBeenCalledWith({ scope: "local" });
  expect(
    await screen.findByRole("heading", { name: "Sign in" }),
  ).toBeInTheDocument();
  expect(screen.queryByText(/Your session has ended/)).not.toBeInTheDocument();
});

function SignOutButton() {
  const { status, signOut } = useAuth();
  if (status !== "signed-in") return null;
  return <button onClick={() => void signOut()}>Sign out</button>;
}

it("creates student accounts only: no role is sent at signup", async () => {
  const { client, auth } = fakeClient();
  const user = userEvent.setup();
  renderAt("/signup", client);
  await user.type(screen.getByLabelText(/display name/i), "Ada");
  await user.type(screen.getByLabelText(/email/i), "ada@example.com");
  await user.type(screen.getByLabelText(/password/i), "a-long-password");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByRole("status")).toHaveTextContent(
    "Check your email to confirm your account",
  );
  const call = auth.signUp.mock.calls[0][0];
  expect(call.options.data).toEqual({ display_name: "Ada" });
  expect(JSON.stringify(call)).not.toMatch(/teacher|role/);
});

it("shows the account service's password rule when signup refuses the password", async () => {
  const { client } = fakeClient({
    signUp: vi.fn().mockResolvedValue({
      data: {},
      error: {
        status: 422,
        code: "weak_password",
        message: "Password should be at least 6 characters.",
      },
    }),
  });
  const user = userEvent.setup();
  renderAt("/signup", client);
  await user.type(screen.getByLabelText(/display name/i), "Ada");
  await user.type(screen.getByLabelText(/email/i), "ada@example.com");
  await user.type(screen.getByLabelText(/password/i), "abc");
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Password should be at least 6 characters.",
  );
});

it("gives the same reset answer whether or not the address has an account", async () => {
  const { client, auth } = fakeClient();
  const user = userEvent.setup();
  renderAt("/reset-password", client);
  await user.type(screen.getByLabelText(/email/i), "nobody@example.com");
  await user.click(screen.getByRole("button", { name: "Send reset link" }));
  expect(await screen.findByRole("status")).toHaveTextContent(
    "If an account exists for that email, a reset link is on its way.",
  );
  expect(auth.resetPasswordForEmail).toHaveBeenCalledWith(
    "nobody@example.com",
    {
      redirectTo: `${window.location.origin}/account/new-password`,
    },
  );
});

it("asks for a new reset link when the recovery session is missing", async () => {
  const { client, emit } = fakeClient();
  renderAt("/account/new-password", client);
  emit("INITIAL_SESSION", null);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This reset link is missing or has expired.",
  );
});

it("checks the two new passwords match before saving", async () => {
  const { client, auth, emit } = fakeClient();
  const user = userEvent.setup();
  renderAt("/account/new-password", client);
  emit("PASSWORD_RECOVERY", sessionFor({ role: "student" }));
  await user.type(screen.getByLabelText(/^new password/i), "first-password");
  await user.type(
    screen.getByLabelText(/^confirm new password/i),
    "second-password",
  );
  await user.click(screen.getByRole("button", { name: "Save password" }));
  expect(screen.getByText("The passwords do not match.")).toBeInTheDocument();
  expect(auth.updateUser).not.toHaveBeenCalled();
});

it("keeps teacher-only pages closed for students, and open for teachers", async () => {
  const student = fakeClient();
  const { unmount } = renderAt("/teacher-area", student.client);
  student.emit(
    "INITIAL_SESSION",
    sessionFor({ role: "student" }, { display_name: "Ada" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Your account does not have teacher access.",
  );
  unmount();

  // A teacher name in user_metadata does not grant the role: only app_metadata counts.
  const spoofed = fakeClient();
  const spoofedRender = renderAt("/teacher-area", spoofed.client);
  spoofed.emit(
    "INITIAL_SESSION",
    sessionFor({ role: "student" }, { role: "teacher" }),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Your account does not have teacher access.",
  );
  spoofedRender.unmount();

  const teacher = fakeClient();
  renderAt("/teacher-area", teacher.client);
  teacher.emit("INITIAL_SESSION", sessionFor({ role: "teacher" }));
  expect(
    await screen.findByRole("heading", { name: "Teacher area" }),
  ).toBeInTheDocument();
});

it("attaches the access token to API requests only while signed in", async () => {
  const signedOut = fakeClient();
  expect(await authorizationHeader(signedOut.client)).toEqual({});
  const signedIn = fakeClient({
    getSession: vi.fn().mockResolvedValue({
      data: { session: sessionFor({ role: "student" }) },
      error: null,
    }),
  });
  expect(await authorizationHeader(signedIn.client)).toEqual({
    Authorization: "Bearer token-1",
  });
});
