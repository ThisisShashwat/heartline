import { type Page, expect, test } from "@playwright/test";

/** What the page recorded about itself from the start of the load (see `watch`). */
interface Recorded {
  longTasks: { start: number; ms: number }[];
  frames: { at: number; ms: number }[];
  /** The first frame in which the heartbeat lane held a blue pixel: the series, not the axes. */
  paintedAt: number | null;
  /** Bluish pixels in the heartbeat lane (the lower half of the chart), over every canvas layer. */
  countBlue: (step: number) => number;
}

/** Record long tasks and the gaps between animation frames from before the page's own scripts run,
 * and note the first frame in which the series is on the canvas. ECharts draws a big series on its
 * own canvas layer, so every canvas of the chart is read, not the first. */
async function watch(page: Page) {
  await page.addInitScript(() => {
    const countBlue = (step: number) => {
      let count = 0;
      for (const canvas of document.querySelectorAll<HTMLCanvasElement>(".chart canvas")) {
        const top = Math.floor(canvas.height * 0.45);
        const rows = Math.floor(canvas.height * 0.35);
        const data = canvas.getContext("2d")?.getImageData(0, top, canvas.width, rows).data;
        for (let i = 0; data && i < data.length; i += 4 * step) {
          const [r = 0, g = 0, b = 0, a = 0] = [data[i], data[i + 1], data[i + 2], data[i + 3]];
          if (a > 0 && b > r + 40 && b > g + 15) count++;
        }
      }
      return count;
    };
    const rec: Recorded = { longTasks: [], frames: [], paintedAt: null, countBlue };
    (window as unknown as { __recorded: Recorded }).__recorded = rec;
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) rec.longTasks.push({ start: e.startTime, ms: e.duration });
    }).observe({ type: "longtask", buffered: true });
    let last = performance.now();
    const tick = (now: number) => {
      rec.frames.push({ at: now, ms: now - last });
      last = now;
      if (rec.paintedAt === null && countBlue(7) > 0) rec.paintedAt = now;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

/** The numbers for the window the page asked for, once the series has been painted and has rested. */
async function measure(page: Page) {
  const paintedAt = () =>
    page.evaluate(() => (window as unknown as { __recorded: Recorded }).__recorded.paintedAt);
  await expect.poll(paintedAt, { timeout: 60_000 }).not.toBeNull();
  await page.waitForTimeout(2_000);
  return page.evaluate(() => {
    const rec = (window as unknown as { __recorded: Recorded }).__recorded;
    const request = performance
      .getEntriesByType("resource")
      .find((e) => e.name.includes("/api/heartbeats")) as PerformanceResourceTiming;
    const since = request.responseEnd;
    const frames = rec.frames.filter((f) => f.at >= since);
    const tasks = rec.longTasks.filter((t) => t.start + t.ms >= since);
    return {
      bluePixels: rec.countBlue(1),
      transferKB: Math.round(request.transferSize / 1024),
      responseEndMs: Math.round(since),
      paintedAfterResponseMs: Math.round((rec.paintedAt ?? Number.NaN) - since),
      longTasksAfterResponse: tasks.length,
      longestTaskMs: Math.round(Math.max(0, ...tasks.map((t) => t.ms))),
      blockedMs: Math.round(tasks.reduce((sum, t) => sum + t.ms, 0)),
      longestFrameMs: Math.round(Math.max(0, ...frames.map((f) => f.ms))),
    };
  });
}

const report = (what: string, numbers: object) =>
  process.stdout.write(`${what}: ${JSON.stringify(numbers)}\n`);

// 100,000 heartbeats in one window, headless Chromium, canvas 2D without a GPU: a ceiling and not
// the speed of a person's machine. The ceilings are generous on purpose, the numbers are printed.
test("the page's own window of 100,000 heartbeats (time buckets) paints without a long stall", async ({
  page,
}) => {
  await watch(page);
  await page.goto("/");
  const numbers = await measure(page);
  report("100,000 heartbeats as buckets (limit=5000)", numbers);
  expect(numbers.bluePixels).toBeGreaterThan(10_000);
  expect(numbers.paintedAfterResponseMs).toBeLessThan(5_000);
  expect(numbers.longestFrameMs).toBeLessThan(3_000);
});

test("every one of the 100,000 heartbeats as a tick (limit=100000) paints too", async ({ page }) => {
  await page.route("**/api/heartbeats?**", (route) =>
    route.continue({ url: route.request().url().replace("limit=5000", "limit=100000") }),
  );
  await watch(page);
  await page.goto("/");
  const numbers = await measure(page);
  report("100,000 heartbeats as ticks (limit=100000)", numbers);
  await page.locator(".chart").scrollIntoViewIfNeeded();
  await page.screenshot({ path: "e2e-output/shots/timeline-100000-ticks.png" });
  expect(numbers.bluePixels).toBeGreaterThan(10_000);
  expect(numbers.paintedAfterResponseMs).toBeLessThan(15_000);
  expect(numbers.longestFrameMs).toBeLessThan(10_000);
});
