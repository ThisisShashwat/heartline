/* What the chart actually draws, read back from the SVG the real ECharts makes (the SVG renderer
   stands in for the canvas one, which draws the same option).

   The chart is 800 by 260 px with a grid of 8 px on the left, right and top and 62 px at the
   bottom, so the plot is 784 px wide and 190 px tall. The axis is 1,320 s (`testing.ts`), so one
   second is 784 / 1,320 = 0.59394 px and a time t seconds after 09:00 is at 8 + (t + 30) * 0.59394.

     session 0, 0 to 60 s:        x 25.82, 35.64 wide      session 1, 1,200 to 1,260 s: x 738.55
     the gap, 60 to 1,200 s:      x 61.45, 1,140 s = 677.09 wide
     heartbeats at 0, 60, 1,200 and 1,260 s: x 25.82, 61.45, 738.55 and 774.18

   The value axis is 0 to 2.05 over 190 px, 92.68 px a unit, and both lanes are 0.9 of it: 83.41 px.

   Buckets of 1,000 s from 0 and from 1,000: the first at x 25.82, 593.94 wide; the second would
   start at x 619.76 and is cut at the edge of the plot, 792, so it is 172.24 wide. Opacity is
   0.25 + 0.75 * heartbeats / most: 9 of 9 is 1, and 3 of 9 is 0.5. */
import { cleanup, render } from "@testing-library/react";
import { use } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { withoutCanvas } from "../testing";
import { Chart } from "./Chart";
import { type ChartData, timelineOption } from "./option";
import { LIGHT, type Theme } from "./theme";
import { NINE, SIZE, bucketData, largeTicks, point, pointData, rects, session, ticks } from "./testing";

use([SVGRenderer]);
beforeAll(withoutCanvas);
afterEach(cleanup);

// A colour for each role that nothing else on the chart shares, so a shape is found by its fill.
const THEME: Theme = { ...LIGHT, track: "#aa0001", series2: "#aa0002", series1: "#aa0003" };

function drawn(data: ChartData) {
  const { container } = render(
    <Chart
      option={timelineOption(data, THEME)}
      zoom={[0, 100]}
      onZoom={() => {}}
      label="the timeline"
      renderer="svg"
      size={SIZE}
    />,
  );
  return container;
}

describe("the points view", () => {
  it("draws a rectangle for each session, as wide as it lasts", () => {
    const sessions = rects(drawn(pointData()), THEME.track);
    expect(sessions).toHaveLength(2);
    expect(sessions.map((r) => r.x)).toEqual([expect.closeTo(25.82, 1), expect.closeTo(738.55, 1)]);
    for (const r of sessions) {
      expect(r.width).toBeCloseTo(35.64, 1);
      expect(r.height).toBeCloseTo(83.41, 1);
      expect(r.y).toBeCloseTo(12.63, 1);
    }
  });

  it("draws the gap in the second series colour, between the two sessions", () => {
    const [gap, ...more] = rects(drawn(pointData()), THEME.series2);
    expect(more).toEqual([]);
    expect(gap?.x).toBeCloseTo(61.45, 1);
    expect(gap?.width).toBeCloseTo(677.09, 1);
    expect(gap?.height).toBeCloseTo(83.41, 1);
    expect(gap?.y).toBeCloseTo(109.95, 1);
  });

  it("draws a session of one instant a pixel wide and does not lose it", () => {
    const lone = [session(0, 600, 600)];
    const [only] = rects(drawn(pointData({ sessions: lone, gaps: [] })), THEME.track);
    expect(only?.width).toBe(1);
  });

  it("draws a tick for each heartbeat where its time is", () => {
    const xs = ticks(drawn(pointData()), THEME.series1);
    expect(xs).toEqual([
      expect.closeTo(25.82, 1),
      expect.closeTo(61.45, 1),
      expect.closeTo(738.55, 1),
      expect.closeTo(774.18, 1),
    ]);
  });

  it("draws no gap when there is none", () => {
    expect(rects(drawn(pointData({ gaps: [] })), THEME.series2)).toEqual([]);
  });

  it("draws many heartbeats as one path with a tick each", () => {
    // 800 heartbeats 1.5 s apart, the last at 1,198.5 s, inside the axis that ends at 1,290 s: past
    // the large threshold ECharts joins them into one path. (A heartbeat past the axis is not drawn.)
    const points = Array.from({ length: 800 }, (_, i) => point(i * 1.5));
    const container = drawn(pointData({ view: { kind: "points", points }, gaps: [] }));
    expect(largeTicks(container, THEME.series1)).toBe(800);
    expect(ticks(container, THEME.series1)).toEqual([]);
  });

  it("draws a tick for every heartbeat of a window of a hundred thousand", () => {
    // A count and not a timing (`npm run measure` has the timings): the whole window gets drawn.
    const points = Array.from({ length: 100_000 }, (_, i) => point(i * 30));
    const span = { first: NINE - 30, last: NINE + 100_000 * 30 };
    const container = drawn(pointData({ view: { kind: "points", points }, gaps: [], span }));
    expect(largeTicks(container, THEME.series1)).toBe(100_000);
  });
});

describe("the bucket view", () => {
  it("draws a rectangle for each bucket and none of the gaps or ticks", () => {
    const container = drawn(bucketData());
    expect(rects(container, THEME.series1)).toHaveLength(2);
    expect(rects(container, THEME.series2)).toEqual([]);
    expect(ticks(container, THEME.series1)).toEqual([]);
  });

  it("puts a bucket where its time is and cuts it at the edge of the plot", () => {
    const [first, second] = rects(drawn(bucketData()), THEME.series1);
    expect(first?.x).toBeCloseTo(25.82, 1);
    expect(first?.width).toBeCloseTo(593.94, 1);
    expect(second?.x).toBeCloseTo(619.76, 1);
    expect(second?.width).toBeCloseTo(172.24, 1);
    expect((second?.x ?? 0) + (second?.width ?? 0)).toBeCloseTo(792, 1);
  });

  it("is darker for the bucket with more heartbeats", () => {
    const [first, second] = rects(drawn(bucketData()), THEME.series1);
    expect(first?.opacity).toBeCloseTo(1, 2);
    expect(second?.opacity).toBeCloseTo(0.5, 2);
  });
});
