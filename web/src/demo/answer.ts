import { createApi } from "../api/client";
import type { components } from "../api/schema";

type HeartbeatWindow = components["schemas"]["HeartbeatWindow"];

/** The key of the snapshot's description. A request's key starts with `/`, so no request has it. */
export const META = "_meta";

/** What `_meta` of `demo-data.js` says (heartline.demo.snapshot.describe). */
export interface DemoMeta {
  synthetic: true;
  note: string;
  tz: string;
  subjects: string[];
  observed: string;
  predicted: string;
  requests: number;
}

/** The answers of the API the demo was made from, by request key, and what they are. */
export type Snapshot = { [META]: DemoMeta } & Record<string, unknown>;

/** The origin the demo's client asks, which nothing answers: `fetch` is the snapshot. */
const ORIGIN = "http://demo.heartline.invalid";

/** The key of a request: the path, then `?` and the query's `name=value` pairs in code point
 * order, one for each item of a list, nothing encoded. `heartline.demo.snapshot.key` makes the
 * same string. A query that names no pair is just the path. */
export function snapshotKey(url: URL, leaveOut: readonly string[] = []): string {
  const pairs = [...url.searchParams]
    .filter(([name]) => !leaveOut.includes(name))
    .map(([name, value]) => `${name}=${value}`)
    .sort();
  return pairs.length > 0 ? `${url.pathname}?${pairs.join("&")}` : url.pathname;
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** The window of heartbeats from `since` (included) to `until` (not) cut out of the answer for the
 * subject's whole window. Points are cut as the API cuts them. Buckets are the whole window's,
 * so a window with few enough heartbeats to be points has the whole window's bucket width here,
 * and a bucket that the window cuts is kept whole. */
export function cutWindow(whole: HeartbeatWindow, since: number | null, until: number | null): HeartbeatWindow {
  if (whole.bucket_s === null) {
    const points = whole.points.filter(
      (p) => (since === null || p.time >= since) && (until === null || p.time < until),
    );
    return { ...whole, total: points.length, first: points[0]?.time ?? null, last: points.at(-1)?.time ?? null, points };
  }
  const buckets = whole.buckets.filter(
    (b) => (since === null || b.end > since) && (until === null || b.start < until),
  );
  const total = buckets.reduce((sum, b) => sum + b.heartbeats, 0);
  return { ...whole, total, first: buckets[0]?.start ?? null, last: buckets.at(-1)?.end ?? null, buckets };
}

const number = (url: URL, name: string): number | null => {
  const value = url.searchParams.get(name);
  return value === null ? null : Number(value);
};

/** The answer for a heartbeat window the viewer zoomed to, which no snapshot key names. */
function zoomed(snapshot: Snapshot, url: URL): HeartbeatWindow | null {
  if (url.pathname !== "/api/heartbeats") return null;
  const whole = snapshot[snapshotKey(url, ["since", "until"])] as HeartbeatWindow | undefined;
  return whole === undefined ? null : cutWindow(whole, number(url, "since"), number(url, "until"));
}

/** What the demo says for a request it has no answer to. */
export function missing(url: URL): string {
  const hint = url.pathname.startsWith("/api/runs")
    ? " Choose the observed subject run-observed and the predicted subject run-predicted: the demo has runs for no other pair."
    : "";
  return (
    `The demo has no answer for ${snapshotKey(url)}. It holds a fixed set of answers made in advance ` +
    `from synthetic data; run \`heartline serve\` on a database of your own to ask anything.${hint}`
  );
}

/** The answer to `url`: the snapshot's, a zoomed window cut from the whole one, or a 404 that says
 * the demo does not have it. */
export function answer(snapshot: Snapshot, url: URL): Response {
  const found = snapshot[snapshotKey(url)] ?? zoomed(snapshot, url);
  return found !== null && found !== undefined ? json(found) : json({ detail: missing(url) }, 404);
}

/** A `fetch` over the snapshot. A request it cannot answer is also an error in the console, so a
 * test of the demo fails on a request that was left out. */
export function demoFetch(snapshot: Snapshot): typeof globalThis.fetch {
  return async (input, init) => {
    const request = new Request(input, init);
    const response = answer(snapshot, new URL(request.url));
    if (response.status === 404) console.error(`demo: no answer for ${request.url}`);
    return response;
  };
}

/** The API client of the demo: the same paths and types as the real one, answered by `snapshot`. */
export function createDemoApi(snapshot: Snapshot) {
  return createApi(ORIGIN, demoFetch(snapshot));
}

/** The snapshot `demo-data.js` set, or null when the script did not load. */
export function loadSnapshot(from: { HEARTLINE_DEMO?: Snapshot }): Snapshot | null {
  return from.HEARTLINE_DEMO?.[META] === undefined ? null : from.HEARTLINE_DEMO;
}

declare global {
  interface Window {
    HEARTLINE_DEMO?: Snapshot;
  }
}
