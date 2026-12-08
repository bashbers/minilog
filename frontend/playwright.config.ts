import { defineConfig, devices } from "@playwright/test";
import { getE2EPort } from "./scripts/e2e-port.mjs";

const port = getE2EPort();
const baseURL = `http://127.0.0.1:${port}`;
const runnerChrome =
  (globalThis as typeof globalThis & { process?: { env?: Record<string, string | undefined> } })
    .process?.env?.MINILOG_USE_RUNNER_CHROME === "1";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,
  reporter: "list",
  expect: { timeout: 10_000 },
  use: {
    baseURL,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "mobile-chromium",
      use: {
        ...devices["Pixel 7"],
        ...(runnerChrome ? { channel: "chrome" as const } : {}),
      },
    },
    { name: "mobile-webkit", use: { ...devices["iPhone 15"] } },
    {
      name: "desktop-chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...(runnerChrome ? { channel: "chrome" as const } : {}),
      },
    },
    { name: "desktop-firefox", use: { ...devices["Desktop Firefox"] } },
  ],
  webServer: {
    command: "node scripts/e2e-server.mjs",
    url: baseURL,
    reuseExistingServer: false,
  },
});
