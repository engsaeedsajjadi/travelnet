import { existsSync, readFileSync } from "node:fs";
import type { Page } from "@playwright/test";

/** The dev/CI API runs the console SMS provider, which writes the OTP to its log. */
export const API_LOG = process.env.E2E_API_LOG ?? "/tmp/api.log";
export const hasApiLog = () => existsSync(API_LOG);

export function randomMobile(): string {
  return "0915" + String(Math.floor(Math.random() * 10_000_000)).padStart(7, "0");
}

function lastCode(mobile: string): string | null {
  const e164 = "+98" + mobile.slice(1);
  const lines = readFileSync(API_LOG, "utf8")
    .split("\n")
    .filter((l) => l.includes("SANDBOX_SMS") && l.includes(e164));
  const last = lines.at(-1);
  return last
    ? (JSON.parse(last) as { dev_otp_code_for_local_testing: string })
        .dev_otp_code_for_local_testing
    : null;
}

/** Sign in through the real login form; the page must already show it. */
export async function signIn(page: Page, mobile: string): Promise<void> {
  await page.getByLabel("شماره موبایل").fill(mobile);
  await page.getByRole("button", { name: "دریافت کد تایید" }).click();
  await page.getByLabel("کد تایید").waitFor();
  let code: string | null = null;
  for (let i = 0; i < 20 && !code; i++) {
    code = lastCode(mobile);
    if (!code) await page.waitForTimeout(250);
  }
  if (!code) throw new Error("OTP not found in API log");
  await page.getByLabel("کد تایید").fill(code);
  await page.getByRole("button", { name: "ورود", exact: true }).click();
}
