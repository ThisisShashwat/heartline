/* How long the timeline takes to prepare and draw a window of 100,000 heartbeats. Run it with
   `npm run measure` (it is not part of `npm test`, which takes no timings).

   What this measures and what it does not. The stages before ECharts (parsing the answer, the
   gaps, the option) are the same code a browser runs, timed here on Node. ECharts is the real
   library with its SVG renderer, because there is no canvas in this environment: that times its
   data processing, layout and building of the shapes, which the canvas renderer shares, and then
   the making of an SVG string. It does not time the canvas painting of the one path that holds the
   ticks, which only a browser can. So the numbers say how long the JavaScript before the paint
   blocks the page, and nothing about the frame the paint then takes.

   The two windows are the same day twice: 100,000 heartbeats 30 s apart with a 20 minute break
   after every 500 (200 gaps), drawn as 100,000 ticks (what ECharts would be given if `POINT_LIMIT`
   were raised to the API's most), and as the few thousand time buckets of 1,000 s that the page's
   limit of 5,000 gives, which is what a window this size is drawn as. */
import { cleanup, render } from "@testing-library/react";
import { init, use } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { withoutCanvas } from "../testing";
import { Chart } from "./Chart";
import { longGaps, viewOf } from "./model";
import { type ChartData, timelineOption } from "./option";
import { LIGHT } from "./theme";
import { SIZE, largeTicks, rects } from "./testing";

use([SVGRenderer]);
beforeAll(withoutCanvas);

type Point = components["schemas"]["HeartbeatPoint"];
type Bucket = components["schemas"]["HeartbeatBucket"];

const COUNT = 100_000;
const START = 1699952400;
const BREAK_S = 1200;
const RUNS = 3;
const THEME = { ...LIGHT, series1: "#aa0003", series2: "#aa0002" };
const results: string[] = [];

/** `COUNT` heartbeats 30 s apart, with a break of `BREAK_S` after every 500 of them. */
function syntheticPoints(): Point[] {
  return Array.from({ length: COUNT }, (_, i) => ({
    seq: i + 1,
    time: START + i * 30 + Math.floor(i / 500) * BREAK_S,
    category: "coding",
    type: "file",
    entity: `src/file${i % 40}.py`,
    project: "demo",
    language: "Python",
    editor: "vscode",
    is_write: i % 3 === 0,
  }));
}

/** The time buckets `width_s` wide of `points`, as the API sends them. */
function bucketsOf(points: Point[], width_s: number): Bucket[] {
  const counts = new Map<number, Bucket>();
  for (const p of points) {
    const start = Math.floor(p.time / width_s) * width_s;
    const bucket = counts.get(start) ?? { start, end: start + width_s, heartbeats: 0, ai_coding: 0, writes: 0 };
    bucket.heartbeats += 1;
    if (p.is_write) bucket.writes += 1;
    counts.set(start, bucket);
  }
  return [...counts.values()].sort((a, b) => a.start - b.start);
}

/** The median and the best of `RUNS` runs of `fn`, in milliseconds, and its last result. */
function timed<T>(label: string, fn: () => T): T {
  const times: number[] = [];
  let value!: T;
  for (let run = 0; run < RUNS; run += 1) {
    const began = performance.now();
    value = fn();
    times.push(performance.now() - began);
  }
  times.sort((a, b) => a - b);
  results.push(`${label.padEnd(58)} median ${(times[1] ?? 0).toFixed(0).padStart(6)} ms   best ${(times[0] ?? 0).toFixed(0).padStart(6)} ms`);
  return value;
}

/** ECharts' server-side mode: no DOM at all, so no cost of jsdom making SVG nodes. `setOption`
 * processes the data, lays it out and builds the shapes; the SVG string is the paint's stand-in. */
function inEcharts(data: ChartData, paint: boolean): void {
  const chart = init(null, undefined, { renderer: "svg", ssr: true, ...SIZE });
  chart.setOption(timelineOption(data, THEME));
  if (paint) chart.renderToSVGString();
  chart.dispose();
}

afterAll(() => {
  process.stdout.write(`\n${results.join("\n")}\n\n`);
});

describe("a window of 100,000 heartbeats", () => {
  const points = syntheticPoints();
  const span = { first: START - 3600, last: (points.at(-1)?.time ?? START) + 3600 };
  const sessionsOf = (): ChartData["sessions"] => [];

  it("as 100,000 ticks", () => {
    const answer = {
      subject: "s", total: COUNT, first: START, last: span.last - 3600,
      limit: COUNT, bucket_s: null, points, buckets: [],
    };
    const text = JSON.stringify(answer);
    results.push(`the answer as JSON: ${(text.length / 1e6).toFixed(1)} MB`);
    const parsed = timed("100,000 points: JSON.parse of the answer", () => JSON.parse(text) as typeof answer);
    const view = timed("100,000 points: viewOf", () => viewOf(parsed));
    const gaps = timed("100,000 points: longGaps", () => longGaps(points, 120));
    const data: ChartData = { span, view, gaps, sessions: sessionsOf(), engine: "hackatime", timeoutS: 120, tz: "UTC", selected: null };
    timed("100,000 points: timelineOption", () => timelineOption(data, THEME));
    timed("100,000 points: ECharts setOption, no DOM", () => inEcharts(data, false));
    timed("100,000 points: ECharts setOption and SVG string, no DOM", () => inEcharts(data, true));
    const container = timed("100,000 points: the Chart component in jsdom (SVG DOM)", () => {
      const { container } = render(
        <Chart option={timelineOption(data, THEME)} zoom={[0, 100]} onZoom={() => {}} label="t" renderer="svg" size={SIZE} />,
      );
      const kept = container.cloneNode(true) as HTMLElement;
      cleanup();
      return kept;
    });
    expect(gaps).toHaveLength(COUNT / 500 - 1);
    expect(largeTicks(container, THEME.series1)).toBe(COUNT);
    expect(rects(container, THEME.series2)).toHaveLength(COUNT / 500 - 1);
  });

  it("as time buckets", () => {
    const buckets = timed("buckets: build the buckets of 1,000 s (the server's work)", () => bucketsOf(points, 1000));
    const data: ChartData = {
      span, view: { kind: "buckets", width_s: 1000, buckets }, gaps: [], sessions: sessionsOf(),
      engine: "hackatime", timeoutS: 120, tz: "UTC", selected: null,
    };
    results.push(`buckets: ${buckets.length} of 1,000 s`);
    timed("buckets: timelineOption", () => timelineOption(data, THEME));
    timed("buckets: ECharts setOption, no DOM", () => inEcharts(data, false));
    timed("buckets: ECharts setOption and SVG string, no DOM", () => inEcharts(data, true));
    const container = timed("buckets: the Chart component in jsdom (SVG DOM)", () => {
      const { container } = render(
        <Chart option={timelineOption(data, THEME)} zoom={[0, 100]} onZoom={() => {}} label="t" renderer="svg" size={SIZE} />,
      );
      const kept = container.cloneNode(true) as HTMLElement;
      cleanup();
      return kept;
    });
    expect(rects(container, THEME.series1)).toHaveLength(buckets.length);
  });
});
