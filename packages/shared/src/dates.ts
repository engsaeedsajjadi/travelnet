/**
 * Dates: stored/transported as ISO-8601 UTC (Gregorian). Displayed in Asia/Tehran using
 * the Persian (Jalali) calendar via the built-in Intl calendar support.
 */
export const TEHRAN_TZ = "Asia/Tehran";

export function formatJalaliDate(
  iso: string | Date,
  style: "short" | "medium" | "long" = "medium",
): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  const opts: Intl.DateTimeFormatOptions =
    style === "short"
      ? { year: "numeric", month: "2-digit", day: "2-digit" }
      : style === "medium"
        ? { year: "numeric", month: "long", day: "numeric" }
        : { year: "numeric", month: "long", day: "numeric", weekday: "long" };
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", { ...opts, timeZone: TEHRAN_TZ }).format(d);
}

export function formatJalaliDateTime(iso: string | Date): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    year: "numeric",
    month: "long",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: TEHRAN_TZ,
  }).format(d);
}

/** Jalali y/m/d parts for a Gregorian instant (Latin digits), e.g. for a date picker. */
export function toJalaliParts(d: Date): { year: number; month: number; day: number } {
  const parts = new Intl.DateTimeFormat("en-US-u-ca-persian", {
    year: "numeric",
    month: "numeric",
    day: "numeric",
    timeZone: TEHRAN_TZ,
  }).formatToParts(d);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value);
  return { year: get("year"), month: get("month"), day: get("day") };
}

const DAY_MS = 86_400_000;

function cmp(a: { year: number; month: number; day: number }, y: number, m: number, d: number) {
  return a.year - y || a.month - m || a.day - d;
}

/**
 * Jalali date -> Gregorian ISO date (YYYY-MM-DD) as seen in Tehran.
 * Uses Intl's persian calendar as the source of truth and corrects an initial estimate,
 * so leap-year rules come from the platform's CLDR data rather than a hand-written table.
 */
export function jalaliToGregorianISO(year: number, month: number, day: number): string {
  // Noon UTC is the same calendar day in Tehran (UTC+3:30).
  let t = Date.UTC(year + 621, 2, 21, 12) + Math.round((month - 1) * 30.44 + (day - 1)) * DAY_MS;
  for (let i = 0; i < 40; i++) {
    const c = cmp(toJalaliParts(new Date(t)), year, month, day);
    if (c === 0) return new Date(t).toISOString().slice(0, 10);
    t += c > 0 ? -DAY_MS : DAY_MS;
  }
  throw new RangeError("Invalid Jalali date");
}

export function jalaliMonthLength(year: number, month: number): number {
  if (month <= 6) return 31;
  if (month <= 11) return 30;
  const lastDay = new Date(`${jalaliToGregorianISO(year, 12, 29)}T12:00:00Z`);
  return toJalaliParts(new Date(lastDay.getTime() + DAY_MS)).month === 12 ? 30 : 29;
}

export const JALALI_MONTHS = [
  "فروردین",
  "اردیبهشت",
  "خرداد",
  "تیر",
  "مرداد",
  "شهریور",
  "مهر",
  "آبان",
  "آذر",
  "دی",
  "بهمن",
  "اسفند",
] as const;
