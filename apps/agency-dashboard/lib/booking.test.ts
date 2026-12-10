import { describe, expect, it } from "vitest";
import {
  counts,
  emptyPassenger,
  newIdempotencyKey,
  passengerErrors,
  passengerPayload,
  resizePassengers,
} from "./booking";

const adult = (n: string) => ({
  ...emptyPassenger("adult"),
  first_name: "علی",
  last_name: "رضایی",
  document_number: n,
});

describe("booking helpers", () => {
  it("resizes passengers by type and keeps typed data", () => {
    const one = [adult("0499370899")];
    const list = resizePassengers(one, { adult: 2, child: 1, infant: 0 });
    expect(list.map((p) => p.pax_type)).toEqual(["adult", "adult", "child"]);
    expect(list[0]?.document_number).toBe("0499370899");
    expect(counts(list)).toEqual({ adult: 2, child: 1, infant: 0 });
    expect(resizePassengers(list, { adult: 1, child: 0, infant: 0 })).toHaveLength(1);
  });

  it("validates documents, names, child birth dates and duplicates", () => {
    expect(passengerErrors([adult("۰۴۹۹۳۷۰۸۹۹")])).toEqual({});
    expect(passengerErrors([adult("0499370898")])[0]).toMatch("کد ملی");
    expect(passengerErrors([{ ...adult("0499370899"), first_name: " " }])[0]).toMatch("نام");
    const child = { ...adult("0499370899"), pax_type: "child" as const };
    expect(passengerErrors([child])[0]).toMatch("تاریخ تولد");
    expect(passengerErrors([adult("0499370899"), adult("0499370899")])[1]).toMatch("تکراری");
    const passport = { ...adult("ab12345"), document_type: "passport" as const };
    expect(passengerErrors([passport])).toEqual({});
  });

  it("builds the API payload with Latin digits and nulls", () => {
    const p = passengerPayload(adult("۰۴۹۹۳۷۰۸۹۹"));
    expect(p.document_number).toBe("0499370899");
    expect(p.first_name_en).toBeNull();
    expect(p.gender).toBeNull();
  });

  it("makes unique idempotency keys", () => {
    const a = newIdempotencyKey();
    expect(a).toMatch(/^bk-[0-9a-f-]{36}$/);
    expect(newIdempotencyKey()).not.toBe(a);
  });
});
