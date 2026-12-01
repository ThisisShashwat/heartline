import { type Page, expect } from "@playwright/test";
import { test } from "./fixtures";

const SHOTS = "e2e-output/shots";

// `serve.py main` has four subjects: `busy` (30 days from 1 October 2026) and three of 14 November
// 2023, whose first heartbeats are at 09:00:00 (`demo`), 09:00:30 (`obs`) and 09:00:45 (`pred`). In
// name order they are busy, demo, obs, pred; by `first_time`, largest first, busy is still first
// and the others turn round, so the order is not the name order and not the heartbeats' either.
const BY_NAME = ["busy", "demo", "obs", "pred"];
const BY_FIRST_TIME = ["busy", "pred", "obs", "demo"];

const scrollsSideways = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);

const rows = (page: Page) => page.locator("#cohort-title ~ .table-scroll tbody th");
const heads = (page: Page) => page.locator("#cohort-title ~ .table-scroll thead th");
const sortedHeads = (page: Page) => page.locator("#cohort-title ~ .table-scroll thead th[aria-sort]");

/** Open the cohort view and wait for its table. */
async function openCohort(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Cohort" }).click();
  await expect(rows(page)).toHaveCount(BY_NAME.length);
}

test("the table is in the name order, and a column's button puts it in that column's order", async ({ page }) => {
  await openCohort(page);
  await expect(rows(page)).toHaveText(BY_NAME);
  await expect(sortedHeads(page)).toHaveCount(1);
  await expect(sortedHeads(page)).toHaveText("subject");
  await expect(sortedHeads(page)).toHaveAttribute("aria-sort", "ascending");

  await page.getByRole("button", { name: "first time" }).click();
  await expect(rows(page)).toHaveText(BY_FIRST_TIME);
  await expect(sortedHeads(page)).toHaveCount(1);
  await expect(sortedHeads(page)).toHaveText("first time");
  await expect(sortedHeads(page)).toHaveAttribute("aria-sort", "descending");

  // The order on the page is the order the API gives for the same ask.
  const served = await page.request.get("/api/cohort?sort=first_time");
  const names = ((await served.json()) as { rows: { subject: string }[] }).rows.map((r) => r.subject);
  expect(names).toEqual(BY_FIRST_TIME);

  await page.getByRole("button", { name: "first time" }).click();
  await expect(rows(page)).toHaveText(BY_NAME);
  await expect(sortedHeads(page)).toHaveText("subject");
});

test("a sort button is in every column's head", async ({ page }) => {
  await openCohort(page);
  // Two for the subject, five facts, three engines' credit and two for each of the fourteen flags.
  const count = await heads(page).count();
  expect(count).toBe(2 + 5 + 3 + 2 * 14);
  await expect(heads(page).getByRole("button")).toHaveCount(count);
});

test("it says who stands out, and why a small cohort has no outlier", async ({ page }) => {
  await openCohort(page);
  await expect(page.getByRole("heading", { name: "Who stands out" })).toBeVisible();
  await expect(page.getByText(/No outlier is reported: no column has an outlier test/)).toBeVisible();
  await expect(page.getByText(/fewer than 8 say nothing about usual/).first()).toBeVisible();
});

test("the flag evidence waits to be asked for, and `busy` has a metronomic session", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => asked.push(new URL(request.url()).pathname));
  await openCohort(page);
  await expect(page.getByText(/stands out in|No outlier is reported/).first()).toBeVisible();
  expect(asked).not.toContain("/api/cohort/flags");

  await page.getByRole("button", { name: "Show the flag evidence" }).click();
  const finding = page.locator(".flag-finding", { hasText: "metronomic_cadence" });
  await expect(finding.getByText(/^Could also be:/)).toBeVisible();
  await expect(finding.getByText(/^Counted in sessions\./)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Signs that nobody was attending" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What produced these heartbeats" })).toBeVisible();
  await expect(finding.getByText(/^busy:.* of evidence in .* credited inside by Hackatime$/)).toBeVisible();
  await expect(page.getByText("Flags are evidence for a human reviewer, not verdicts.").first()).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/cohort-flags.png`, fullPage: true });
});

test("a row opens that subject's overview", async ({ page }) => {
  await openCohort(page);
  await page.getByRole("button", { name: "Open the overview of obs" }).click();
  await expect(page.getByRole("button", { name: "Overview" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByLabel(/^Subject/)).toHaveValue("obs");
  await expect(page.getByRole("heading", { name: "Cohort" })).toBeHidden();
});

test("the cohort is asked for once, however often the views are switched", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => asked.push(new URL(request.url()).pathname));
  await page.goto("/");
  expect(asked).not.toContain("/api/cohort");
  await openCohort(page);
  const first = asked.filter((p) => p === "/api/cohort").length;
  await page.getByRole("button", { name: "Runs" }).click();
  await page.getByRole("button", { name: "Cohort" }).click();
  await expect(rows(page)).toHaveCount(BY_NAME.length);
  expect(asked.filter((p) => p === "/api/cohort")).toHaveLength(first);
});

test("the table is shown in the light and the dark theme", async ({ page }) => {
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await openCohort(page);
    await page.screenshot({ path: `${SHOTS}/cohort-${scheme}.png`, fullPage: true });
  }
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the page does not scroll sideways and the table scrolls inside its own box", async ({ page }) => {
    await openCohort(page);
    expect(await scrollsSideways(page)).toBe(false);
    const box = page.locator("#cohort-title ~ .table-scroll");
    const wider = await box.evaluate((element) => element.scrollWidth > element.clientWidth);
    expect(wider, "30 columns do not fit in 390 px, so the box scrolls").toBe(true);
    await page.getByRole("button", { name: "first time" }).click();
    await expect(rows(page)).toHaveText(BY_FIRST_TIME);
    await page.getByRole("button", { name: "Show the flag evidence" }).click();
    await expect(page.locator(".flag-finding").first()).toBeVisible();
    expect(await scrollsSideways(page)).toBe(false);
    await page.screenshot({ path: `${SHOTS}/cohort-phone.png`, fullPage: true });
  });
});
