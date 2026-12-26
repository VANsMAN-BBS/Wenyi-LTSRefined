import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { defineConfig, type Project } from "@playwright/test";

const viteBin = join(
  dirname(createRequire(import.meta.url).resolve("vite/package.json")),
  "bin/vite.js",
);

// The measurement project owns a single worker and depends on the gate project,
// so it only belongs in the nightly run: including it in a pull request would
// serialise the whole suite behind a timing benchmark. PLAYWRIGHT_PERF=1 opts in.
const perfEnabled = process.env.PLAYWRIGHT_PERF === "1";

const gateProjects: Project[] = [
  { name: "desktop", testIgnore: "**/proofreading-performance.spec.ts" },
];

const perfProjects: Project[] = [
  {
    name: "desktop-performance",
    testMatch: "**/proofreading-performance.spec.ts",
    dependencies: ["desktop"],
    fullyParallel: false,
    workers: 1,
  },
];

export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  // A four-core runner derives two workers; CI raises this to three because a
  // retried pass is already reported as flaky instead of passing silently.
  workers: Number(process.env.PLAYWRIGHT_WORKERS) || undefined,
  // Retry once in CI only: a retried pass is reported as flaky, never as green.
  retries: process.env.CI ? 1 : 0,
  projects: perfEnabled ? [...gateProjects, ...perfProjects] : gateProjects,
  use: {
    baseURL: "http://127.0.0.1:4174",
    headless: true,
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : {},
  },
  webServer: {
    command: `node ${JSON.stringify(viteBin)} --host 127.0.0.1 --port 4174`,
    url: "http://127.0.0.1:4174",
    reuseExistingServer: !process.env.CI,
  },
});
