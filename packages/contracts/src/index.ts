import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown; request_id?: string | null };
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details?: unknown,
    public readonly requestId?: string | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Structural check. Prefer this over `instanceof`: bundlers may load this module twice
 * through different workspace symlinks, which breaks class identity.
 */
export function isApiError(e: unknown): e is ApiError {
  return (
    typeof e === "object" &&
    e !== null &&
    (e as { name?: unknown }).name === "ApiError" &&
    typeof (e as { status?: unknown }).status === "number"
  );
}

export function toApiError(status: number, body: unknown): ApiError {
  const e = (body as ApiErrorBody | undefined)?.error;
  return new ApiError(
    status,
    e?.code ?? "unknown_error",
    e?.message ?? "Request failed",
    e?.details,
    e?.request_id,
  );
}

/**
 * Browser-side typed client. It talks to the app's own BFF proxy (`/bff/api/v1/...`), which
 * attaches the httpOnly session cookie; the browser never handles raw tokens.
 */
export function createBrowserClient(agencyId?: string) {
  return createClient<paths>({
    baseUrl: "/bff",
    credentials: "same-origin",
    headers: agencyId ? { "X-Agency-ID": agencyId } : {},
  });
}

/** Unwraps an openapi-fetch result, throwing ApiError on failure. */
export async function unwrap<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await p;
  if (!response.ok) throw toApiError(response.status, error);
  return data as T;
}
