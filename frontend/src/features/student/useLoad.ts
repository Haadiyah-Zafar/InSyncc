import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../lib/api";

export type Loaded<T> =
  | { state: "loading" }
  | { state: "error"; message: string; code?: string }
  | { state: "ready"; data: T };

/** Load data from the API; `reload` fetches again (after a change). */
export function useLoad<T>(
  load: () => Promise<T>,
  deps: unknown[],
): [Loaded<T>, () => void] {
  const [result, setResult] = useState<Loaded<T>>({ state: "loading" });
  const [tick, setTick] = useState(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(load, deps);
  useEffect(() => {
    let alive = true;
    run().then(
      (data) => alive && setResult({ state: "ready", data }),
      (error: unknown) =>
        alive &&
        setResult({
          state: "error",
          message:
            error instanceof Error ? error.message : "Something went wrong.",
          code: error instanceof ApiError ? error.code : undefined,
        }),
    );
    return () => {
      alive = false;
    };
  }, [run, tick]);
  return [result, () => setTick((n) => n + 1)];
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]!.toUpperCase())
    .join("");
}

export function greeting(now = new Date()): string {
  const hour = now.getHours();
  return hour < 12
    ? "Good morning"
    : hour < 18
      ? "Good afternoon"
      : "Good evening";
}
