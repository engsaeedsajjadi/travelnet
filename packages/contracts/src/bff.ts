/**
 * Backend-for-frontend helpers used by each Next.js app's route handlers.
 *
 * - Tokens live only in httpOnly, Secure (in production), SameSite=Strict cookies.
 * - `/bff/auth/*` performs login/refresh/logout against the API and sets cookies.
 * - `/bff/api/v1/*` forwards requests to the API with the bearer token, transparently
 *   refreshing once on 401. Mutating requests must carry a same-origin `Origin` header
 *   (CSRF defence in addition to SameSite=Strict).
 */
import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";

const ACCESS = "tn_at";
const REFRESH = "tn_rt";
const API_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8000";
const SECURE = process.env.NODE_ENV === "production";

interface TokenPair {
  access_token: string;
  refresh_token: string;
  expires_in: number;
}

function setTokens(res: NextResponse, t: TokenPair): void {
  const base = { httpOnly: true, secure: SECURE, sameSite: "strict" as const, path: "/" };
  res.cookies.set(ACCESS, t.access_token, { ...base, maxAge: t.expires_in });
  res.cookies.set(REFRESH, t.refresh_token, { ...base, maxAge: 60 * 60 * 24 * 30 });
}

function clearTokens(res: NextResponse): void {
  res.cookies.delete(ACCESS);
  res.cookies.delete(REFRESH);
}

/**
 * The app's public origin. Set APP_PUBLIC_ORIGIN in deployed environments (behind Nginx);
 * otherwise it is derived from the Host header the reverse proxy forwards.
 */
export function expectedOrigin(headers: Headers, fallback: string): string {
  const configured = process.env.APP_PUBLIC_ORIGIN;
  if (configured) return configured.replace(/\/$/, "");
  const host = headers.get("x-forwarded-host") ?? headers.get("host");
  if (!host) return fallback;
  const proto = headers.get("x-forwarded-proto") ?? new URL(fallback).protocol.replace(":", "");
  return `${proto}://${host}`;
}

export function isSameOrigin(method: string, headers: Headers, fallback: string): boolean {
  if (["GET", "HEAD", "OPTIONS"].includes(method)) return true;
  const origin = headers.get("origin");
  return origin !== null && origin === expectedOrigin(headers, fallback);
}

function sameOrigin(req: NextRequest): boolean {
  return isSameOrigin(req.method, req.headers, req.nextUrl.origin);
}

function forbidden(): NextResponse {
  return NextResponse.json(
    { error: { code: "csrf_rejected", message: "Cross-origin request rejected" } },
    { status: 403 },
  );
}

const PASS_HEADERS = [
  "content-type",
  "x-agency-id",
  "x-supplier-id",
  "idempotency-key",
  "user-agent",
];
const RELAY_HEADERS = [
  "content-type",
  "content-disposition",
  "x-content-type-options",
  "cache-control",
  "x-request-id",
];

async function callApi(
  path: string,
  init: { method: string; body?: BodyInit | null; headers: Headers; access?: string },
): Promise<Response> {
  const headers = new Headers();
  for (const h of PASS_HEADERS) {
    const v = init.headers.get(h);
    if (v) headers.set(h, v);
  }
  if (init.access) headers.set("authorization", `Bearer ${init.access}`);
  try {
    return await fetch(`${API_URL}${path}`, {
      method: init.method,
      headers,
      body: init.body,
      cache: "no-store",
    });
  } catch {
    // API unreachable: answer with the standard error envelope instead of crashing the route.
    return new Response(
      JSON.stringify({ error: { code: "upstream_unavailable", message: "Service unavailable" } }),
      { status: 502, headers: { "content-type": "application/json" } },
    );
  }
}

async function relay(apiRes: Response): Promise<NextResponse> {
  const body = apiRes.status === 204 ? null : await apiRes.arrayBuffer();
  const res = new NextResponse(body, { status: apiRes.status });
  for (const h of RELAY_HEADERS) {
    const v = apiRes.headers.get(h);
    if (v) res.headers.set(h, v);
  }
  return res;
}

const LOGIN_PATHS: Record<string, string> = {
  "otp/request": "/api/v1/auth/otp/request",
  "otp/verify": "/api/v1/auth/otp/verify",
  "password/login": "/api/v1/auth/password/login",
};

/** Handler for `app/bff/auth/[...action]/route.ts` (POST). */
export async function authHandler(
  req: NextRequest,
  ctx: { params: Promise<{ action: string[] }> },
): Promise<NextResponse> {
  if (!sameOrigin(req)) return forbidden();
  const action = (await ctx.params).action.join("/");
  const jar = await cookies();
  if (action === "logout") {
    const access = jar.get(ACCESS)?.value;
    if (access) {
      await callApi("/api/v1/auth/logout", { method: "POST", headers: req.headers, access });
    }
    const res = new NextResponse(null, { status: 204 });
    clearTokens(res);
    return res;
  }
  const target = LOGIN_PATHS[action];
  if (!target) return NextResponse.json({ error: { code: "not_found" } }, { status: 404 });
  const apiRes = await callApi(target, {
    method: "POST",
    headers: req.headers,
    body: await req.text(),
  });
  if (action === "otp/request" || !apiRes.ok) return relay(apiRes);
  const tokens = (await apiRes.json()) as TokenPair & Record<string, unknown>;
  const { access_token: _a, refresh_token: _r, ...publicPart } = tokens;
  const res = NextResponse.json(publicPart);
  setTokens(res, tokens);
  return res;
}

/** Handler for `app/bff/api/v1/[...path]/route.ts` (all methods). */
export async function proxyHandler(
  req: NextRequest,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  if (!sameOrigin(req)) return forbidden();
  const segments = (await ctx.params).path;
  if (segments.some((s) => s === ".." || s.includes("/"))) return forbidden();
  const path = `/api/v1/${segments.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const jar = await cookies();
  const body = ["GET", "HEAD"].includes(req.method) ? null : await req.arrayBuffer();
  let access = jar.get(ACCESS)?.value;
  let apiRes = await callApi(path, { method: req.method, headers: req.headers, body, access });
  let refreshed: TokenPair | null = null;
  const refresh = jar.get(REFRESH)?.value;
  if (apiRes.status === 401 && refresh) {
    const r = await callApi("/api/v1/auth/refresh", {
      method: "POST",
      headers: new Headers({ "content-type": "application/json" }),
      body: JSON.stringify({ refresh_token: refresh }),
    });
    if (r.ok) {
      refreshed = (await r.json()) as TokenPair;
      access = refreshed.access_token;
      apiRes = await callApi(path, { method: req.method, headers: req.headers, body, access });
    }
  }
  const res = await relay(apiRes);
  if (refreshed) setTokens(res, refreshed);
  else if (apiRes.status === 401) clearTokens(res);
  return res;
}
