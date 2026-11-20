import { defineConfig, devices } from "@playwright/test";

// The browser tests run the real app with its packaged dashboard (src/heartline/web/static, built by
// `npm run build`) over a synthetic database that e2e/serve.py builds in a temporary directory.
// Screenshots go to e2e-output/, which is gitignored. Chromium is looked for in node_modules unless
// the environment says otherwise (`npm run e2e:install`, e2e/install.mjs says why).
process.env.PLAYWRIGHT_BROWSERS_PATH ??= "0";

const PAGES_PORT = 8765;
const PERF_PORT = 8766;

const server = (kind: "main" | "perf", port: number) => ({
  command: `uv run python web/e2e/serve.py ${kind} ${port}`,
  cwd: "..",
  url: `http://127.0.0.1:${port}/api/health`,
  timeout: 180_000,
});

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e-output/results",
  workers: 1,
  // A wait ends the moment its condition holds, so a long limit costs nothing when the page is
  // quick. The default 5 s failed two pages (the chart's canvas, a session's flag) in a full suite
  // on a machine that was twice as slow as when the same tests took 57 s (run 027).
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  use: { ...devices["Desktop Chrome"] },
  projects: [
    {
      name: "pages",
      testIgnore: /perf\.spec\.ts/,
      use: { baseURL: `http://127.0.0.1:${PAGES_PORT}` },
    },
    {
      name: "perf",
      testMatch: /perf\.spec\.ts/,
      use: { baseURL: `http://127.0.0.1:${PERF_PORT}` },
    },
  ],
  webServer: [server("main", PAGES_PORT), server("perf", PERF_PORT)],
});
