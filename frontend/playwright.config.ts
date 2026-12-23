import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const DEVELOPMENT = "http://localhost:5199";
const BUILT = "http://localhost:5198";
const BACKEND = "http://127.0.0.1:8011";

process.env.CIRCADIA_TEST_HOME ??= mkdtempSync(join(tmpdir(), "circadia-home-"));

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
    { name: "scenarios", testIgnore: ["built-app.spec.ts", "connected.spec.ts"] },
    { name: "built-app", testMatch: "built-app.spec.ts", use: { baseURL: BUILT } },
    { name: "connected", testMatch: "connected.spec.ts" },
  ],
  webServer: [
    { command: "npx vite build && npx vite preview --port 5198 --strictPort", url: BUILT },
    {
      command: "npx vite --port 5199 --strictPort",
      url: DEVELOPMENT,
      env: { CIRCADIA_BACKEND: BACKEND },
    },
    {
      command: "uv run --locked uvicorn backend.main:app --port 8011",
      cwd: "..",
      url: `${BACKEND}/health`,
      env: { BACKEND_HOME_DIRECTORY: process.env.CIRCADIA_TEST_HOME, BACKEND_FRONTEND_BASE_URL: DEVELOPMENT },
    },
  ],
});
