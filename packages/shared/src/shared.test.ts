import { describe, expect, it } from "vitest";
import {
  isValidIranNationalId,
  isValidPassportNumber,
  formatJalaliDate,
  formatMoney,
  normalizeIrMobile,
  parseIrrInput,
  toJalaliParts,
  toLatinDigits,
  toPersianDigits,
} from "./index";

describe("digits", () => {
  it("round-trips Persian digits", () => {
    expect(toPersianDigits(1405)).toBe("۱۴۰۵");
    expect(toLatinDigits("۰۹۱۲٣")).toBe("09123");
  });
});

describe("money", () => {
  it("formats IRR minor units as toman by default", () => {
    expect(formatMoney({ amount: 1_250_000, currency: "IRR" })).toBe("۱۲۵٬۰۰۰ تومان");
  });
  it("formats rial", () => {
    expect(formatMoney({ amount: "1250000", currency: "IRR" }, { unit: "IRR", locale: "en" })).toBe(
      "1,250,000 IRR",
    );
  });
  it("handles amounts above 2^53 via bigint strings", () => {
    expect(
      formatMoney({ amount: "90071992547409930", currency: "IRR" }, { unit: "IRR", locale: "en" }),
    ).toBe("90,071,992,547,409,930 IRR");
  });
  it("rejects fractional amounts", () => {
    expect(() => formatMoney({ amount: 1.5, currency: "IRR" })).toThrow();
  });
  it("parses toman input to rial", () => {
    expect(parseIrrInput("۱۲٬۵۰۰", "IRT")).toBe(125000n);
  });
});

describe("dates", () => {
  it("converts to Jalali in Tehran time", () => {
    // 2025-03-20T21:00Z is 1404-01-01 00:30 in Tehran (UTC+3:30)
    expect(toJalaliParts(new Date("2025-03-20T21:00:00Z"))).toEqual({
      year: 1404,
      month: 1,
      day: 1,
    });
    expect(formatJalaliDate("2025-03-20T21:00:00Z", "short")).toBe("۱۴۰۴/۰۱/۰۱");
  });
});

describe("mobile", () => {
  it("normalises Iranian mobiles", () => {
    expect(normalizeIrMobile("۰۹۱۲ ۱۲۳ ۴۵۶۷")).toBe("+989121234567");
    expect(normalizeIrMobile("02112345678")).toBeNull();
  });
});

import { jalaliMonthLength, jalaliToGregorianISO } from "./index";

describe("jalali conversion", () => {
  it("maps Nowruz 1404 to 2025-03-21", () => {
    expect(jalaliToGregorianISO(1404, 1, 1)).toBe("2025-03-21");
  });
  it("maps 1403/12/30 (leap) to 2025-03-20", () => {
    expect(jalaliToGregorianISO(1403, 12, 30)).toBe("2025-03-20");
    expect(jalaliMonthLength(1403, 12)).toBe(30);
    expect(jalaliMonthLength(1404, 12)).toBe(29);
  });
  it("round-trips every day of a year", () => {
    for (let m = 1; m <= 12; m++) {
      for (let d = 1; d <= jalaliMonthLength(1405, m); d++) {
        const iso = jalaliToGregorianISO(1405, m, d);
        expect(toJalaliParts(new Date(`${iso}T12:00:00Z`))).toEqual({
          year: 1405,
          month: m,
          day: d,
        });
      }
    }
  });
});

describe("identity documents", () => {
  it("checks the national ID check digit", () => {
    expect(isValidIranNationalId("0499370899")).toBe(true);
    expect(isValidIranNationalId("۰۴۹۹۳۷۰۸۹۹")).toBe(true);
    expect(isValidIranNationalId("0499370898")).toBe(false);
    expect(isValidIranNationalId("1111111111")).toBe(false);
    expect(isValidIranNationalId("12345")).toBe(false);
  });
  it("checks passport numbers", () => {
    expect(isValidPassportNumber("x12345678")).toBe(true);
    expect(isValidPassportNumber("AB-123")).toBe(false);
  });
});
