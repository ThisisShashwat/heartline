import { defineConfig, devices } from "@playwright/test";

// The browser tests run the real app with its packaged dashboard (src/heartline/web/static, built by
// `npm run build`) over a synthetic database that e2e/serve.py builds in a temporary directory.
// Screenshots go to e2e-output/, which is gitignored. Chromium is looked for in node_modules unless
// the environment says otherwise (`npm run e2e:install`, e2e/install.mjs says why).
process.env.PLAYWRIGHT_BROWSERS_PATH ??= "0";

const STATIC = /(demo|site|static)\.spec\.ts/;
// The ports can be moved (E2E_PAGES_PORT, E2E_PERF_PORT) so that two runs do not meet on one.
const PAGES_PORT = Number(process.env.E2E_PAGES_PORT ?? 8765);
const PERF_PORT = Number(process.env.E2E_PERF_PORT ?? 8766);

// Each project needs one server: `pages` the main one and `perf` the one with 100,000 heartbeats,
// which takes seconds to build. tests/web/test_browser.py runs one project at a time and says which
// in E2E_PROJECT, so the other server is not started for nothing. Left unset (`npm run e2e` by
// hand), both start, as they did before.
const wanted = process.env.E2E_PROJECT;

const server = (project: "pages" | "perf", kind: "main" | "perf", port: number) =>
  wanted && wanted !== project
    ? []
    : [
        {
          command: `uv run python web/e2e/serve.py ${kind} ${port}`,
          cwd: "..",
          url: `http://127.0.0.1:${port}/api/health`,
          timeout: 180_000,
        },
      ];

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
      testIgnore: [/perf\.spec\.ts/, STATIC],
      use: { baseURL: `http://127.0.0.1:${PAGES_PORT}` },
    },
    {
      name: "perf",
      testMatch: /perf\.spec\.ts/,
      use: { baseURL: `http://127.0.0.1:${PERF_PORT}` },
    },
    // The static demo (docs/demo.md), opened from `file://` with no server: no baseURL and no
    // webServer. The folder is HEARTLINE_DEMO_DIR, or `build/demo` (e2e/site.ts).
    { name: "static", testMatch: STATIC },
  ],
  webServer: [...server("pages", "main", PAGES_PORT), ...server("perf", "perf", PERF_PORT)],
});
