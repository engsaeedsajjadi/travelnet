/**
 * Money conventions (see docs/DECISIONS.md ADR-005):
 * - The API always sends integer minor units + an ISO 4217 currency code.
 * - For IRR the minor unit is the Rial itself (no decimals).
 * - "Toman" (IRT) is a DISPLAY unit only: 1 Toman = 10 Rial. It is never sent to the API.
 * Amounts are bigint-safe strings or numbers; we never use floating point arithmetic.
 */
export type DisplayUnit = "IRR" | "IRT";

export interface Money {
  amount: number | string | bigint; // integer minor units
  currency: string; // ISO 4217, e.g. "IRR"
}

function toBigInt(v: Money["amount"]): bigint {
  if (typeof v === "bigint") return v;
  if (typeof v === "number") {
    if (!Number.isSafeInteger(v)) throw new RangeError("Money amount must be a safe integer");
    return BigInt(v);
  }
  if (!/^-?\d+$/.test(v)) throw new RangeError("Money amount must be an integer string");
  return BigInt(v);
}

export function formatMoney(
  m: Money,
  opts: { unit?: DisplayUnit; locale?: "fa" | "en" } = {},
): string {
  const unit = opts.unit ?? "IRT";
  const locale = opts.locale ?? "fa";
  let value = toBigInt(m.amount);
  let label: string;
  if (m.currency === "IRR") {
    if (unit === "IRT") {
      // Truncate toward zero; rial remainder below 10 is not displayable in toman.
      value = value / 10n;
      label = locale === "fa" ? "تومان" : "Toman";
    } else {
      label = locale === "fa" ? "ریال" : "IRR";
    }
  } else {
    label = m.currency;
  }
  const formatted = new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en-US").format(value);
  return `${formatted} ${label}`;
}

/** Parse a user-entered toman/rial value into integer rials (minor units for IRR). */
export function parseIrrInput(text: string, unit: DisplayUnit): bigint {
  const latin = text
    .replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))
    .replace(/[,،٬\s]/g, "");
  if (!/^\d+$/.test(latin)) throw new RangeError("Enter a whole number");
  const n = BigInt(latin);
  return unit === "IRT" ? n * 10n : n;
}
