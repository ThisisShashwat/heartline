/* The dashboard of the static demo, opened from `file://`: every view has data and the banner, and a
   request the snapshot lacks is a console error, which fails the test (fixtures.ts). */
import { type Page, expect } from "@playwright/test";
import { test } from "./fixtures";
import { at } from "./site";

const SHOTS = "e2e-output/shots";
const BANNER = "Demo data, synthetic: this is not a real person's time.";
const banner = (page: Page) => page.getByLabel("About this demo");

async function open(page: Page) {
  await page.goto(at("dashboard/index.html"));
  await expect(banner(page)).toContainText(BANNER);
  await expect(page.locator(".chart canvas")).toBeVisible();
}

const showView = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();

test("the overview has the credit of each engine, the days, a timeline and the sessions", async ({ page }) => {
  await open(page);
  await expect(page.getByLabel(/^Subject/).locator("option")).toHaveCount(14);
  await expect(page.locator(".facts div", { hasText: "Heartbeats" }).locator("dd")).not.toBeEmpty();
  const engines = page.locator("section", { has: page.getByRole("heading", { name: "Credited time by engine" }) });
  await expect(engines.locator("tbody tr")).toHaveCount(3);
  await expect(page.getByRole("heading", { name: "Credited time per day" })).toBeVisible();
  await expect(page.locator("p[aria-live=polite]")).toContainText("heartbeats");
  await page.getByText("Table view of the sessions").click();
  expect(await page.locator("details table tbody tr").count()).toBeGreaterThan(0);
  await page.screenshot({ path: `${SHOTS}/demo-overview.png`, fullPage: true });
});

test("every subject and every breakdown the snapshot holds opens without an error", async ({ page }) => {
  await open(page);
  for (const subject of ["human-1", "prompted-2", "autonomous-3"]) {
    await page.getByLabel(/^Subject/).selectOption(subject);
    await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
    for (const column of ["language", "category", "editor", "operating_system", "project"]) {
      await page.getByLabel(/^Split by/).selectOption(column);
      await expect(page.locator("section", { hasText: "Breakdown" }).locator("table")).toBeVisible();
    }
    await page.getByLabel(/^Engine/).selectOption("wakatime");
    await page.getByLabel(/^Engine/).selectOption("hackatime");
  }
});

test("a chosen session shows its flags and features from the snapshot", async ({ page }) => {
  await open(page);
  await page.getByLabel(/^Subject/).selectOption("prompted-1");
  await page.getByText("Table view of the sessions").click();
  await page.getByRole("button", { name: /^Details of session / }).first().click();
  const detail = page.locator(".session-detail");
  await expect(detail.getByRole("heading", { name: "Flags" })).toBeVisible();
  await expect(detail.getByRole("heading", { name: "Features" })).toBeVisible();
  await expect(detail.locator("code").first()).toBeVisible();
});

test("zooming cuts the window from the whole one and the buttons keep working", async ({ page }) => {
  await open(page);
  await page.getByLabel(/^Subject/).selectOption("prompted-2");
  const summary = page.locator("p[aria-live=polite]");
  await expect(summary).toContainText("heartbeats");
  await expect(summary).not.toContainText("Loading");
  const whole = (await summary.textContent()) ?? "";
  await page.getByRole("button", { name: "Zoom in" }).click();
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(summary).not.toHaveText(whole);
  await expect(summary).not.toContainText("Loading");
  await page.getByRole("button", { name: "Show everything" }).click();
  await expect(summary).toHaveText(whole);
});

test("the runs view has rows for the observed and predicted subjects the snapshot holds", async ({ page }) => {
  await open(page);
  await showView(page, "Runs");
  await page.getByLabel(/^Observed subject/).selectOption("run-observed");
  await page.getByLabel(/^Predicted subject/).selectOption("run-predicted");
  await expect(banner(page)).toContainText(BANNER);
  const perRun = page.locator("table", { hasText: "Precision" });
  await expect(perRun.locator("tbody tr")).toHaveCount(3);
  await page.screenshot({ path: `${SHOTS}/demo-runs.png`, fullPage: true });
});

test("the cohort has a row for every subject, who stands out and the flag evidence", async ({ page }) => {
  await open(page);
  await showView(page, "Cohort");
  await expect(banner(page)).toContainText(BANNER);
  await expect(page.getByRole("button", { name: /^Open the overview of / })).toHaveCount(14);
  await expect(page.getByRole("heading", { name: "Who stands out" })).toBeVisible();
  const heads = page.locator("th[scope=col] button.sort");
  const names = await heads.allTextContents();
  expect(names.length).toBeGreaterThan(5);
  await heads.nth(2).click();
  await expect(page.locator("th[aria-sort]")).toHaveCount(1);
  await page.getByRole("button", { name: "Show the flag evidence" }).click();
  await expect(page.getByRole("button", { name: "Show the flag evidence" })).toBeHidden();
  await page.screenshot({ path: `${SHOTS}/demo-cohort.png`, fullPage: true });
});
