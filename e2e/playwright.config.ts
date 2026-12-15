import { defineConfig, devices } from "@playwright/test";

// Runs against a running stack (docker compose). BASE_URL defaults to the local compose port.
export default defineConfig({
  testDir: "tests",
  timeout: 30_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:8080",
    trace: "off",
    screenshot: "only-on-failure",
    launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {},
  },
  projects: [
    { name: "android-pixel", use: { ...devices["Pixel 7"] } },
    // iPhone viewport/user agent emulated on Chromium (WebKit engine is tested on real devices in Phase 6)
    { name: "iphone", use: { ...devices["iPhone 14"], browserName: "chromium", defaultBrowserType: "chromium" } },
  ],
});
