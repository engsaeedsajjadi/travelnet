import { expect, test } from "@playwright/test";

test("unauthenticated visitor is sent to login", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "ورود به پنل آژانس" })).toBeVisible();
});

test("supplier portal requires login and registration page is public-form", async ({ page }) => {
  await page.goto("/supplier");
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/supplier/register");
  await expect(page.getByRole("heading", { name: "ثبت‌نام تأمین‌کننده" })).toBeVisible();
  await expect(page.getByLabel("نحوه رزرو هتل")).toBeVisible();
});

test("marketplace and supplier RFQ pages require login", async ({ page }) => {
  for (const path of ["/marketplace", "/marketplace/rfqs", "/supplier/rfqs", "/notifications"]) {
    await page.goto(path);
    await expect(page).toHaveURL(/\/login$/);
  }
});
