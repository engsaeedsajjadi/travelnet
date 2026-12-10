import { formatMoney, parseIrrInput } from "@travelnet/shared";

/** Same bound as the API's TopupIn (integer rials). */
export const MAX_PAYMENT_RIAL = 10_000_000_000;

/** Parse a toman amount typed by the user into integer rials, or return an error message. */
export function parseTopupToman(text: string): { rial: number } | { error: string } {
  let rial: bigint;
  try {
    rial = parseIrrInput(text.trim(), "IRT");
  } catch {
    return { error: "مبلغ را به عدد صحیح (تومان) وارد کنید." };
  }
  if (rial <= 0n) return { error: "مبلغ باید بیشتر از صفر باشد." };
  if (rial > BigInt(MAX_PAYMENT_RIAL))
    return { error: "سقف هر پرداخت آنلاین ۱ میلیارد تومان است." };
  return { rial: Number(rial) };
}

/** Signed amount for statements: "+۱۲۰ تومان" / "−۱۲۰ تومان". */
export function signedMoney(amount: number, currency: string): string {
  const abs = formatMoney({ amount: Math.abs(amount), currency });
  if (amount > 0) return `+${abs}`;
  if (amount < 0) return `−${abs}`;
  return abs;
}

export { paymentResult } from "@travelnet/shared";
