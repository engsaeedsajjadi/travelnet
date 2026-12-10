import { describe, expect, it, vi } from "vitest";
import { ApiError, toApiError } from "./index";

describe("toApiError", () => {
  it("maps the API error envelope", () => {
    const e = toApiError(403, {
      error: { code: "not_a_member", message: "Not a member", request_id: "r1" },
    });
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe("not_a_member");
    expect(e.status).toBe(403);
    expect(e.requestId).toBe("r1");
  });
  it("tolerates non-envelope bodies", () => {
    expect(toApiError(502, "Bad gateway").code).toBe("unknown_error");
  });
});

import { isSameOrigin } from "./bff";

vi.mock("next/headers", () => ({ cookies: vi.fn() }));
vi.mock("next/server", () => ({ NextResponse: class {} }));

describe("CSRF origin check", () => {
  const h = (o: Record<string, string>) => new Headers(o);
  it("allows safe methods without Origin", () => {
    expect(isSameOrigin("GET", h({}), "http://x")).toBe(true);
  });
  it("requires matching Origin for mutations (behind a proxy)", () => {
    const headers = h({ origin: "http://localhost:8081", host: "localhost:8081" });
    expect(isSameOrigin("POST", headers, "http://0.0.0.0:3000")).toBe(true);
    expect(
      isSameOrigin(
        "POST",
        h({ origin: "https://evil.example", host: "localhost:8081" }),
        "http://0.0.0.0:3000",
      ),
    ).toBe(false);
    expect(isSameOrigin("POST", h({ host: "localhost:8081" }), "http://0.0.0.0:3000")).toBe(false);
  });
});
