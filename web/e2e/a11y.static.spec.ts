/* Accessibility of the built static demo, opened from `file://` with no server: the same tests as
   a11y.spec.ts, over the dashboard the author opens first (e2e/site.ts says where the folder is). */
import { expect } from "@playwright/test";
import { accessibilityTests } from "./a11y";
import { at } from "./site";

accessibilityTests({
  name: "demo",
  busy: "prompted-1",
  observed: "run-observed",
  predicted: "run-predicted",
  open: async (page, subject) => {
    await page.goto(at("dashboard/index.html"));
    await expect(page.getByRole("link", { name: "Back to the demo's home page" })).toBeVisible();
    await page.getByLabel(/^Subject/).selectOption(subject);
    await expect(page.locator(".chart canvas")).toBeVisible();
  },
});
