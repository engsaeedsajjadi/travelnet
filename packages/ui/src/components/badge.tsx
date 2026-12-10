import type { ReactNode } from "react";
import { cn } from "../cn";

const tones = {
  neutral: "bg-surface-muted text-fg-muted",
  success: "bg-success/12 text-success",
  warning: "bg-warning/15 text-[oklch(0.5_0.12_70)] dark:text-warning",
  danger: "bg-danger/12 text-danger",
  info: "bg-accent/12 text-accent",
} as const;

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: keyof typeof tones;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}

/** Persian labels + tone for agency verification states. */
export const AGENCY_STATUS: Record<string, { label: string; tone: keyof typeof tones }> = {
  pending_verification: { label: "در انتظار احراز", tone: "warning" },
  verified: { label: "احراز شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  suspended: { label: "تعلیق شده", tone: "danger" },
};

export const SUPPLIER_STATUS = AGENCY_STATUS;

/** Persian labels + tone for catalogue product states. */
export const PRODUCT_STATUS: Record<string, { label: string; tone: keyof typeof tones }> = {
  draft: { label: "پیش‌نویس", tone: "neutral" },
  pending_review: { label: "در انتظار بررسی", tone: "warning" },
  published: { label: "منتشر شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  suspended: { label: "معلق", tone: "danger" },
  archived: { label: "بایگانی", tone: "neutral" },
};

export const SERVICE_LABELS: Record<string, string> = {
  flight: "پرواز",
  train: "قطار",
  bus: "اتوبوس",
  hotel: "هتل",
  tour: "تور",
  transfer: "ترانسفر",
};

type Tone = keyof typeof tones;

/** Marketplace states. */
export const PARTNERSHIP_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "در انتظار پاسخ", tone: "warning" },
  active: { label: "فعال", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  cancelled: { label: "لغو شده", tone: "neutral" },
  terminated: { label: "خاتمه‌یافته", tone: "neutral" },
};

export const RFQ_STATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: "باز", tone: "info" },
  awarded: { label: "واگذار شده", tone: "success" },
  cancelled: { label: "لغو شده", tone: "neutral" },
};

export const BOOKING_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_supplier: { label: "در انتظار تأیید تأمین‌کننده", tone: "warning" },
  confirmed: { label: "تأیید شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  cancelled: { label: "لغو شده", tone: "neutral" },
  expired: { label: "منقضی", tone: "neutral" },
};

export const PAYMENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  unpaid: { label: "پرداخت نشده", tone: "neutral" },
  pending: { label: "در حال پرداخت", tone: "info" },
  paid: { label: "پرداخت شده", tone: "success" },
  partially_refunded: { label: "بخشی بازپرداخت شده", tone: "warning" },
  refunded: { label: "بازپرداخت شده", tone: "neutral" },
};

/** Status of one gateway payment attempt (not of the booking). */
export const GATEWAY_PAYMENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "در انتظار درگاه", tone: "info" },
  succeeded: { label: "موفق", tone: "success" },
  failed: { label: "ناموفق", tone: "danger" },
  cancelled: { label: "انصراف", tone: "neutral" },
};

export const REFUND_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending: { label: "در صف اجرا", tone: "warning" },
  processing: { label: "در حال اجرا", tone: "info" },
  succeeded: { label: "انجام شد", tone: "success" },
  failed: { label: "ناموفق", tone: "danger" },
};

/** Persian names of journal entry kinds (ADR-016). */
export const LEDGER_KIND: Record<string, string> = {
  wallet_topup: "شارژ کیف پول",
  booking_payment: "پرداخت رزرو",
  overpayment: "پرداخت مازاد",
  recognition: "تسهیم وجه رزرو",
  booking_refund: "بازگشت وجه رزرو",
  gateway_refund: "بازپرداخت درگاه",
  psp_settlement: "تسویه درگاه",
  supplier_payout: "واریز به تأمین‌کننده",
  subscription_payment: "پرداخت اشتراک",
  dispute_refund: "بازگشت وجه (رأی اعتراض)",
};

export const SUBSCRIPTION_STATUS: Record<string, { label: string; tone: Tone }> = {
  trialing: { label: "دوره آزمایشی", tone: "info" },
  incomplete: { label: "در انتظار پرداخت", tone: "warning" },
  active: { label: "فعال", tone: "success" },
  past_due: { label: "سررسید گذشته", tone: "warning" },
  cancelled: { label: "لغو شده", tone: "neutral" },
  expired: { label: "منقضی", tone: "danger" },
};

export const INVOICE_STATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: "پرداخت‌نشده", tone: "warning" },
  paid: { label: "پرداخت شده", tone: "success" },
  void: { label: "باطل", tone: "neutral" },
};

export const PLAN_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "پیش‌نویس", tone: "neutral" },
  active: { label: "فعال", tone: "success" },
  archived: { label: "بایگانی", tone: "neutral" },
};

export const TICKET_STATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: "باز", tone: "info" },
  awaiting_requester: { label: "در انتظار پاسخ شما", tone: "warning" },
  resolved: { label: "حل شده", tone: "success" },
  closed: { label: "بسته", tone: "neutral" },
};

export const TICKET_PRIORITY: Record<string, { label: string; tone: Tone }> = {
  low: { label: "کم", tone: "neutral" },
  normal: { label: "عادی", tone: "info" },
  high: { label: "زیاد", tone: "warning" },
  urgent: { label: "فوری", tone: "danger" },
};

export const DISPUTE_STATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: "باز", tone: "info" },
  under_review: { label: "در حال بررسی", tone: "warning" },
  resolved: { label: "بازپرداخت شد", tone: "success" },
  rejected: { label: "رد شد", tone: "danger" },
  withdrawn: { label: "پس گرفته شد", tone: "neutral" },
};

export const CUSTOMER_STATUS: Record<string, { label: string; tone: Tone }> = {
  lead: { label: "سرنخ", tone: "info" },
  active: { label: "فعال", tone: "success" },
  inactive: { label: "غیرفعال", tone: "neutral" },
};

export const OFFER_STATUS: Record<string, { label: string; tone: Tone }> = {
  pending_agency: { label: "در انتظار آژانس", tone: "warning" },
  pending_supplier: { label: "در انتظار تأمین‌کننده", tone: "info" },
  accepted: { label: "پذیرفته شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
  declined: { label: "بسته شد", tone: "neutral" },
  withdrawn: { label: "پس گرفته شد", tone: "neutral" },
  expired: { label: "منقضی", tone: "neutral" },
};
