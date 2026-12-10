"use client";

import { isApiError, toApiError } from "@travelnet/contracts";

const AGENCY_KEY = "tn-agency";

export function getSelectedAgency(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(AGENCY_KEY);
}

export function setSelectedAgency(id: string | null): void {
  if (id) localStorage.setItem(AGENCY_KEY, id);
  else localStorage.removeItem(AGENCY_KEY);
}

/**
 * Minimal typed fetch against the app's BFF proxy. Tokens never reach JS: the proxy reads
 * the httpOnly cookie. The selected agency (a *selection*, verified server-side) is sent as
 * X-Agency-ID.
 */
export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown; agency?: boolean } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (init.body !== undefined) headers["content-type"] = "application/json";
  if (init.agency) {
    const a = getSelectedAgency();
    if (a) headers["x-agency-id"] = a;
  }
  const res = await fetch(`/bff/api/v1${path}`, {
    method: init.method ?? "GET",
    headers,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    credentials: "same-origin",
  });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => undefined);
  if (!res.ok) throw toApiError(res.status, data);
  return data as T;
}

export async function authCall<T>(action: string, body?: unknown): Promise<T> {
  const res = await fetch(`/bff/auth/${action}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => undefined);
  if (!res.ok) throw toApiError(res.status, data);
  return data as T;
}

const MESSAGES: Record<string, string> = {
  otp_invalid: "کد وارد شده نادرست یا منقضی است.",
  rate_limited: "تعداد درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید.",
  account_suspended: "حساب کاربری شما تعلیق شده است.",
  bad_credentials: "شماره موبایل یا رمز عبور نادرست است.",
  not_a_member: "شما عضو این آژانس نیستید.",
  agency_inactive: "آژانس تعلیق شده است.",
  privilege_escalation: "امکان اعطای این سطح دسترسی را ندارید.",
  mfa_required: "برای این بخش، ورود دومرحله‌ای لازم است.",
  mfa_invalid: "کد ورود دومرحله‌ای نادرست است.",
  slug_taken: "این شناسه قبلاً ثبت شده است.",
  agency_exists: "آژانسی با این مشخصات قبلاً ثبت شده است.",
  legal_info_locked: "اطلاعات حقوقی آژانس احراز شده فقط توسط پشتیبانی قابل تغییر است.",
  last_owner: "آژانس باید حداقل یک مدیرعامل فعال داشته باشد.",
  self_action: "امکان انجام این عملیات روی حساب خودتان وجود ندارد.",
  already_member: "این کاربر قبلاً عضو آژانس است.",
  validation_error: "اطلاعات وارد شده معتبر نیست.",
  invalid_state: "این عملیات در وضعیت فعلی امکان‌پذیر نیست.",
  forbidden: "دسترسی لازم را ندارید.",
};

export function errorMessage(err: unknown): string {
  if (isApiError(err)) return MESSAGES[err.code] ?? err.message;
  return "خطای غیرمنتظره رخ داد. اتصال اینترنت را بررسی کنید.";
}
