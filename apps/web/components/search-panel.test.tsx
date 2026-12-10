import { validateSearch } from "./search-panel";

describe("validateSearch", () => {
  it("requires origin, destination and date for flights", () => {
    const e = validateSearch({ service: "flight", origin: "", destination: "", date: null });
    expect(Object.keys(e).sort()).toEqual(["date", "destination", "origin"]);
  });
  it("rejects identical origin and destination", () => {
    const e = validateSearch({
      service: "train",
      origin: "تهران",
      destination: "تهران",
      date: "2026-12-20",
    });
    expect(e.destination).toBeDefined();
  });
  it("hotels need no origin", () => {
    expect(
      validateSearch({ service: "hotel", origin: "", destination: "شیراز", date: "2026-12-20" }),
    ).toEqual({});
  });
});
