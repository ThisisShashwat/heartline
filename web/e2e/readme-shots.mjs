// Writes the README's screenshots from a built demo folder, as small PNGs (the viewport, not the page):
//   node web/e2e/readme-shots.mjs DEMO_DIR OUT_DIR
// They show the synthetic demo (`uv run heartline demo build --public --out DEMO_DIR`), light theme.
import { mkdirSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

process.env.PLAYWRIGHT_BROWSERS_PATH ??= "0"; // Chromium lives in web/node_modules
const { chromium } = await import("@playwright/test");

const [demo, out] = process.argv.slice(2);
if (!demo || !out) throw new Error("usage: readme-shots.mjs DEMO_DIR OUT_DIR");
mkdirSync(out, { recursive: true });
const at = (file) => pathToFileURL(path.resolve(demo, file)).href;

const browser = await chromium.launch();
const context = await browser.newContext({ colorScheme: "light", viewport: { width: 1000, height: 560 } });
const page = await context.newPage();
const shot = (name) => page.screenshot({ path: path.join(out, `${name}.png`) });
const settle = () => page.waitForTimeout(800); // the chart animates in

await page.goto(at("dashboard/index.html"));
await page.getByLabel(/^Subject/).selectOption("prompted-1");
await page.locator(".chart canvas").waitFor();
await settle();
await page.getByRole("heading", { name: "Timeline" }).evaluate((el) => el.scrollIntoView({ block: "start" }));
await settle();
await shot("dashboard-timeline");

await page.getByRole("button", { name: "Cohort", exact: true }).click();
await page.getByRole("table", { name: /^The cohort/ }).locator("tbody tr").first().waitFor();
await page.evaluate(() => window.scrollTo(0, 0));
await shot("dashboard-cohort");

await page.goto(at("report.html"));
await shot("sample-report");

await browser.close();
