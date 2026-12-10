import { parseIrrInput } from "@travelnet/shared";

/** Toman typed by staff -> integer rials (0 allowed when `allowZero`), or null when invalid. */
export function tomanToRial(text: string, allowZero = false): number | null {
  try {
    const r = parseIrrInput(text.trim(), "IRT");
    if (r < 0n || (!allowZero && r === 0n) || r > BigInt(Number.MAX_SAFE_INTEGER)) return null;
    return Number(r);
  } catch {
    return null;
  }
}
