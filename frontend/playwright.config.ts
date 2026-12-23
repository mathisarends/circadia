import { defineConfig } from "@playwright/test";

const DEVELOPMENT = "http://localhost:5199";
const BUILT = "http://localhost:5198";

export default defineConfig({
  testDir: "tests/browser",
  outputDir: "tests/output",
  fullyParallel: true,
  workers: 6,
  timeout: 90_000,
  expect: { timeout: 3_000 },
  reporter: "list",
  use: {
    baseURL: DEVELOPMENT,
    channel: "chrome",
    screenshot: "only-on-failure",
    launchOptions: { args: ["--use-angle=d3d11", "--ignore-gpu-blocklist"] },
  },
  projects: [
    { name: "scenarios", testIgnore: "built-app.spec.ts" },
    { name: "built-app", testMatch: "built-app.spec.ts", use: { baseURL: BUILT } },
  ],
  webServer: [
    { command: "npx vite --port 5199 --strictPort", url: DEVELOPMENT, reuseExistingServer: true },
    { command: "npx vite build && npx vite preview --port 5198 --strictPort", url: BUILT },
  ],
});
