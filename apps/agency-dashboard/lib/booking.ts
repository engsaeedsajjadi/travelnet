export {
  counts,
  emptyPassenger,
  PAX_LABELS,
  passengerErrors,
  passengerPayload,
  resizePassengers,
  type PassengerForm,
  type PaxType,
} from "@travelnet/shared";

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
