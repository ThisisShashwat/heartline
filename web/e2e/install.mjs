// Installs the Chromium the browser tests drive, into web/node_modules (PLAYWRIGHT_BROWSERS_PATH=0)
// and not the per-user cache. Python from the Microsoft Store cannot see that cache's files, and
// pytest starts the tests from Python (tests/web/test_browser.py). A path set in the environment wins.
//   npm --prefix web run e2e:install
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

process.env.PLAYWRIGHT_BROWSERS_PATH ??= "0";
const cli = join(dirname(createRequire(import.meta.url).resolve("playwright/package.json")), "cli.js");
const { status } = spawnSync(process.execPath, [cli, "install", "chromium"], { stdio: "inherit" });
process.exit(status ?? 1);
