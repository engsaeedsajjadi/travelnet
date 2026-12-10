import { agencySchema, toAgencyPayload } from "./agency-schema";

describe("agency registration schema", () => {
  it("validates slug and national id", () => {
    const bad = agencySchema.safeParse({
      name_fa: "آژانس",
      slug: "Bad Slug",
      legal_name: "شرکت",
      national_id: "123",
    });
    expect(bad.success).toBe(false);
    const ok = agencySchema.safeParse({
      name_fa: "آژانس",
      slug: "safar-co",
      legal_name: "شرکت سفر",
      national_id: "",
    });
    expect(ok.success).toBe(true);
  });
  it("strips empty optionals", () => {
    expect(toAgencyPayload({ name_fa: "آ", slug: "abc", legal_name: "ش", city: "" })).toEqual({
      name_fa: "آ",
      slug: "abc",
      legal_name: "ش",
    });
  });
});
