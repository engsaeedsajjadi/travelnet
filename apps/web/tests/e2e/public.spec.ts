import { expect, test } from "@playwright/test";

test("home renders RTL Persian with search panel", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.locator("html")).toHaveAttribute("lang", "fa");
  await expect(page.getByRole("tab", { name: "پرواز" })).toHaveAttribute("aria-selected", "true");
});

test("search validation and honest empty results", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "جستجو" }).click();
  await expect(page.getByText("مقصد را وارد کنید")).toBeVisible();
  await page.goto(
    "/search?service=train&origin=تهران&destination=مشهد&date=2026-12-20&passengers=2",
  );
  await expect(page.getByText("نتیجه‌ای پیدا نشد")).toBeVisible();
});

test("login page validates mobile number", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("شماره موبایل").fill("021");
  await page.getByRole("button", { name: "دریافت کد تایید" }).click();
  await expect(page.locator("form")).toBeVisible();
  await expect(page.getByText("شماره موبایل معتبر نیست")).toBeVisible();
});

test("no horizontal overflow on mobile", async ({ page }) => {
  await page.goto("/");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});

test("unknown catalogue product returns not found", async ({ page }) => {
  const res = await page.goto("/products/00000000-0000-4000-8000-000000000000");
  expect(res?.status()).toBe(404);
});
