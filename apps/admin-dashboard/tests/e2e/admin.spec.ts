import { expect, test } from "@playwright/test";

test("admin console requires login", async ({ page }) => {
  await page.goto("/agencies");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "ورود مدیران سامانه" })).toBeVisible();
});
