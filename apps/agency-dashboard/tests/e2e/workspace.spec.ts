import { expect, test } from "@playwright/test";
import { hasApiLog, randomMobile, signIn } from "./otp";

test("agency staff use CRM, support and see live KPIs", async ({ page }) => {
  test.skip(!hasApiLog(), "needs the API log for the sandbox OTP");
  await page.goto("/login");
  await signIn(page, randomMobile());
  await page.waitForURL(/\/(onboarding)?$/);
  const agencyId = await page.evaluate(async () => {
    const r = await fetch("/bff/api/v1/agencies", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        name_fa: "آژانس آزمون سرتاسری",
        slug: `e2e-${crypto.randomUUID().slice(0, 8)}`,
        legal_name: "شرکت آزمون",
        province_code: "THR",
        city: "تهران",
      }),
    });
    return ((await r.json()) as { id: string }).id;
  });
  await page.evaluate((id) => localStorage.setItem("tn-agency", id), agencyId);

  await page.goto("/crm");
  await page.getByLabel("نام", { exact: true }).fill("مسافر آزمون");
  await page.getByLabel("موبایل", { exact: true }).fill("09351112233");
  await page.getByRole("button", { name: "ثبت مشتری" }).click();
  await expect(page.getByRole("heading", { name: "مسافر آزمون" })).toBeVisible();
  await page.getByLabel("نوع", { exact: true }).first().selectOption("task");
  await page.getByLabel("شرح").fill("تماس برای تمدید ویزا");
  await page.getByRole("button", { name: "ثبت", exact: true }).click();
  await expect(page.getByText("تماس برای تمدید ویزا")).toBeVisible();

  await page.goto("/support");
  await page.getByLabel("موضوع").fill("درخواست راهنمایی");
  await page.getByLabel("شرح درخواست").fill("نحوه اتصال وب‌سرویس چیست؟");
  await page.getByRole("button", { name: "ثبت تیکت" }).click();
  await expect(page.getByRole("heading", { name: "درخواست راهنمایی" })).toBeVisible();

  await page.goto("/");
  const kpis = page.getByRole("region", { name: "آمار آژانس" });
  await expect(kpis.getByText("کارهای پیگیری من")).toBeVisible();
  await expect(kpis.getByRole("link", { name: /تیکت‌های باز\s*۱/ })).toBeVisible();

  await page.goto("/subscription");
  await expect(page.getByText("هنوز طرحی انتخاب نکرده‌اید")).toBeVisible();
});
