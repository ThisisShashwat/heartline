import type { components } from "../api/schema";
import type { ChartData } from "./option";

type SessionMetrics = components["schemas"]["SessionMetrics"];
type Point = components["schemas"]["HeartbeatPoint"];

/** 2023-11-14 09:00 UTC, the start of the synthetic day, in epoch seconds. */
export const NINE = 1699952400;

/** jsdom has no layout, so a chart in a test has a size of its own. */
export const SIZE = { width: 800, height: 260 };

export const point = (offset: number): Point => ({
  seq: offset,
  time: NINE + offset,
  category: "coding",
  type: "file",
  entity: "a.py",
  project: "demo",
  language: "Python",
  editor: null,
  is_write: false,
});

/** A session from `start` to `end` seconds after `NINE`, of two heartbeats that Hackatime credits
 * in full. */
export const session = (n: number, start: number, end: number): SessionMetrics => ({
  session: n,
  start: NINE + start,
  end: NINE + end,
  wall_s: end - start,
  heartbeats: 2,
  writes: 0,
  known_writes: 0,
  write_ratio: null,
  credited_s: { hackatime: 60 },
  credit_ratio: { hackatime: 1 },
  projects: [],
  languages: [],
});

export const POINTS = [0, 60, 1200, 1260].map(point);

/** Four heartbeats at 0, 60, 1,200 and 1,260 s after `NINE`: one gap of 1,140 s over a 120 s
 * timeout, and two sessions (09:00 to 09:01 and 09:20 to 09:21). The axis is `NINE - 30` to
 * `NINE + 1290`, which is 1,320 s. */
export function pointData(overrides: Partial<ChartData> = {}): ChartData {
  return {
    span: { first: NINE - 30, last: NINE + 1290 },
    view: { kind: "points", points: POINTS },
    gaps: [{ from: NINE + 60, to: NINE + 1200, seconds: 1140 }],
    sessions: [session(0, 0, 60), session(1, 1200, 1260)],
    engine: "hackatime",
    timeoutS: 120,
    tz: "UTC",
    selected: null,
    ...overrides,
  };
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
  opacity: number;
}

/** The plain rectangles with this fill that a chart drew (the slider's filler has a transform, so
 * it is not one). */
export function rects(container: HTMLElement, fill: string): Rect[] {
  const found: Rect[] = [];
  for (const path of container.querySelectorAll(`svg path[fill="${fill}"]`)) {
    const d = /^M([\d.-]+) ([\d.-]+)l([\d.-]+) 0l0 ([\d.-]+)l/.exec(path.getAttribute("d") ?? "");
    if (d === null || path.hasAttribute("transform")) continue;
    const [, x, y, width, height] = d.map(Number) as [number, number, number, number, number];
    found.push({ x, y, width, height, opacity: Number(path.getAttribute("fill-opacity") ?? 1) });
  }
  return found;
}

/** The x of each heartbeat tick drawn one by one (a chart with few of them), in the order drawn. */
export function ticks(container: HTMLElement, fill: string): number[] {
  const xs: number[] = [];
  for (const path of container.querySelectorAll(`svg path[fill="${fill}"][transform^="matrix(0.5"]`)) {
    const m = /^matrix\(0\.5,0,0,22,([\d.-]+),/.exec(path.getAttribute("transform") ?? "");
    if (m?.[1] !== undefined) xs.push(Number(m[1]));
  }
  return xs;
}

/** How many ticks a chart with many of them drew. ECharts draws those as a single path with a
 * rectangle sub-path each, so the number of sub-paths is the number of heartbeats. */
export function largeTicks(container: HTMLElement, fill: string): number {
  let count = 0;
  for (const path of container.querySelectorAll(`svg path[fill="${fill}"]`)) {
    if (!path.hasAttribute("transform")) count += (path.getAttribute("d")?.match(/M/g) ?? []).length;
  }
  return count;
}

/** The same day too crowded for points: two buckets of 1,000 s holding 9 and 3 heartbeats. */
export function bucketData(): ChartData {
  const buckets = [
    { start: NINE, end: NINE + 1000, heartbeats: 9, ai_coding: 0, writes: 7 },
    { start: NINE + 1000, end: NINE + 2000, heartbeats: 3, ai_coding: 1, writes: 0 },
  ];
  return pointData({ view: { kind: "buckets", width_s: 1000, buckets }, gaps: [] });
}
