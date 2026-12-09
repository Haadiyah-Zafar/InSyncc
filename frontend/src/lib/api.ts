import { authorizationHeader } from "./supabase";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
    readonly requestId?: string,
    // The stable code from the P0-09 C1 envelope, e.g. "class_archived".
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export async function getJson<T>(
  path: string,
  decode: (value: unknown) => T,
  signal?: AbortSignal,
): Promise<T> {
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\"))
    throw new ApiError("Invalid API path.");
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel, { once: true });
  if (signal?.aborted) cancel();
  const timer = setTimeout(cancel, 10_000);
  try {
    // Signed-in requests carry the Supabase access token; FastAPI verifies it (#21).
    const headers = {
      Accept: "application/json",
      ...(await authorizationHeader()),
    };
    if (controller.signal.aborted)
      throw new DOMException("Request cancelled", "AbortError");
    const response = await fetch(`/api${path}`, {
      signal: controller.signal,
      credentials: "omit",
      headers,
    });
    const rawId = response.headers.get("X-Request-ID");
    const requestId =
      rawId && /^[a-f\d]{8}(-[a-f\d]{4}){3}-[a-f\d]{12}$/i.test(rawId)
        ? rawId
        : undefined;
    if (!response.ok)
      throw new ApiError(
        "The service is unavailable. Please try again.",
        response.status,
        requestId,
      );
    try {
      return decode(await response.json());
    } catch (error) {
      if (controller.signal.aborted) throw error;
      throw new ApiError(
        "The service returned an unexpected response.",
        response.status,
        requestId,
      );
    }
  } catch (error) {
    if (signal?.aborted)
      throw new DOMException("Request cancelled", "AbortError");
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      controller.signal.aborted
        ? "The request took too long. Please try again."
        : "Could not reach the service. Please try again.",
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}

type Method = "GET" | "POST" | "PATCH" | "DELETE";
export type RequestOptions = {
  json?: unknown;
  form?: FormData;
  timeoutMs?: number;
  signal?: AbortSignal;
};

// Every change carries an Idempotency-Key (P0-09 C2): a retried request finds the
// result of the first one instead of doing the work twice.
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

/**
 * Signed-in JSON request to the FastAPI backend (same-origin /api proxy).
 * Errors carry the envelope's code and message ({"error": {code, message}}), so
 * screens can show the backend's own wording. 204 returns undefined.
 */
export async function apiRequest<T>(
  method: Method,
  path: string,
  { json, form, timeoutMs = 15_000, signal }: RequestOptions = {},
  idempotencyKey?: string,
): Promise<T> {
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\"))
    throw new ApiError("Invalid API path.");
  const controller = new AbortController();
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, timeoutMs);
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(await authorizationHeader()),
  };
  if (method !== "GET")
    headers["Idempotency-Key"] = idempotencyKey ?? newIdempotencyKey();
  if (json !== undefined) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(`/api${path}`, {
      method,
      signal: controller.signal,
      credentials: "omit",
      headers,
      body: form ?? (json !== undefined ? JSON.stringify(json) : undefined),
    });
    const requestId = response.headers.get("X-Request-ID") ?? undefined;
    if (response.status === 204) return undefined as T;
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (!response.ok) {
      const error = (body as { error?: { code?: string; message?: string } })
        ?.error;
      throw new ApiError(
        error?.message ?? "The service is unavailable. Please try again.",
        response.status,
        requestId,
        error?.code,
      );
    }
    return body as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(
      controller.signal.aborted
        ? "The request took too long. Please try again."
        : "Could not reach the service. Please try again.",
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
}
