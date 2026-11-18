import type { Locator, Page } from "@playwright/test";

/** A run of columns of the chart's canvas that hold a colour, in canvas pixels. */
export interface Run {
  from: number;
  to: number;
  /** The rows the colour covers inside the run, first to last. */
  top: number;
  bottom: number;
}

export type Rgb = [number, number, number];

export function hex(color: string): Rgb {
  const n = Number.parseInt(color.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/** Where in the timeline's canvas a colour was painted: columns (within `rows`, a fraction of the
 * height) that hold at least `minPixels` pixels of it, joined into runs. The chart is drawn on a
 * canvas, so what was painted can only be read back from its pixels. */
export async function paintedRuns(
  chart: Locator,
  color: Rgb,
  rows: [number, number] = [0, 1],
  minPixels = 3,
): Promise<{ runs: Run[]; width: number; height: number }> {
  return chart.locator("canvas").evaluate(
    (canvas: HTMLCanvasElement, args) => {
      const { color, rows, minPixels } = args;
      const context = canvas.getContext("2d");
      if (context === null) throw new Error("the chart has no 2d context");
      const { width, height } = canvas;
      const data = context.getImageData(0, 0, width, height).data;
      const y0 = Math.floor(rows[0] * height);
      const y1 = Math.ceil(rows[1] * height);
      const near = (i: number) =>
        Math.abs((data[i] ?? 0) - color[0]) < 4 &&
        Math.abs((data[i + 1] ?? 0) - color[1]) < 4 &&
        Math.abs((data[i + 2] ?? 0) - color[2]) < 4;
      const runs: Run[] = [];
      let current: Run | null = null;
      for (let x = 0; x < width; x++) {
        let count = 0;
        let top = -1;
        let bottom = -1;
        for (let y = y0; y < y1; y++) {
          if (near((y * width + x) * 4)) {
            count++;
            if (top < 0) top = y;
            bottom = y;
          }
        }
        if (count >= minPixels) {
          if (current !== null && current.to === x - 1) {
            current.to = x;
            current.top = Math.min(current.top, top);
            current.bottom = Math.max(current.bottom, bottom);
          } else {
            current = { from: x, to: x, top, bottom };
            runs.push(current);
          }
        }
      }
      return { runs, width, height };
    },
    { color, rows, minPixels },
  );
}

/** Click the middle of a run with a real mouse. Canvas pixels are CSS pixels times the ratio. */
export async function clickRun(page: Page, chart: Locator, run: Run): Promise<void> {
  await chart.scrollIntoViewIfNeeded(); // mouse coordinates are the viewport's, not the page's
  const box = await chart.locator("canvas").boundingBox();
  if (box === null) throw new Error("the chart has no box");
  const ratio = await page.evaluate(() => window.devicePixelRatio);
  const x = box.x + (run.from + run.to + 1) / 2 / ratio;
  const y = box.y + (run.top + run.bottom + 1) / 2 / ratio;
  await page.mouse.click(x, y);
}
