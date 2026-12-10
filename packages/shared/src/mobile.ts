import { toLatinDigits } from "./digits";

const MOBILE_RE = /^(?:\+98|0098|98|0)?(9\d{9})$/;

/** Mirrors the API's normalisation: returns +989XXXXXXXXX or null. */
export function normalizeIrMobile(raw: string): string | null {
  const cleaned = toLatinDigits(raw).replace(/[\s\-()]/g, "");
  const m = MOBILE_RE.exec(cleaned);
  return m ? `+98${m[1]}` : null;
}

export function isValidIrMobile(raw: string): boolean {
  return normalizeIrMobile(raw) !== null;
}
