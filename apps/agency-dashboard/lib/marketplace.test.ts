import { describe, expect, it } from "vitest";
import { bpsToPercent, hoursFromNow, paxSummary, percentToBps, tomanToRials } from "./marketplace";

describe("marketplace helpers", () => {
  it("converts toman input to integer rials", () => {
    expect(tomanToRials("۸۵,۰۰۰,۰۰۰")).toBe(850_000_000);
    expect(() => tomanToRials("0")).toThrow();
    expect(() => tomanToRials("12.5")).toThrow();
  });

  it("parses percentages to basis points without floats", () => {
    expect(percentToBps("3.5")).toBe(350);
    expect(percentToBps("۲٫۲۵")).toBe(225);
    expect(percentToBps("0")).toBe(0);
    expect(() => percentToBps("51")).toThrow();
    expect(() => percentToBps("1.234")).toThrow();
    expect(bpsToPercent(350)).toContain("۳٫۵");
  });

  it("computes validity in UTC", () => {
    const now = new Date("2026-12-10T10:00:00Z");
    expect(hoursFromNow("24", now)).toBe("2026-12-11T10:00:00.000Z");
    expect(() => hoursFromNow("0", now)).toThrow();
  });

  it("summarises passengers", () => {
    expect(paxSummary({ adults: 2, children: 1, infants: 0, units: 0 })).toBe("۲ بزرگسال، ۱ کودک");
  });
});
