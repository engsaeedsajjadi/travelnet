import { tomanToRial } from "./money";

describe("tomanToRial", () => {
  it("converts toman to rials and only accepts zero when asked", () => {
    expect(tomanToRial("۳٬۰۰۰")).toBe(30_000);
    expect(tomanToRial("0")).toBeNull();
    expect(tomanToRial("0", true)).toBe(0);
    expect(tomanToRial("1.5")).toBeNull();
  });
});
