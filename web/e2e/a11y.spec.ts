/* Accessibility of the dashboard as the real app serves it (a11y.ts has the tests; a11y.static.spec.ts
   runs the same ones over the built demo). */
import { expect } from "@playwright/test";
import { accessibilityTests } from "./a11y";

accessibilityTests({
  name: "app",
  busy: "busy",
  observed: "obs",
  predicted: "pred",
  open: async (page, subject) => {
    await page.goto("/");
    await page.getByLabel(/^Subject/).selectOption(subject);
    await expect(page.locator(".chart canvas")).toBeVisible();
  },
});
