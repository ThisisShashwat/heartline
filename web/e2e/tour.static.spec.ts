/* The pages around the dashboard in the built static demo, opened from `file://` with no server: the
   home page, the sample report and the documentation, in both colour schemes at 1,280 and 390 px.
   Each is held to what the dashboard is held to (a11y.ts): no axe violation of WCAG 2.2 A and AA and
   no page that scrolls sideways. The folder is e2e/site.ts's. */
import { expect } from "@playwright/test";
import { axeViolations } from "./a11y";
import { test } from "./fixtures";
import { at } from "./site";

const SHOTS = "e2e-output/shots";

const PAGES = [
  ["home", "index.html"],
  ["report", "report.html"],
  ["docs-home", "docs/index.html"],
  ["guide", "docs/guide/index.html"],
  ["install", "docs/guide/install.html"],
  ["flags", "docs/guide/flags.html"],
  ["cli", "docs/cli.html"],
] as const;

// The report's own policy forbids the script axe injects. Its policy has its own test
// (tests/report/test_browser.py); here the page is looked at.
test.use({ bypassCSP: true });

for (const theme of ["light", "dark"] as const) {
  for (const width of [1280, 390]) {
    test.describe(`${theme} theme at ${width} px`, () => {
      test.use({ colorScheme: theme, viewport: { width, height: 900 } });

      for (const [name, file] of PAGES) {
        test(`${name}: no axe violation and no sideways scroll`, async ({ page }) => {
          await page.goto(at(file));
          await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
          await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
          const sideways = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
          expect(sideways, "the page scrolls sideways").toBe(false);
          expect(await axeViolations(page, false)).toEqual([]);
          await page.screenshot({ path: `${SHOTS}/tour-${name}-${theme}-${width}.png`, fullPage: true });
        });
      }
    });
  }
}
