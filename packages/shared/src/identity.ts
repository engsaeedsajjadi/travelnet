import { toLatinDigits } from "./digits";

/**
 * Iranian national ID (کد ملی): 10 digits with a mod-11 check digit. Repeated-digit codes
 * are rejected. Mirrors the server-side check; the server remains authoritative.
 */
export function isValidIranNationalId(raw: string): boolean {
  const code = toLatinDigits(raw).trim();
  if (!/^\d{10}$/.test(code) || new Set(code).size === 1) return false;
  let total = 0;
  for (let i = 0; i < 9; i++) total += Number(code[i]) * (10 - i);
  total %= 11;
  const check = Number(code[9]);
  return total < 2 ? check === total : check === 11 - total;
}

/** Passport numbers: 6-9 Latin letters/digits, upper-cased. */
export function isValidPassportNumber(raw: string): boolean {
  return /^[A-Z0-9]{6,9}$/.test(toLatinDigits(raw).trim().toUpperCase());
}
