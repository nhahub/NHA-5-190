import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "@playwright/test";

function resolveBrowserChannel(): "msedge" | "chrome" | undefined {
  const explicit = process.env.PLAYWRIGHT_CHANNEL?.trim();
  if (explicit === "msedge" || explicit === "chrome") return explicit;
  if (explicit === "chromium") return undefined;

  // On Windows hosts without a pre-downloaded Playwright Chromium binary, fall back to installed Edge/Chrome.
  if (process.platform === "win32") {
    const localAppData = process.env.LOCALAPPDATA || "";
    const pwCache = path.join(localAppData, "ms-playwright");
    const hasBundled =
      fs.existsSync(pwCache) &&
      fs.readdirSync(pwCache).some((entry) => entry.startsWith("chromium"));
    if (!hasBundled) {
      if (fs.existsSync("C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe")) {
        return "msedge";
      }
      if (fs.existsSync("C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe")) {
        return "chrome";
      }
    }
  }
  return undefined;
}

const channel = resolveBrowserChannel();

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: {
    timeout: 15_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    browserName: "chromium",
    ...(channel ? { channel } : {}),
    headless: true,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "ui-mocked",
      testMatch: /ui-mocked\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:4175",
        viewport: { width: 1280, height: 800 },
      },
    },
    {
      name: "real-ml-integration",
      testMatch: /full-stack\.spec\.ts/,
      timeout: 180_000,
      use: {
        viewport: { width: 1280, height: 800 },
      },
    },
  ],
  webServer: {
    command: "npm run preview -- --host 127.0.0.1 --port 4175 --strictPort",
    url: "http://127.0.0.1:4175",
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
});
