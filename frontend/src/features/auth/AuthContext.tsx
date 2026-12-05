import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Session, SupabaseClient, User } from "@supabase/supabase-js";
import { supabase as configuredClient } from "../../lib/supabase";

// Role comes from the account's app_metadata, which only the service key can write (seeded teachers,
// decision A1). Self-signup never sets it, so a student cannot grant themselves teacher access.
// The client uses the role only to show navigation; FastAPI checks it on every request (#21).
export type Role = "student" | "teacher";
export type AuthStatus = "loading" | "signed-out" | "signed-in";
export type AuthResult =
  { ok: true; message?: string } | { ok: false; message: string };

export const NOT_CONFIGURED = "Sign-in is not configured for this build.";
const SESSION_ENDED = "Your session has ended. Sign in again to continue.";
const SIGN_IN_FAILED =
  "Email or password is incorrect. Check them and try again.";
const SIGN_UP_FAILED =
  "We could not create that account. Check the details and try again.";
const RESET_FAILED = "The reset could not be started. Try again in a moment.";
const PASSWORD_FAILED =
  "The password could not be changed. Request a new reset link and try again.";
const TOO_MANY = "Too many attempts. Wait a moment and try again.";

export function roleOf(user: User): Role {
  return user.app_metadata?.role === "teacher" ? "teacher" : "student";
}

type AuthValue = {
  configured: boolean;
  status: AuthStatus;
  user: User | null;
  role: Role | null;
  displayName: string | null;
  notice: string | null;
  clearNotice: () => void;
  signIn: (email: string, password: string) => Promise<AuthResult>;
  signUp: (
    name: string,
    email: string,
    password: string,
  ) => Promise<AuthResult>;
  signOut: () => Promise<void>;
  requestPasswordReset: (email: string) => Promise<AuthResult>;
  updatePassword: (password: string) => Promise<AuthResult>;
};

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({
  client = configuredClient,
  children,
}: {
  client?: SupabaseClient | null;
  children: ReactNode;
}) {
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<AuthStatus>(
    client ? "loading" : "signed-out",
  );
  const [notice, setNotice] = useState<string | null>(null);
  const endingOnPurpose = useRef(false);

  useEffect(() => {
    if (!client) return;
    const { data } = client.auth.onAuthStateChange((event, next) => {
      setSession(next);
      setStatus(next ? "signed-in" : "signed-out");
      if (next) setNotice(null);
      // Supabase signs the browser out when a refresh fails: protected state is dropped above and
      // the sign-in page explains why.
      if (event === "SIGNED_OUT" && !endingOnPurpose.current)
        setNotice(SESSION_ENDED);
    });
    return () => data.subscription.unsubscribe();
  }, [client]);

  const value = useMemo<AuthValue>(() => {
    const user = session?.user ?? null;
    const unavailable: AuthResult = { ok: false, message: NOT_CONFIGURED };
    return {
      configured: client !== null,
      status,
      user,
      role: user ? roleOf(user) : null,
      displayName:
        (user?.user_metadata?.display_name as string | undefined) ?? null,
      notice,
      clearNotice: () => setNotice(null),
      async signIn(email, password) {
        if (!client) return unavailable;
        const { error } = await client.auth.signInWithPassword({
          email,
          password,
        });
        if (!error) return { ok: true };
        return {
          ok: false,
          message: error.status === 429 ? TOO_MANY : SIGN_IN_FAILED,
        };
      },
      async signUp(name, email, password) {
        if (!client) return unavailable;
        // Self-signup always creates a student: no role is sent.
        const { data, error } = await client.auth.signUp({
          email,
          password,
          options: { data: { display_name: name } },
        });
        if (error) {
          if (error.code === "weak_password")
            return { ok: false, message: error.message };
          return {
            ok: false,
            message: error.status === 429 ? TOO_MANY : SIGN_UP_FAILED,
          };
        }
        if (data.session) return { ok: true };
        // Email confirmation is on: the account exists or the address is already registered, and the
        // message is the same either way so it does not reveal which.
        return {
          ok: true,
          message: "Check your email to confirm your account, then sign in.",
        };
      },
      async signOut() {
        if (!client) return;
        endingOnPurpose.current = true;
        try {
          // Local scope: this browser only.
          await client.auth.signOut({ scope: "local" });
        } finally {
          endingOnPurpose.current = false;
        }
      },
      async requestPasswordReset(email) {
        if (!client) return unavailable;
        const { error } = await client.auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/account/new-password`,
        });
        if (error?.status === 429) return { ok: false, message: TOO_MANY };
        if (error) return { ok: false, message: RESET_FAILED };
        // Same answer whether or not the address has an account.
        return {
          ok: true,
          message:
            "If an account exists for that email, a reset link is on its way.",
        };
      },
      async updatePassword(password) {
        if (!client) return unavailable;
        const { error } = await client.auth.updateUser({ password });
        if (!error) return { ok: true };
        if (error.code === "weak_password")
          return { ok: false, message: error.message };
        return { ok: false, message: PASSWORD_FAILED };
      },
    };
  }, [client, session, status, notice]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
