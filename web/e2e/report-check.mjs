// Opens one report.html in Chromium, from file://, and prints what the browser did with it as JSON:
// tests/report/test_browser.py runs it and holds the answers to what the report promises.
//   node web/e2e/report-check.mjs REPORT.html SHOTS_DIR
// It looks at both colour schemes at 1,280 and 390 px (the page, the drawings, the policy), then at
// the keyboard, a details element, the Content-Security-Policy itself and the print style.
import { mkdirSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

process.env.PLAYWRIGHT_BROWSERS_PATH ??= "0"; // Chromium lives in web/node_modules
const { chromium } = await import("@playwright/test");
const { default: AxeBuilder } = await import("@axe-core/playwright");
// WCAG 2.2 levels A and AA, as in e2e/a11y.ts.
const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

const [file, shots] = process.argv.slice(2);
if (!file || !shots) throw new Error("usage: report-check.mjs REPORT.html SHOTS_DIR");
mkdirSync(shots, { recursive: true });
const url = pathToFileURL(path.resolve(file)).href;
const stem = path.basename(file, ".html");

/** What a page records about itself: policy violations, in `window.__csp`. The effective directive
 * is the kind of request that was refused (`connect-src`), where `violatedDirective` is the text of
 * the directive the policy matched, which is `default-src 'none'` for a request that falls back. */
const record = () => {
  window.__csp = [];
  document.addEventListener("securitypolicyviolation", (e) =>
    window.__csp.push(`${e.effectiveDirective} ${e.blockedURI}`),
  );
};

/** Every drawing: its size, the text that leaves its box, and the pairs of texts that overlap. */
const drawings = () =>
  [...document.querySelectorAll("svg")].map((svg) => {
    const box = svg.getBoundingClientRect();
    const view = svg.viewBox.baseVal;
    const texts = [...svg.querySelectorAll("text")].map((t) => ({ t: t.textContent, b: t.getBBox() }));
    // How far each text leaves the box, in units, so a failure says by how much a font overshot.
    const reach = ({ b }) =>
      Math.max(-b.x, -b.y, b.x + b.width - view.width, b.y + b.height - view.height);
    const outside = texts
      .filter((text) => reach(text) > 0.5)
      .map((text) => `${text.t} (${reach(text).toFixed(2)} units out)`);
    const overlapping = [];
    texts.forEach((a, i) =>
      texts.slice(i + 1).forEach((c) => {
        const apart =
          a.b.x + a.b.width <= c.b.x + 0.5 ||
          c.b.x + c.b.width <= a.b.x + 0.5 ||
          a.b.y + a.b.height <= c.b.y + 0.5 ||
          c.b.y + c.b.height <= a.b.y + 0.5;
        if (!apart) overlapping.push([a.t, c.t]);
      }),
    );
    return { id: svg.querySelector("title")?.id, width: box.width, height: box.height, outside, overlapping };
  });

const browser = await chromium.launch();
const runs = [];
for (const scheme of ["light", "dark"]) {
  for (const width of [1280, 390]) {
    const context = await browser.newContext({ colorScheme: scheme, viewport: { width, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on("console", (m) => errors.push(`${m.type()}: ${m.text()}`));
    page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
    await page.addInitScript(record);
    await page.goto(url);
    const seen = await page.evaluate(() => ({
      background: getComputedStyle(document.body).backgroundColor,
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      csp: window.__csp,
      pwned: window.__pwned ?? null,
      drawings: [],
    }));
    seen.drawings = await page.evaluate(drawings);
    await page.screenshot({ path: path.join(shots, `${stem}-${scheme}-${width}.png`), fullPage: true });
    runs.push({ scheme, width, errors, ...seen });
    await context.close();
  }
}

// Axe over the page with every figure's data open, in both colour schemes. Axe injects its script,
// which the page's policy forbids, so this is a context of its own with the policy bypassed: the
// policy itself is what the runs above and the checks below look at.
const axe = [];
for (const scheme of ["light", "dark"]) {
  const context = await browser.newContext({
    colorScheme: scheme,
    viewport: { width: 1280, height: 900 },
    bypassCSP: true,
  });
  const page = await context.newPage();
  await page.goto(url);
  await page.evaluate(() => document.querySelectorAll("details").forEach((d) => (d.open = true)));
  const found = await new AxeBuilder({ page }).withTags(WCAG).analyze();
  const violations = found.violations.map(
    (v) => `${v.id} (${v.impact}): ${v.help}; ${v.nodes.length} place(s), the first at ${v.nodes[0]?.target.join(" ")}`,
  );
  axe.push({ scheme, violations });
  await context.close();
}

const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
const page = await context.newPage();
await page.addInitScript(record);
await page.goto(url);
await page.keyboard.press("Tab");
const skip = await page.evaluate(() => {
  const a = document.activeElement;
  const box = a.getBoundingClientRect();
  return { cls: a.className, href: a.getAttribute("href"), visible: box.left >= 0 && box.width > 0 };
});
await page.keyboard.press("Enter");
const landed = await page.evaluate(() => location.hash);
const figure = page.locator("figure").first();
const twinHidden = figure.locator("details table").first();
const hiddenBefore = (await figure.count()) ? !(await twinHidden.isVisible()) : null;
if (await figure.count()) await figure.locator("summary").click();
const shownAfter = (await figure.count()) ? await twinHidden.isVisible() : null;
const violationsAtLoad = await page.evaluate(() => window.__csp.length);
const blocked = await page.evaluate(() =>
  fetch("http://127.0.0.1:9/").then(
    () => "loaded",
    () => "blocked",
  ),
);
// The browser fires the violation event after the refused request has failed (about 270 ms later on
// a desktop, measured), so asking for the list at once reads it empty on a fast machine.
await page.waitForFunction(() => window.__csp.length > 0, null, { timeout: 10_000 }).catch(() => {});
const violations = await page.evaluate(() => window.__csp);
await page.emulateMedia({ media: "print" });
const print = await page.evaluate(() => ({
  background: getComputedStyle(document.body).backgroundColor,
  skip: getComputedStyle(document.querySelector(".skip")).display,
  nav: getComputedStyle(document.querySelector("nav")).display,
}));

/** How the engine figure paints its two series, and a picture of it (T071a). */
const engineFigure = page.locator("figure:has(svg title#hours-title)");
const paints = () =>
  page.evaluate(() => {
    const read = (selector) => {
      const element = document.querySelector(selector); // a report may have no lost time at all
      if (!element) return null;
      const style = getComputedStyle(element);
      return { fill: style.fill, stroke: style.stroke, strokeWidth: style.strokeWidth };
    };
    return { credited: read("svg path.s1"), lost: read("svg path.s2"), key: read("svg rect.s2") };
  });
const bars = {};
if (await engineFigure.count()) {
  bars.print = await paints(); // the media is still print
  await engineFigure.screenshot({ path: path.join(shots, `${stem}-engines-print.png`) });
  await page.emulateMedia({ media: null, forcedColors: "active" });
  bars.forced = await paints();
  await engineFigure.screenshot({ path: path.join(shots, `${stem}-engines-forced-colors.png`) });
  await page.emulateMedia({ media: null, forcedColors: null });
  bars.screen = await paints();
}
await browser.close();

console.log(
  JSON.stringify({
    runs, axe, skip, landed, hiddenBefore, shownAfter, violationsAtLoad, blocked, violations, print, bars,
  }),
);
