import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { defineConfig, devices } from "@playwright/test";

const PORT = 8437;

// The variable is set once and inherited by the workers, which load this file again.
process.env.UNSPENT_E2E_FOLDER ??= mkdtempSync(join(tmpdir(), "unspent-e2e-"));
const folder = process.env.UNSPENT_E2E_FOLDER;

/** Runs against the real server and its static build. Run `pnpm build` first. */
export default defineConfig({
  testDir: "e2e",
  // One machine renders at a time, across every project.
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: `http://localhost:${PORT}`,
    viewport: { width: 1280, height: 900 },
    trace: "retain-on-failure",
    permissions: ["microphone"],
    launchOptions: {
      args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
    },
  },
  webServer: {
    command: `uv run unspent ui --no-browser --port ${PORT}`,
    cwd: "../..",
    url: `http://localhost:${PORT}/api/compute`,
    env: {
      // Never a real machine: these tests must not be able to spend anything.
      UNSPENT_PROVIDER: "simulated",
      UNSPENT_HOME: join(folder, "home"),
      XDG_STATE_HOME: join(folder, "state"),
    },
    gracefulShutdown: { signal: "SIGTERM", timeout: 10_000 },
  },
});
