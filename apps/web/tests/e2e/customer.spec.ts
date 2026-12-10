import { expect, test } from "@playwright/test";
import { hasApiLog, randomMobile, signIn } from "./otp";

test("account pages send anonymous visitors to login and back", async ({ page }) => {
  await page.goto("/account/bookings");
  await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Fbookings$/);
});

test("customer signs in, sees empty bookings and opens a support ticket", async ({ page }) => {
  test.skip(!hasApiLog(), "needs the API log for the sandbox OTP");
  await page.goto("/login?next=/account/bookings");
  await signIn(page, randomMobile());
  await expect(page).toHaveURL(/\/account\/bookings$/);
  await expect(page.getByText("هنوز رزروی ثبت نکرده‌اید")).toBeVisible();

  await page.getByRole("link", { name: "پشتیبانی" }).first().click();
  await page.getByLabel("موضوع").fill("سوال درباره استرداد");
  await page.getByLabel("شرح درخواست").fill("بازپرداخت چند روز طول می‌کشد؟");
  await page.getByRole("button", { name: "ثبت تیکت" }).click();
  await expect(page.getByRole("heading", { name: "سوال درباره استرداد" })).toBeVisible();
  await page.getByRole("button", { name: "بازگشت به فهرست" }).click();
  await expect(page.getByText("سوال درباره استرداد")).toBeVisible();

  await page.getByRole("link", { name: "اعتراض‌ها" }).click();
  await expect(page.getByText("اعتراضی ثبت نشده است")).toBeVisible();
});

test("login refuses an external next address", async ({ page }) => {
  test.skip(!hasApiLog(), "needs the API log for the sandbox OTP");
  await page.goto("/login?next=https://evil.example/");
  await signIn(page, randomMobile());
  await expect(page).toHaveURL(/\/account$/);
});
