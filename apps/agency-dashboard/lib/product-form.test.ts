import { describe, expect, it } from "vitest";
import { EMPTY_PRODUCT, tehranDateTime, toProductPayload } from "./product-form";

describe("toProductPayload", () => {
  it("builds a hotel payload without empty optional fields", () => {
    const p = toProductPayload({
      ...EMPTY_PRODUCT,
      title_fa: " هتل نمونه ",
      valid_from: "2026-03-21",
      city_id: "c1",
      star_rating: "4",
    });
    expect(p).toEqual({
      title_fa: "هتل نمونه",
      visibility: "public",
      valid_from: "2026-03-21",
      refundable: false,
      details: { service_type: "hotel", city_id: "c1", star_rating: 4 },
    });
  });

  it("computes tour nights and keeps Gregorian ISO dates", () => {
    const p = toProductPayload({
      ...EMPTY_PRODUCT,
      service_type: "tour",
      title_fa: "تور",
      valid_from: "2026-01-01",
      destination_city_id: "d",
      start_date: "2026-04-01",
      end_date: "2026-04-04",
    });
    expect(p.details).toMatchObject({ duration_nights: 3, start_date: "2026-04-01" });
  });

  it("uppercases flight codes and attaches the Tehran offset", () => {
    const p = toProductPayload({
      ...EMPTY_PRODUCT,
      service_type: "flight",
      title_fa: "پرواز",
      valid_from: "2026-01-01",
      airline_code: "ir",
      number: "452",
      origin_iata: "thr",
      destination_iata: "mhd",
      departure_at: "2026-03-01T08:00",
      arrival_at: "2026-03-01T09:30",
    });
    expect(p.details).toMatchObject({
      airline_code: "IR",
      origin_iata: "THR",
      departure_at: "2026-03-01T08:00:00+03:30",
    });
  });

  it("tehranDateTime ignores empty input", () => {
    expect(tehranDateTime("")).toBeUndefined();
  });
});
