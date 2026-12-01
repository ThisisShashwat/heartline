import AxeBuilder from "@axe-core/playwright";
import { type Page, expect } from "@playwright/test";
import { test } from "./fixtures";

/** WCAG 2.2 at levels A and AA, which is what "no violation" means here. */
export const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** Rules left out, each with its reason. Empty is the aim, and it is empty. */
export const EXCEPTIONS: Record<string, string> = {};

const SHOTS = "e2e-output/shots";

/** One way of opening the dashboard: the real app over its synthetic database, or the built static
 * demo from `file://`. The subjects are those of that data. */
export interface Origin {
  name: string;
  /** Opens the dashboard on `subject` and waits until the timeline has been drawn. */
  open: (page: Page, subject: string) => Promise<void>;
  /** A subject with sessions, a pair of saved runs (observed, predicted). */
  busy: string;
  observed: string;
  predicted: string;
}

/** What axe finds on the page as it stands, one line a rule: how bad, what, how many places, the
 * first one. An empty list is a pass. `preload: false` is for a page whose stylesheets are files
 * (the documentation): axe reads them with a request, which `file://` refuses and Chromium logs as
 * a console error; the rules that read colours use the computed style, not those files. */
export async function axeViolations(page: Page, preload = true): Promise<string[]> {
  // `options` replaces every option set before it (the tags), so it goes first.
  const result = await new AxeBuilder({ page })
    .options({ preload })
    .withTags(WCAG)
    .disableRules(Object.keys(EXCEPTIONS))
    .analyze();
  return result.violations.map(
    (v) => `${v.id} (${v.impact}): ${v.help}; ${v.nodes.length} place(s), the first at ${v.nodes[0]?.target.join(" ")}`,
  );
}

const showView = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

/** The overview with everything open that can be: the session table and one session's detail. */
async function openEverything(page: Page) {
  await page.getByText("Table view of the sessions").click();
  await page.getByText("Table view", { exact: true }).click();
  await page.getByRole("button", { name: /^Details of session / }).first().click();
  const detail = page.locator(".session-detail");
  await expect(detail.getByRole("heading", { name: "Flags" })).toBeVisible();
  await expect(detail.getByRole("heading", { name: "Features" })).toBeVisible();
  await expect(detail.locator("table").first()).toBeVisible();
}

/** Presses Tab until the focused element satisfies `wanted`, at most `limit` times. */
async function tabTo(page: Page, wanted: (el: Element) => boolean, limit = 200) {
  for (let n = 0; n < limit; n++) {
    await page.keyboard.press("Tab");
    if (await page.evaluate(`(${wanted.toString()})(document.activeElement)`)) return;
  }
  throw new Error(`no stop of the keyboard matched within ${limit} Tab presses`);
}

/** What the focused element is: enough to tell it, and whether a ring is drawn around it. */
const stop = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement as HTMLElement;
    const style = getComputedStyle(el);
    const box = el.getBoundingClientRect();
    return {
      tag: el.tagName.toLowerCase(),
      // A control is told by its aria-label, else the text of its label (a select's), else its text.
      name:
        el.getAttribute("aria-label") ??
        (el as HTMLSelectElement).labels?.[0]?.firstChild?.textContent?.trim() ??
        el.textContent?.trim().slice(0, 40) ??
        "",
      ring: style.outlineStyle !== "none" && Number.parseFloat(style.outlineWidth) > 0,
      onScreen: box.width > 0 && box.height > 0 && box.right > 0 && box.left < window.innerWidth,
      order: [...document.querySelectorAll("*")].indexOf(el),
    };
  });

/** The tests of accessibility for one way of opening the dashboard: axe over every view in both
 * themes, and the keyboard. */
export function accessibilityTests(origin: Origin) {
  for (const theme of ["light", "dark"] as const) {
    test.describe(`${origin.name}, ${theme} theme: no axe violation of WCAG 2.2 A and AA`, () => {
      test.beforeEach(async ({ page }) => {
        await page.emulateMedia({ colorScheme: theme });
        await origin.open(page, origin.busy);
      });

      test("the overview, with the session table and a session's detail open", async ({ page }) => {
        await openEverything(page);
        expect(await axeViolations(page)).toEqual([]);
        await page.screenshot({ path: `${SHOTS}/a11y-${origin.name}-overview-${theme}.png`, fullPage: true });
      });

      test("the runs view with a pair of subjects chosen", async ({ page }) => {
        await showView(page, "Runs");
        await page.getByLabel(/^Observed subject/).selectOption(origin.observed);
        await page.getByLabel(/^Predicted subject/).selectOption(origin.predicted);
        await expect(page.locator("table", { hasText: "Precision" }).locator("tbody tr").first()).toBeVisible();
        expect(await axeViolations(page)).toEqual([]);
        await page.screenshot({ path: `${SHOTS}/a11y-${origin.name}-runs-${theme}.png`, fullPage: true });
      });

      test("the cohort view", async ({ page }) => {
        await showView(page, "Cohort");
        await expect(page.getByRole("table", { name: /^The cohort/ }).locator("tbody tr").first()).toBeVisible();
        expect(await axeViolations(page)).toEqual([]);
        await page.screenshot({ path: `${SHOTS}/a11y-${origin.name}-cohort-${theme}.png`, fullPage: true });
      });
    });
  }

  for (const width of [1280, 390]) {
    test(`${origin.name}: no view scrolls the page sideways at ${width} px, and the runs table keeps what was lost on one line`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await origin.open(page, origin.busy);
      const sideways = () => page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      await page.getByText("Table view of the sessions").click();
      expect(await sideways(), "overview").toBe(false);
      expect(await axeViolations(page), `overview at ${width} px`).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/look-${origin.name}-overview-${width}.png`, fullPage: true });

      await showView(page, "Runs");
      await page.getByLabel(/^Observed subject/).selectOption(origin.observed);
      await page.getByLabel(/^Predicted subject/).selectOption(origin.predicted);
      const table = page.locator("table", { hasText: "Precision" });
      await expect(table.locator("tbody tr").first()).toBeVisible();
      expect(await sideways(), "runs").toBe(false);
      // T049b: the text of what an engine lost ("capped 27m 00s, joined 1m 00s") is one line a cell.
      const wrapped = await table.locator("span.nowrap").evaluateAll((spans) =>
        spans.filter((span) => span.getClientRects().length > 1).map((span) => span.textContent),
      );
      expect(wrapped, "lost-credit texts that wrap").toEqual([]);
      expect(await axeViolations(page), `runs at ${width} px`).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/look-${origin.name}-runs-${width}.png`, fullPage: true });

      await showView(page, "Cohort");
      await expect(page.getByRole("table", { name: /^The cohort/ }).locator("tbody tr").first()).toBeVisible();
      expect(await sideways(), "cohort").toBe(false);
      expect(await axeViolations(page), `cohort at ${width} px`).toEqual([]);
      await page.screenshot({ path: `${SHOTS}/look-${origin.name}-cohort-${width}.png`, fullPage: true });
    });
  }

  test.describe(`${origin.name}: the keyboard and the names`, () => {
    test.beforeEach(async ({ page }) => origin.open(page, origin.busy));

    test("the first stop is a link that skips to the view and puts the keyboard in it", async ({ page }) => {
      await page.keyboard.press("Tab");
      const first = await stop(page);
      expect(first).toMatchObject({ tag: "a", name: "Skip to the view", onScreen: true, ring: true });
      await page.keyboard.press("Enter");
      expect(await page.evaluate(() => document.activeElement?.id)).toBe("content");
      await page.keyboard.press("Tab");
      const next = await stop(page);
      expect(next.name).toMatch(/^Subject/);
      expect(await page.evaluate(() => document.getElementById("content")?.contains(document.activeElement))).toBe(
        true,
      );
    });

    test("the tab order follows the page and every stop shows where it is", async ({ page }) => {
      let previous = -1;
      let stops = 0;
      const bare: string[] = [];
      for (let n = 0; n < 40; n++) {
        await page.keyboard.press("Tab");
        const here = await stop(page);
        if (here.tag === "body") break; // the last stop was passed: a short page ends before 40
        stops++;
        expect(here.order, `stop ${n} (${here.name}) comes after the one before it`).toBeGreaterThan(previous);
        expect(here.onScreen, `stop ${n} (${here.name}) is on the page`).toBe(true);
        if (!here.ring) bare.push(`${here.tag} ${here.name}`);
        previous = here.order;
      }
      expect(stops, "the walk saw the page's controls").toBeGreaterThan(10);
      expect(bare, "stops with no ring").toEqual([]);
    });

    test("the view that is chosen shows a ring of its own when the keyboard is on it", async ({ page }) => {
      // The chosen view has a blue outline all the time. If focus left it unchanged, the keyboard
      // would be invisible exactly there.
      const outline = (el: Element) => {
        const style = getComputedStyle(el);
        return `${style.outlineWidth} ${style.outlineStyle} ${style.outlineColor}`;
      };
      const chosen = page.getByRole("button", { name: "Overview", exact: true });
      const resting = await chosen.evaluate(outline);
      await tabTo(page, (el) => el.tagName === "BUTTON" && el.textContent === "Overview");
      const focused = await chosen.evaluate(outline);
      expect(focused).not.toEqual(resting);
      expect(focused).toMatch(/^3px solid /);
    });

    test("the keyboard alone opens a session's detail and lands on it", async ({ page }) => {
      await tabTo(page, (el) => el.tagName === "SUMMARY" && (el.textContent ?? "").startsWith("Table view of the sessions"));
      await page.keyboard.press("Enter");
      await tabTo(page, (el) => (el.getAttribute("aria-label") ?? "").startsWith("Details of session "));
      await page.keyboard.press("Enter");
      await expect(page.locator(".session-detail").getByRole("heading", { name: "Flags" })).toBeVisible();
      const here = await stop(page);
      expect(here).toMatchObject({ tag: "h3", ring: true });
      expect(here.name).toMatch(/^Session \d+$/);
    });

    test("the daily bars are one stop, and the arrows move the tooltip from day to day", async ({ page }) => {
      const inBars = (el: Element) => el.parentElement?.getAttribute("aria-label") === "Credited time per day";
      const days = await page.locator("ol.bars > li").count();
      expect(days, "an arrow needs a day to go to").toBeGreaterThan(2);
      await tabTo(page, inBars);
      const first = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
      await page.keyboard.press("ArrowRight");
      const second = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
      expect(second).not.toBe(first);
      // the focused day shows its tooltip, and the one before does not
      const shown = (index: number) =>
        page.locator("ol.bars > li").nth(index).locator(".tip").evaluate((tip) => getComputedStyle(tip).display);
      expect(await shown(1)).toBe("block");
      expect(await shown(0)).toBe("none");
      // one Tab leaves the chart, and Shift+Tab comes back to the day the arrows left it on
      await page.keyboard.press("Tab");
      expect(await page.evaluate(`(${inBars.toString()})(document.activeElement)`)).toBe(false);
      await page.keyboard.press("Shift+Tab");
      expect(await page.evaluate(() => document.activeElement?.getAttribute("aria-label"))).toBe(second);
    });

    test("the views are reached by the keyboard too, and the current one is said", async ({ page }) => {
      await tabTo(page, (el) => el.tagName === "BUTTON" && el.textContent === "Runs");
      await page.keyboard.press("Enter");
      await expect(page.getByRole("button", { name: "Runs", exact: true })).toHaveAttribute("aria-current", "page");
      await expect(page.getByRole("heading", { name: /^Runs/ }).first()).toBeVisible();
    });

    test("the chart is named, and each table is named like the chart it is the twin of", async ({ page }) => {
      await page.getByText("Table view of the sessions").click();
      await page.getByText("Table view", { exact: true }).click();
      const chart = await page.locator(".chart[role=img]").getAttribute("aria-label");
      expect(chart).toMatch(/^Timeline of sessions and heartbeats\. /);
      const names = await page.evaluate(() =>
        [...document.querySelectorAll("table")].map((t) => {
          const by = t.getAttribute("aria-labelledby");
          return (
            t.getAttribute("aria-label") ??
            (by ? document.getElementById(by)?.textContent : t.querySelector("caption")?.textContent) ??
            ""
          ).trim();
        }),
      );
      expect(names.length).toBeGreaterThanOrEqual(3);
      expect(names.filter((name) => name === ""), "tables with no name").toEqual([]);
      expect(names).toContain("Timeline of sessions and heartbeats, as a table");
      expect(names).toContain("Credited time per day, as a table");
      expect(await page.getByRole("list", { name: "Credited time per day" }).count()).toBe(1);
    });
  });
}
