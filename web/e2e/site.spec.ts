/* The whole static demo, opened from `file://` with no server behind it: the home page and its links,
   the documentation, the sample report and the dashboard. Nothing may be fetched from anywhere but
   the folder (docs/demo.md), and every test fails on a script or console error (fixtures.ts). */
import { type Page, expect } from "@playwright/test";
import { test } from "./fixtures";
import { at } from "./site";

const BANNER = "Demo data, synthetic: this is not a real person's time.";

/** Every request a page makes, to be checked at the end: all of them are to files. */
function watchRequests(page: Page): string[] {
  const urls: string[] = [];
  page.on("request", (request) => urls.push(request.url()));
  return urls;
}

const fromDisk = (urls: string[]) => urls.filter((url) => !/^(file|data|blob|about):/.test(url));

test("the home page says the data is synthetic and links the dashboard, the report and the docs", async ({
  page,
}) => {
  const urls = watchRequests(page);
  await page.goto(at("index.html"));
  await expect(page.getByRole("heading", { name: "heartline demo", level: 1 })).toBeVisible();
  await expect(page.getByText(BANNER)).toBeVisible();
  const links = await page.locator("main a").evaluateAll((all) => all.map((a) => a.getAttribute("href")));
  expect(links).toEqual(["dashboard/index.html", "report.html", "docs/index.html"]);
  expect(fromDisk(urls)).toEqual([]);
});

test("the documentation opens from its home page to another page and back", async ({ page }) => {
  const urls = watchRequests(page);
  await page.goto(at("index.html"));
  await page.getByRole("link", { name: "The documentation" }).click();
  await expect(page.getByRole("heading", { name: "heartline", level: 1 })).toBeVisible();
  await page.getByRole("link", { name: "The static demo" }).first().click();
  await expect(page.getByRole("heading", { name: "The static demo", level: 1 })).toBeVisible();
  await expect(page.getByText("synthetic data", { exact: false }).first()).toBeVisible();
  expect(fromDisk(urls)).toEqual([]);
});

test("the sample report has its headline, says it is synthetic and links back to the home page", async ({
  page,
}) => {
  const urls = watchRequests(page);
  await page.goto(at("report.html"));
  await expect(page.getByRole("heading", { name: /^Report for autonomous-1/, level: 1 })).toBeVisible();
  await expect(page.locator(".banner").first()).toContainText("Demo data, synthetic.");
  await expect(page.getByText("Generated data.")).toBeVisible();
  await expect(page.locator("main section").first()).toBeVisible();
  await page.getByRole("link", { name: "Back to the demo's home page" }).click();
  await expect(page.getByRole("heading", { name: "heartline demo", level: 1 })).toBeVisible();
  expect(fromDisk(urls)).toEqual([]);
});

test("the dashboard opens from the home page and every view has data and the banner", async ({ page }) => {
  const urls = watchRequests(page);
  await page.goto(at("index.html"));
  await page.getByRole("link", { name: "The dashboard" }).click();
  const banner = page.getByLabel("About this demo");
  await expect(banner).toContainText(BANNER);
  await expect(page.locator(".chart canvas")).toBeVisible();
  await expect(page.locator("section", { has: page.getByRole("heading", { name: "Credited time by engine" }) })
    .locator("tbody tr")).toHaveCount(3);
  await page.getByRole("button", { name: "Runs", exact: true }).click();
  await page.getByLabel(/^Observed subject/).selectOption("run-observed");
  await page.getByLabel(/^Predicted subject/).selectOption("run-predicted");
  await expect(page.locator("table", { hasText: "Precision" }).locator("tbody tr")).toHaveCount(3);
  await expect(banner).toContainText(BANNER);
  await page.getByRole("button", { name: "Cohort", exact: true }).click();
  await expect(page.getByRole("button", { name: /^Open the overview of / })).toHaveCount(14);
  await expect(banner).toContainText(BANNER);
  await page.getByRole("link", { name: "Back to the demo's home page" }).click();
  await expect(page.getByRole("heading", { name: "heartline demo", level: 1 })).toBeVisible();
  expect(fromDisk(urls)).toEqual([]);
});
