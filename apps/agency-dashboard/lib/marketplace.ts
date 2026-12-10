import { parseIrrInput } from "@travelnet/shared";

/** Validity choices offered in forms (hours). Times are computed on submit, in UTC ISO. */
export const VALIDITY_OPTIONS = [
  { value: "6", label: "۶ ساعت" },
  { value: "24", label: "۲۴ ساعت" },
  { value: "48", label: "۲ روز" },
  { value: "72", label: "۳ روز" },
  { value: "168", label: "۷ روز" },
];

export function hoursFromNow(hours: string | number, now: Date = new Date()): string {
  const h = Number(hours);
  if (!Number.isFinite(h) || h <= 0) throw new RangeError("hours must be positive");
  return new Date(now.getTime() + h * 3_600_000).toISOString();
}

/** Toman text typed by a person → integer rials as a JS number (safe-integer checked). */
export function tomanToRials(text: string): number {
  const rials = parseIrrInput(text, "IRT");
  if (rials <= 0n) throw new RangeError("Amount must be positive");
  if (rials > BigInt(Number.MAX_SAFE_INTEGER)) throw new RangeError("Amount too large");
  return Number(rials);
}

export function bpsToPercent(bps: number): string {
  return `${(bps / 100).toLocaleString("fa-IR", { maximumFractionDigits: 2 })}٪`;
}

export function percentToBps(text: string): number {
  const latin = text.replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d))).replace("٫", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(latin)) throw new RangeError("Enter a percentage");
  const [whole = "0", frac = ""] = latin.split(".");
  const bps = Number(whole) * 100 + Number(frac.padEnd(2, "0"));
  if (bps > 5000) throw new RangeError("At most 50%");
  return bps;
}

export const AUDIENCE_LABELS: Record<string, string> = {
  all: "همه تأمین‌کنندگان مرتبط",
  partners: "فقط همکاران فعال",
  supplier: "یک تأمین‌کننده مشخص",
};

export const REVISION_LABELS: Record<string, string> = {
  offer: "پیشنهاد",
  counter: "پیشنهاد متقابل",
  agree: "موافقت",
};

export function paxSummary(r: {
  adults: number;
  children: number;
  infants: number;
  units: number;
}): string {
  const parts: string[] = [];
  if (r.adults) parts.push(`${r.adults.toLocaleString("fa-IR")} بزرگسال`);
  if (r.children) parts.push(`${r.children.toLocaleString("fa-IR")} کودک`);
  if (r.infants) parts.push(`${r.infants.toLocaleString("fa-IR")} نوزاد`);
  if (r.units) parts.push(`${r.units.toLocaleString("fa-IR")} واحد`);
  return parts.join("، ");
}
