import { describe, expect, it } from "vitest";
import { loginHref, safeNext } from "./next-path";

describe("safeNext", () => {
  it("keeps same-site paths and rejects everything else", () => {
    expect(safeNext("/book/abc?date=2027-01-09")).toBe("/book/abc?date=2027-01-09");
    expect(safeNext("https://evil.example")).toBe("/account");
    expect(safeNext("//evil.example")).toBe("/account");
    expect(safeNext("/\\evil.example")).toBe("/account");
    expect(safeNext(null)).toBe("/account");
  });
  it("builds an encoded login link", () => {
    expect(loginHref("/book/x?a=1&b=2")).toBe("/login?next=%2Fbook%2Fx%3Fa%3D1%26b%3D2");
  });
});
