import { isValidIranNationalId, isValidPassportNumber, toLatinDigits } from "@travelnet/shared";

export type PaxType = "adult" | "child" | "infant";

export interface PassengerForm {
  pax_type: PaxType;
  first_name: string;
  last_name: string;
  first_name_en: string;
  last_name_en: string;
  gender: "" | "male" | "female";
  birth_date: string | null;
  nationality: string;
  document_type: "national_id" | "passport";
  document_number: string;
  document_expiry: string | null;
}

export const PAX_LABELS: Record<PaxType, string> = {
  adult: "بزرگسال",
  child: "کودک",
  infant: "نوزاد",
};

export function emptyPassenger(pax_type: PaxType = "adult"): PassengerForm {
  return {
    pax_type,
    first_name: "",
    last_name: "",
    first_name_en: "",
    last_name_en: "",
    gender: "",
    birth_date: null,
    nationality: "IR",
    document_type: "national_id",
    document_number: "",
    document_expiry: null,
  };
}

/** Grow or shrink the passenger list to match the counts, keeping what was typed. */
export function resizePassengers(
  current: PassengerForm[],
  counts: Record<PaxType, number>,
): PassengerForm[] {
  const out: PassengerForm[] = [];
  for (const t of ["adult", "child", "infant"] as const) {
    const mine = current.filter((p) => p.pax_type === t);
    for (let i = 0; i < counts[t]; i++) out.push(mine[i] ?? emptyPassenger(t));
  }
  return out;
}

/** Per-passenger error messages (Persian), keyed by index; empty when the form is valid. */
export function passengerErrors(list: PassengerForm[]): Record<number, string> {
  const errors: Record<number, string> = {};
  const seen = new Set<string>();
  list.forEach((p, i) => {
    const doc = toLatinDigits(p.document_number).trim().toUpperCase();
    if (!p.first_name.trim() || !p.last_name.trim()) errors[i] = "نام و نام خانوادگی لازم است.";
    else if (p.document_type === "national_id" && !isValidIranNationalId(doc))
      errors[i] = "کد ملی معتبر نیست.";
    else if (p.document_type === "passport" && !isValidPassportNumber(doc))
      errors[i] = "شماره گذرنامه معتبر نیست.";
    else if (p.pax_type !== "adult" && !p.birth_date)
      errors[i] = "تاریخ تولد برای کودک و نوزاد لازم است.";
    else if (seen.has(`${p.document_type}:${doc}`)) errors[i] = "شماره مدرک تکراری است.";
    seen.add(`${p.document_type}:${doc}`);
  });
  return errors;
}

export function passengerPayload(p: PassengerForm): Record<string, unknown> {
  return {
    pax_type: p.pax_type,
    first_name: p.first_name.trim(),
    last_name: p.last_name.trim(),
    first_name_en: p.first_name_en.trim() || null,
    last_name_en: p.last_name_en.trim() || null,
    gender: p.gender || null,
    birth_date: p.birth_date,
    nationality: p.nationality,
    document_type: p.document_type,
    document_number: toLatinDigits(p.document_number).trim().toUpperCase(),
    document_expiry: p.document_expiry,
  };
}

export function counts(list: PassengerForm[]): Record<PaxType, number> {
  return {
    adult: list.filter((p) => p.pax_type === "adult").length,
    child: list.filter((p) => p.pax_type === "child").length,
    infant: list.filter((p) => p.pax_type === "infant").length,
  };
}

/** A fresh key per booking attempt; the form keeps it across retries of the same attempt. */
export function newIdempotencyKey(): string {
  return `bk-${crypto.randomUUID()}`;
}

export const SIDE_LABELS: Record<string, string> = {
  agency: "آژانس",
  customer: "مشتری",
  supplier: "تأمین‌کننده",
  platform: "تراول‌نت",
  system: "سیستم",
};
