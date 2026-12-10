"use client";

import { isApiError, toApiError } from "@travelnet/contracts";

const AGENCY_KEY = "tn-agency";
const SUPPLIER_KEY = "tn-supplier";

export function getSelectedAgency(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(AGENCY_KEY);
}

export function setSelectedAgency(id: string | null): void {
  if (id) localStorage.setItem(AGENCY_KEY, id);
  else localStorage.removeItem(AGENCY_KEY);
}

export function getSelectedSupplier(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(SUPPLIER_KEY);
}

export function setSelectedSupplier(id: string | null): void {
  if (id) localStorage.setItem(SUPPLIER_KEY, id);
  else localStorage.removeItem(SUPPLIER_KEY);
}

/**
 * Minimal typed fetch against the app's BFF proxy. Tokens never reach JS: the proxy reads
 * the httpOnly cookie. The selected agency (a *selection*, verified server-side) is sent as
 * X-Agency-ID.
 */
export async function api<T>(
  path: string,
  init: {
    method?: string;
    body?: unknown;
    agency?: boolean;
    supplier?: boolean;
    /** Sent as Idempotency-Key: reuse the same value when retrying the same request. */
    idempotencyKey?: string;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (init.idempotencyKey) headers["idempotency-key"] = init.idempotencyKey;
  const isForm = typeof FormData !== "undefined" && init.body instanceof FormData;
  if (init.body !== undefined && !isForm) headers["content-type"] = "application/json";
  if (init.agency) {
    const a = getSelectedAgency();
    if (a) headers["x-agency-id"] = a;
  }
  if (init.supplier) {
    const s = getSelectedSupplier();
    if (s) headers["x-supplier-id"] = s;
  }
  const res = await fetch(`/bff/api/v1${path}`, {
    method: init.method ?? "GET",
    headers,
    body: isForm
      ? (init.body as FormData)
      : init.body !== undefined
        ? JSON.stringify(init.body)
        : undefined,
    credentials: "same-origin",
  });
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => undefined);
  if (!res.ok) throw toApiError(res.status, data);
  return data as T;
}

/** Download a protected file through the BFF (keeps tenant headers) and save it. */
export async function downloadFile(
  path: string,
  fileName: string,
  init: { agency?: boolean; supplier?: boolean } = {},
): Promise<void> {
  const headers: Record<string, string> = {};
  const a = init.agency ? getSelectedAgency() : null;
  const s = init.supplier ? getSelectedSupplier() : null;
  if (a) headers["x-agency-id"] = a;
  if (s) headers["x-supplier-id"] = s;
  const res = await fetch(`/bff/api/v1${path}`, { headers, credentials: "same-origin" });
  if (!res.ok) throw toApiError(res.status, await res.json().catch(() => undefined));
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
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
  supplier_inactive: "حساب تأمین‌کننده تعلیق شده است.",
  supplier_exists: "تأمین‌کننده‌ای با این مشخصات قبلاً ثبت شده است.",
  supplier_not_verified: "ابتدا باید تأمین‌کننده توسط تراول‌نت احراز شود.",
  not_agency_owner: "فقط مدیرعامل آژانس می‌تواند آن را به‌عنوان تأمین‌کننده ثبت کند.",
  capability_missing: "این نوع خدمت در فهرست خدمات مجاز شما نیست.",
  instant_not_allowed: "رزرو آنی برای این خدمت مجاز نیست؛ حالت «درخواستی» را انتخاب کنید.",
  version_conflict: "این مورد هم‌زمان توسط شخص دیگری تغییر کرده است. صفحه را تازه کنید.",
  inventory_exists: "برای این واحد و تاریخ قبلاً ظرفیت ثبت شده است.",
  below_committed: "ظرفیت کل نمی‌تواند کمتر از ظرفیت نگه‌داشته‌شده و فروخته‌شده باشد.",
  no_active_contract: "تأمین‌کننده قرارداد فعال ندارد.",
  active_contract_exists: "تأمین‌کننده یک قرارداد فعال دارد؛ ابتدا آن را خاتمه دهید.",
  contract_exists: "قراردادی با این شماره قبلاً ثبت شده است.",
  connection_exists: "اتصال این ارائه‌دهنده قبلاً ثبت شده است.",
  connection_unverified: "ابتدا بررسی سلامت اتصال باید موفق باشد.",
  sandbox_mismatch: "آداپتور آزمایشی فقط برای اتصال آزمایشی قابل استفاده است.",
  unknown_provider: "این آداپتور روی سرور نصب نیست.",
  unsupported_file_type: "فقط فایل PDF، PNG یا JPEG پذیرفته می‌شود.",
  file_too_large: "حجم فایل بیش از حد مجاز است (حداکثر ۱۰ مگابایت).",
  invalid_reference: "شهر انتخاب‌شده معتبر نیست.",
  price_unavailable: "برای این تاریخ یا مسافر قیمتی تعریف نشده است.",
  date_out_of_range: "این محصول در تاریخ انتخابی ارائه نمی‌شود.",
  note_required: "ثبت توضیح الزامی است.",
  sms_unavailable: "سرویس پیامک در دسترس نیست.",
  payment_unavailable: "درگاه پرداخت پیکربندی نشده است.",
  upstream_unavailable: "سرور در دسترس نیست. کمی بعد دوباره تلاش کنید.",
  agency_not_verified: "ابتدا باید آژانس توسط تراول‌نت احراز شود.",
  partnership_exists: "درخواست همکاری با این طرف قبلاً ثبت شده یا فعال است.",
  partnership_not_found: "همکاری پیدا نشد.",
  self_partnership: "آژانس نمی‌تواند با پنل تأمین‌کننده خودش همکاری یا معامله کند.",
  supplier_not_found: "تأمین‌کننده پیدا نشد یا هنوز احراز نشده است.",
  agency_not_found: "آژانس پیدا نشد یا هنوز احراز نشده است.",
  no_active_partners: "هنوز همکار فعالی ندارید؛ استعلام را برای همه بفرستید.",
  rfq_not_found: "استعلام پیدا نشد.",
  rfq_closed: "این استعلام دیگر پیشنهاد نمی‌پذیرد.",
  rfq_not_open: "این استعلام دیگر باز نیست.",
  offer_exists: "شما برای این استعلام یک پیشنهاد فعال دارید.",
  offer_not_found: "پیشنهاد پیدا نشد.",
  offer_expired: "اعتبار این پیشنهاد تمام شده است.",
  stale_round: "طرف مقابل همین حالا پیشنهاد را تغییر داد. صفحه را تازه کنید.",
  stale_version: "این مورد هم‌زمان تغییر کرده است. صفحه را تازه کنید.",
  round_limit: "به سقف دورهای مذاکره رسیده‌اید.",
  product_mismatch: "محصول انتخابی باید منتشر شده و از همان نوع خدمت باشد.",
  currency_mismatch: "واحد پول محصول با استعلام یکی نیست.",
  sold_out: "ظرفیت کافی برای این تاریخ باقی نمانده است.",
  not_available: "برای این واحد و تاریخ ظرفیتی تعریف نشده است.",
  inventory_mismatch: "ظرفیت این رزرو با موجودی هم‌خوان نیست؛ با پشتیبانی تماس بگیرید.",
  idempotency_conflict: "این درخواست قبلاً با اطلاعات دیگری ثبت شده است. فرم را دوباره باز کنید.",
  booking_conflict: "ثبت رزرو هم‌زمان با درخواست دیگری انجام شد. دوباره تلاش کنید.",
  booking_not_found: "رزرو پیدا نشد.",
  hold_expired: "مهلت تأیید این رزرو تمام شده است.",
  too_late: "برای این تاریخ دیگر امکان درخواست رزرو نیست؛ مستقیماً با تأمین‌کننده تماس بگیرید.",
  price_lock_inactive: "این قیمت قفل‌شده دیگر قابل استفاده نیست.",
  price_lock_not_found: "قیمت قفل‌شده پیدا نشد.",
  product_not_found: "محصول پیدا نشد یا برای شما قابل فروش نیست.",
  supplier_unavailable: "این تأمین‌کننده فعلاً رزرو نمی‌پذیرد.",
  insufficient_funds: "موجودی کیف پول (با احتساب سقف اعتبار) کافی نیست.",
  already_paid: "این رزرو قبلاً پرداخت شده است.",
  nothing_to_pay: "مبلغی برای پرداخت وجود ندارد.",
  payment_not_found: "پرداخت پیدا نشد.",
  refund_not_found: "بازپرداخت پیدا نشد.",
  exceeds_balance: "مبلغ بیشتر از مانده قابل تسویه است.",
  duplicate_reference: "این شماره پیگیری بانکی قبلاً ثبت شده است.",
  plan_limit_reached: "به سقف طرح اشتراک خود رسیده‌اید؛ برای ادامه طرح بالاتری انتخاب کنید.",
  subscription_required: "برای این کار اشتراک فعال لازم است.",
  subscription_not_found: "اشتراک فعالی ندارید.",
  already_subscribed: "هم‌اکنون مشترک همین طرح هستید.",
  plan_not_found: "طرح اشتراک پیدا نشد یا فعال نیست.",
  plan_exists: "طرحی با این کد قبلاً ثبت شده است.",
  invoice_not_found: "صورت‌حساب پیدا نشد.",
  invoice_void: "این صورت‌حساب باطل شده است.",
  wallet_unavailable: "پرداخت از کیف پول برای تأمین‌کنندگان فعال نیست؛ از درگاه استفاده کنید.",
  customer_exists: "مشتری دیگری با این شماره موبایل ثبت شده است.",
  customer_not_found: "مشتری پیدا نشد.",
  invalid_assignee: "مسئول انتخاب‌شده عضو فعال آژانس نیست.",
  ticket_not_found: "تیکت پیدا نشد.",
  ticket_closed: "این تیکت بسته شده است؛ تیکت جدید ثبت کنید.",
  dispute_exists: "برای این رزرو یک اعتراض باز وجود دارد.",
  dispute_not_found: "اعتراض پیدا نشد.",
  dispute_closed: "این اعتراض بسته شده است.",
  not_disputable: "این رزرو قابل اعتراض نیست (پرداخت‌نشده یا کاملاً بازپرداخت‌شده).",
};

export function errorMessage(err: unknown): string {
  if (isApiError(err)) return MESSAGES[err.code] ?? err.message;
  return "خطای غیرمنتظره رخ داد. اتصال اینترنت را بررسی کنید.";
}
