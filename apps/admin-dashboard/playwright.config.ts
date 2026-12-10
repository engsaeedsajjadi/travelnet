import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  use: {
    // Use a locally installed Chrome when PLAYWRIGHT_CHROME_PATH is set (offline CI images).
    launchOptions: process.env.PLAYWRIGHT_CHROME_PATH
      ? { executablePath: process.env.PLAYWRIGHT_CHROME_PATH }
      : {},
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3002",
    locale: "fa-IR",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : { command: "pnpm start", port: 3002, reuseExistingServer: true },
});
