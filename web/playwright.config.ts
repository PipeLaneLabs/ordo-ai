import { defineConfig, devices } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const PORT = 8123;
// The config is read once per worker; only the first reading starts the server.
const folder = (process.env.E2E_FOLDER ??= mkdtempSync(join(tmpdir(), "ordo-e2e-")));

// The real server with the built web app. The runs are the free demo, so no key is used.
export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 60_000 },
  forbidOnly: Boolean(process.env.CI),
  workers: 2,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, screenshot: "only-on-failure" },
  projects: [
    { name: "computer", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `poetry run uvicorn src.main:app --port ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/health`,
    env: {
      APP_PASSWORD: "only-for-the-browser-tests",
      GOOGLE_API_KEY: "unused-by-the-demo-run",
      JWT_SECRET_KEY: "only-for-the-browser-tests-on-this-machine",
      WORKSPACE_DIR: join(folder, "workflows"),
      RUNS_DATABASE: join(folder, "runs.db"),
    },
  },
});
