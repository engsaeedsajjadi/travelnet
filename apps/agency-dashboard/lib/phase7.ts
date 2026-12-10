import { toPersianDigits } from "@travelnet/shared";

/** "۳ از ۵" / "۳ (نامحدود)" for a plan usage row. */
export function usageText(used: number, limit: number | null | undefined): string {
  if (limit === null || limit === undefined) return `${toPersianDigits(used)} (نامحدود)`;
  return `${toPersianDigits(used)} از ${toPersianDigits(limit)}`;
}

/** Share of a limit used, 0..100; null when unlimited. */
export function usagePercent(used: number, limit: number | null | undefined): number | null {
  if (limit === null || limit === undefined) return null;
  if (limit <= 0) return 100;
  return Math.min(100, Math.round((used / limit) * 100));
}

export function periodLabel(months: number): string {
  switch (months) {
    case 1:
      return "ماهانه";
    case 3:
      return "سه‌ماهه";
    case 6:
      return "شش‌ماهه";
    case 12:
      return "سالانه";
    default:
      return `${toPersianDigits(months)} ماهه`;
  }
}

export const LIMIT_LABELS: Record<string, string> = {
  members: "کاربران",
  branches: "شعب",
  monthly_bookings: "رزرو در ماه",
  products: "محصولات",
};

export const TICKET_CATEGORIES: Array<{ value: string; label: string }> = [
  { value: "booking", label: "رزرو" },
  { value: "payment", label: "پرداخت و مالی" },
  { value: "account", label: "حساب کاربری" },
  { value: "technical", label: "مشکل فنی" },
  { value: "other", label: "سایر" },
];

export const PRIORITIES: Array<{ value: string; label: string }> = [
  { value: "low", label: "کم" },
  { value: "normal", label: "عادی" },
  { value: "high", label: "زیاد" },
  { value: "urgent", label: "فوری" },
];

export const DISPUTE_REASONS: Array<{ value: string; label: string }> = [
  { value: "service_not_provided", label: "خدمت ارائه نشد" },
  { value: "quality", label: "کیفیت با توضیحات تطابق نداشت" },
  { value: "overcharge", label: "مبلغ اضافه دریافت شد" },
  { value: "cancellation", label: "اختلاف در لغو" },
  { value: "other", label: "سایر" },
];

export const SLA_LABEL: Record<string, { label: string; tone: "neutral" | "warning" | "danger" }> =
  {
    ok: { label: "در مهلت", tone: "neutral" },
    met: { label: "در مهلت پاسخ داده شد", tone: "neutral" },
    at_risk: { label: "نزدیک به پایان مهلت", tone: "warning" },
    breached: { label: "مهلت گذشته", tone: "danger" },
  };

export const ACTIVITY_KINDS: Array<{ value: string; label: string }> = [
  { value: "note", label: "یادداشت" },
  { value: "call", label: "تماس" },
  { value: "meeting", label: "جلسه" },
  { value: "task", label: "کار پیگیری" },
];

/** Comma/«،» separated tags → trimmed unique list. */
export function parseTags(text: string): string[] {
  return [
    ...new Set(
      text
        .split(/[,،]/)
        .map((t) => t.trim())
        .filter(Boolean),
    ),
  ];
}
