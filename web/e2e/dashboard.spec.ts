import { type Page, expect } from "@playwright/test";
import { clickRun, hex, paintedRuns } from "./canvas";
import { test } from "./fixtures";

const SHOTS = "e2e-output/shots";

/** What the page paints in each theme: its background and the chart's three colours (styles.css). */
const THEMES = {
  light: { page: "rgb(249, 249, 247)", beat: "#2a78d6", gap: "#eb6834", track: "#cde2fb" },
  dark: { page: "rgb(13, 13, 13)", beat: "#3987e5", gap: "#d95926", track: "#0d366b" },
} as const;

/** The band of the canvas the session lane is drawn in, as a fraction of its height. */
const SESSION_LANE: [number, number] = [0, 0.45];

const chartOf = (page: Page) => page.locator(".chart");

/** Open the page and wait until the timeline has been painted: the chart's blue ticks are on the
 * canvas, which is the first frame of the drawing. */
async function open(page: Page, subject?: string) {
  await page.goto("/");
  if (subject !== undefined) await page.getByLabel(/^Subject/).selectOption(subject);
  await expect(chartOf(page).locator("canvas")).toBeVisible();
  const theme = (await page.evaluate(() => matchMedia("(prefers-color-scheme: dark)").matches))
    ? THEMES.dark
    : THEMES.light;
  await expect
    .poll(async () => (await paintedRuns(chartOf(page), hex(theme.beat), [0, 1], 1)).runs.length)
    .toBeGreaterThan(0);
}

const scrollsSideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);

for (const [name, theme] of Object.entries(THEMES)) {
  test(`the page and the timeline are painted in the ${name} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: name as "light" | "dark" });
    await open(page);
    await expect(page.locator("body")).toHaveCSS("background-color", theme.page);
    const chart = chartOf(page);
    const box = await chart.boundingBox();
    expect(box?.height).toBeGreaterThanOrEqual(240);
    for (const [what, color] of [
      ["heartbeats", theme.beat],
      ["gaps", theme.gap],
    ] as const) {
      const { runs } = await paintedRuns(chart, hex(color), [0, 1], 1);
      expect(runs.length, `${what} are painted`).toBeGreaterThan(0);
    }
    const { runs: bands } = await paintedRuns(chart, hex(theme.track), SESSION_LANE, 3);
    expect(bands.length, "sessions are painted").toBeGreaterThan(0);
    await page.screenshot({ path: `${SHOTS}/overview-${name}.png`, fullPage: true });
  });
}

test("a month of sessions is not one block of gaps: the nights between sessions are not drawn", async ({ page }) => {
  // `busy` has 30 days with two or three sessions a day. Every night is a gap longer than the
  // engine's timeout, and drawn they filled the lane from the first session to the last (T050c).
  await page.emulateMedia({ colorScheme: "light" });
  await open(page, "busy");
  const { runs, width } = await paintedRuns(chartOf(page), hex(THEMES.light.gap), [0, 1], 1);
  const covered = runs.reduce((sum, run) => sum + (run.to - run.from + 1), 0);
  // Drawn across the nights: 5 blocks covering 96 percent of the width. As it is: 54 covering 13.
  expect(runs.length, "the gaps inside the sessions are drawn").toBeGreaterThan(5);
  expect(covered / width, "the share of the width that is orange").toBeLessThan(0.3);
});

test("the overview shows what the API says of the subject", async ({ page }) => {
  const summary = await (await page.request.get("/api/summary?subject=busy")).json();
  await open(page);
  await expect(page.getByLabel(/^Subject/)).toHaveValue("busy");
  const heartbeats = page.locator(".facts div", { hasText: "Heartbeats" }).locator("dd");
  await expect(heartbeats).toHaveText(summary.heartbeats.toLocaleString("en-US"));
  await expect(page.getByRole("heading", { name: "Credited time by engine" })).toBeVisible();
  await expect(page.locator(".bars .day").first()).toBeVisible();
});

test("the first and last day's labels sit under the first and last column", async ({ page }) => {
  await open(page);
  const days = page.locator(".bars .day");
  const labels = page.locator(".bar-chart .axis span");
  const lastColumn = await days.last().boundingBox();
  const lastLabel = await labels.last().boundingBox();
  const bars = await page.locator(".bars").boundingBox();
  if (!lastColumn || !lastLabel || !bars) throw new Error("the bars have no box");
  // The label ends where the last column ends, give or take its own width: it is not at the far
  // edge of the page, which is where `space-between` put it when the columns were capped at 24 px.
  expect(lastLabel.x + lastLabel.width).toBeLessThanOrEqual(bars.x + bars.width + 1);
  expect(bars.x + bars.width).toBeLessThanOrEqual(lastColumn.x + lastColumn.width + 1);
});

test("a click on each session band chooses it, even one two pixels wide", async ({ page }) => {
  await open(page, "demo");
  const chart = chartOf(page);
  const { runs } = await paintedRuns(chart, hex(THEMES.light.track), SESSION_LANE, 3);
  expect(runs).toHaveLength(3);
  expect(Math.min(...runs.map((run) => run.to - run.from + 1))).toBeLessThanOrEqual(3);
  for (const [number, run] of runs.entries()) {
    await clickRun(page, chart, run);
    await expect(page.locator("#session-title")).toHaveText(`Session ${number}`);
  }
  await page.getByRole("button", { name: /^Close session/ }).click();
  await expect(page.locator("#session-title")).toHaveCount(0);
});

test("a chosen session shows its flags with the explanation beside the evidence", async ({
  page,
}) => {
  const sessions = await (await page.request.get("/api/sessions?subject=busy")).json();
  const steady = sessions.sessions.find((s: { heartbeats: number }) => s.heartbeats === 240);
  expect(steady, "the synthetic subject has one session on a 30 s cadence").toBeDefined();
  await open(page, "busy");
  await page.getByText("Table view of the sessions").click();
  await page.getByRole("button", { name: `Details of session ${steady.session}` }).click();
  const detail = page.locator(".session-detail");
  await expect(detail.locator("h3")).toHaveText(`Session ${steady.session}`);
  const flag = detail.locator("article", { hasText: "metronomic_cadence" });
  await expect(flag.locator("h6")).not.toContainText("No evidence");
  await expect(flag.getByText(/Could also be:/)).toBeVisible();
  await expect(flag.getByText(/^Counted in sessions\./)).toBeVisible();
  // the flags come in two groups, and this one is a sign that nobody was attending
  const groups = detail.getByRole("region", { name: "Signs that nobody was attending" });
  await expect(groups.locator("article", { hasText: "metronomic_cadence" })).toBeVisible();
  await expect(detail.getByRole("heading", { name: "What produced these heartbeats" })).toBeVisible();
  await expect(flag.locator("tbody tr").first()).toBeVisible();
  await expect(detail.getByRole("heading", { name: "Features" })).toBeVisible();
  await expect(detail.locator("code", { hasText: /^credit_ratio_hackatime$/ })).toBeVisible();
  await detail.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${SHOTS}/session-detail.png` });
});

test("zooming asks the API for the window in view", async ({ page }) => {
  await open(page, "busy");
  const windowed = page.waitForResponse((r) => /\/api\/heartbeats\?.*since=/.test(r.url()));
  await page.getByRole("button", { name: "Zoom in" }).click();
  await page.getByRole("button", { name: "Zoom in" }).click();
  const url = new URL((await windowed).url());
  expect(Number(url.searchParams.get("until"))).toBeGreaterThan(
    Number(url.searchParams.get("since")),
  );
  await expect(page.getByText(/heartbeats in view/)).toBeVisible();
  await chartOf(page).scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${SHOTS}/timeline-zoomed.png` });
});

test("the runs view reads the saved runs, and the overview keeps its place meanwhile", async ({
  page,
}) => {
  const subjects: string[] = [];
  page.on("request", (r) => {
    if (r.url().endsWith("/api/subjects")) subjects.push(r.url());
  });
  await open(page, "demo");
  const loaded = subjects.length;
  await page.getByRole("button", { name: "Runs" }).click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeHidden();
  await expect(page.getByRole("heading", { name: "Runs", level: 2 })).toBeVisible();
  await page.getByLabel(/^Observed subject/).selectOption("obs");
  await page.getByLabel(/^Predicted subject/).selectOption("pred");
  await expect(page.getByRole("heading", { name: "By label" })).toBeVisible();
  const perRun = page.locator("table", { hasText: "Precision" });
  await expect(perRun.locator("tbody tr")).toHaveCount(4);
  await page.screenshot({ path: `${SHOTS}/runs.png`, fullPage: true });
  await page.getByRole("button", { name: "Overview" }).click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await expect(page.getByLabel(/^Subject/)).toHaveValue("demo");
  expect(subjects).toHaveLength(loaded);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the overview does not scroll sideways, and its tables scroll inside themselves", async ({
    page,
  }) => {
    await open(page);
    expect(await scrollsSideways(page)).toBe(false);
    await page.screenshot({ path: `${SHOTS}/overview-phone.png`, fullPage: true });
  });

  test("neither do the runs", async ({ page }) => {
    await open(page);
    await page.getByRole("button", { name: "Runs" }).click();
    await page.getByLabel(/^Observed subject/).selectOption("obs");
    await page.getByLabel(/^Predicted subject/).selectOption("pred");
    await expect(page.getByRole("heading", { name: "By label" })).toBeVisible();
    expect(await scrollsSideways(page)).toBe(false);
    await page.screenshot({ path: `${SHOTS}/runs-phone.png`, fullPage: true });
  });

  test("nor does a session's detail", async ({ page }) => {
    await open(page, "demo");
    await page.getByText("Table view of the sessions").click();
    await page.getByRole("button", { name: "Details of session 1" }).click();
    await expect(page.locator("#session-title")).toHaveText("Session 1");
    await expect(page.locator(".session-detail").getByText("Loading…")).toHaveCount(0);
    expect(await scrollsSideways(page)).toBe(false);
    await page.locator(".session-detail").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/session-detail-phone.png` });
  });
});
