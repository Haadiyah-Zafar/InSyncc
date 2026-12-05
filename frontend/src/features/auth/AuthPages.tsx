import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { Button } from "../../components/Button";
import { TextField } from "../../components/TextField";
import { useAuth, type AuthResult } from "./AuthContext";

function Notice({
  tone,
  children,
}: {
  tone: "error" | "info";
  children: string;
}) {
  return tone === "error" ? (
    <p role="alert" className="field-error">
      {children}
    </p>
  ) : (
    <p role="status" className="muted">
      {children}
    </p>
  );
}

// Shared shape for the account screens: one submit, one result message.
function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AuthResult | null>(null);
  async function run(action: () => Promise<AuthResult>) {
    setBusy(true);
    setResult(null);
    try {
      setResult(await action());
    } finally {
      setBusy(false);
    }
  }
  return { busy, result, run };
}

function ResultNote({ result }: { result: AuthResult | null }) {
  if (!result) return null;
  return result.ok ? (
    result.message ? (
      <Notice tone="info">{result.message}</Notice>
    ) : null
  ) : (
    <Notice tone="error">{result.message}</Notice>
  );
}

function UnavailableNote() {
  const { configured } = useAuth();
  if (configured) return null;
  return (
    <Notice tone="error">Sign-in is not configured for this build.</Notice>
  );
}

export function LoginPage() {
  const { status, notice, clearNotice, signIn } = useAuth();
  const location = useLocation();
  const from =
    (location.state as { from?: string } | null)?.from ?? "/dashboard";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, result, run } = useSubmit();

  if (status === "signed-in") return <Navigate to={from} replace />;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    clearNotice();
    void run(() => signIn(email.trim(), password));
  }

  return (
    <section className="page">
      <p className="eyebrow">Account</p>
      <h1>Sign in</h1>
      <UnavailableNote />
      {notice && <Notice tone="error">{notice}</Notice>}
      <ResultNote result={result} />
      <form onSubmit={submit}>
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <p>
          <Button type="submit" busy={busy} busyLabel="Signing in…">
            Sign in
          </Button>
        </p>
      </form>
      <p>
        <Link to="/reset-password">Forgot your password?</Link> ·{" "}
        <Link to="/signup">Create a student account</Link>
      </p>
    </section>
  );
}

export function SignupPage() {
  const { status, signUp } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, result, run } = useSubmit();

  if (status === "signed-in") return <Navigate to="/dashboard" replace />;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(() => signUp(name.trim(), email.trim(), password));
  }

  return (
    <section className="page">
      <p className="eyebrow">Account</p>
      <h1>Create a student account</h1>
      <p className="muted">
        Teacher accounts are set up by the InSync team, not from this form.
      </p>
      <UnavailableNote />
      <ResultNote result={result} />
      <form onSubmit={submit}>
        <TextField
          label="Display name"
          autoComplete="name"
          required
          maxLength={80}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          hint="The account service sets the minimum length and strength."
        />
        <p>
          <Button type="submit" busy={busy} busyLabel="Creating account…">
            Create account
          </Button>
        </p>
      </form>
      <p>
        Already have an account? <Link to="/login">Sign in</Link>
      </p>
    </section>
  );
}

export function ResetRequestPage() {
  const { requestPasswordReset } = useAuth();
  const [email, setEmail] = useState("");
  const { busy, result, run } = useSubmit();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(() => requestPasswordReset(email.trim()));
  }

  return (
    <section className="page">
      <p className="eyebrow">Account</p>
      <h1>Reset your password</h1>
      <UnavailableNote />
      <ResultNote result={result} />
      <form onSubmit={submit}>
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <p>
          <Button type="submit" busy={busy} busyLabel="Sending…">
            Send reset link
          </Button>
        </p>
      </form>
      <p>
        <Link to="/login">Back to sign in</Link>
      </p>
    </section>
  );
}

export function NewPasswordPage() {
  const { status, updatePassword } = useAuth();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const { busy, result, run } = useSubmit();

  // The reset link signs the browser in for recovery. Without that session, ask for a new link.
  if (status === "signed-out") {
    return (
      <section className="page">
        <p className="eyebrow">Account</p>
        <h1>Set a new password</h1>
        <Notice tone="error">
          This reset link is missing or has expired. Request a new one.
        </Notice>
        <p>
          <Link to="/reset-password">Request a new reset link</Link>
        </p>
      </section>
    );
  }

  if (result?.ok) return <Navigate to="/dashboard" replace />;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const different = password !== confirm;
    setMismatch(different);
    if (different) return;
    void run(() => updatePassword(password));
  }

  return (
    <section className="page">
      <p className="eyebrow">Account</p>
      <h1>Set a new password</h1>
      <ResultNote result={result} />
      <form onSubmit={submit}>
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <TextField
          label="Confirm new password"
          type="password"
          autoComplete="new-password"
          required
          value={confirm}
          onChange={(event) => setConfirm(event.target.value)}
          error={mismatch ? "The passwords do not match." : undefined}
        />
        <p>
          <Button type="submit" busy={busy} busyLabel="Saving…">
            Save password
          </Button>
        </p>
      </form>
    </section>
  );
}
