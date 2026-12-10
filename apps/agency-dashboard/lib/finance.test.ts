import { describe, expect, it } from "vitest";
import { parseTopupToman, paymentResult, signedMoney } from "./finance";

describe("parseTopupToman", () => {
  it("converts toman to integer rials, Persian digits and separators included", () => {
    expect(parseTopupToman("۱۲٬۵۰۰")).toEqual({ rial: 125_000 });
    expect(parseTopupToman("1,000,000")).toEqual({ rial: 10_000_000 });
  });
  it("rejects decimals, zero, text and amounts over the limit", () => {
    expect(parseTopupToman("12.5")).toHaveProperty("error");
    expect(parseTopupToman("0")).toHaveProperty("error");
    expect(parseTopupToman("abc")).toHaveProperty("error");
    expect(parseTopupToman("1000000001")).toHaveProperty("error");
    expect(parseTopupToman("1000000000")).toEqual({ rial: 10_000_000_000 });
  });
});

describe("signedMoney", () => {
  it("shows the sign of a statement line", () => {
    expect(signedMoney(100, "IRR").startsWith("+")).toBe(true);
    expect(signedMoney(-100, "IRR").startsWith("−")).toBe(true);
    expect(signedMoney(0, "IRR")).not.toMatch(/^[+−]/);
  });
});

describe("paymentResult", () => {
  it("never reports an unverified payment as successful", () => {
    expect(paymentResult("succeeded").tone).toBe("success");
    expect(paymentResult("pending").tone).toBe("info");
    expect(paymentResult(undefined).tone).toBe("info");
    expect(paymentResult("failed").tone).toBe("danger");
  });
});
