import { codeSchema, mobileSchema } from "./otp-login";

describe("login form validation", () => {
  it("accepts Persian-digit mobiles and rejects landlines", () => {
    expect(mobileSchema.safeParse({ mobile: "۰۹۱۲۱۲۳۴۵۶۷" }).success).toBe(true);
    expect(mobileSchema.safeParse({ mobile: "02188888888" }).success).toBe(false);
  });
  it("normalises Persian OTP digits", () => {
    const r = codeSchema.safeParse({ code: "۱۲۳۴۵۶" });
    expect(r.success && r.data.code).toBe("123456");
    expect(codeSchema.safeParse({ code: "12345" }).success).toBe(false);
  });
});
