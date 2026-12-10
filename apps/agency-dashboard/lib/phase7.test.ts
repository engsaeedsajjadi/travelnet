import { describe, expect, it } from "vitest";
import { parseTags, periodLabel, usagePercent, usageText } from "./phase7";

describe("plan usage", () => {
  it("shows used of limit in Persian digits, or unlimited", () => {
    expect(usageText(3, 5)).toBe("۳ از ۵");
    expect(usageText(2, null)).toBe("۲ (نامحدود)");
  });
  it("caps the percentage and treats a zero limit as full", () => {
    expect(usagePercent(1, 4)).toBe(25);
    expect(usagePercent(9, 4)).toBe(100);
    expect(usagePercent(0, 0)).toBe(100);
    expect(usagePercent(5, undefined)).toBeNull();
  });
  it("names billing periods", () => {
    expect(periodLabel(1)).toBe("ماهانه");
    expect(periodLabel(12)).toBe("سالانه");
  });
});

describe("parseTags", () => {
  it("splits on Latin and Persian commas and drops blanks and duplicates", () => {
    expect(parseTags("VIP، شرکتی, VIP ,  ")).toEqual(["VIP", "شرکتی"]);
  });
});
