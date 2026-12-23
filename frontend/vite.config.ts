import { defineConfig } from "vitest/config";

const BACKEND = process.env.CIRCADIA_BACKEND ?? "http://127.0.0.1:8000";

export default defineConfig({
  server: { proxy: { "/api": { target: BACKEND, ws: true } } },
  test: { include: ["tests/unit/**/*.test.ts"] },
});
