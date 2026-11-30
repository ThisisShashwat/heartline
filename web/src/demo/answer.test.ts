/* The demo's client over a snapshot: its keys are the ones heartline.demo.snapshot writes, a zoomed
   window is cut from the whole one, and a request with no answer says so. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { META, type Snapshot, answer, createDemoApi, cutWindow, loadSnapshot, missing, snapshotKey } from "./answer";

type HeartbeatWindow = components["schemas"]["HeartbeatWindow"];

const url = (path: string) => new URL(`http://demo.heartline.invalid${path}`);

describe("snapshotKey", () => {
  // The same cases are in tests/demo/test_snapshot.py, so the two sides make one key.
  it("is the path when there is no query", () => {
    expect(snapshotKey(url("/api/health"))).toBe("/api/health");
  });

  it("sorts the pairs and keeps each item of a list", () => {
    const query = "?tz=UTC&subject=a&limit=5";
    expect(snapshotKey(url(`/api/x${query}`))).toBe("/api/x?limit=5&subject=a&tz=UTC");
    expect(snapshotKey(url("/api/durations?group_by=project&group_by=day&engine=hackatime"))).toBe(
      "/api/durations?engine=hackatime&group_by=day&group_by=project",
    );
  });

  it("writes a whole number as the browser does, with no point", () => {
    expect(snapshotKey(url(`/api/x?a=${900}&b=${0.5}&c=${true}&d=${7}`))).toBe("/api/x?a=900&b=0.5&c=true&d=7");
  });

  it("can leave a name out", () => {
    expect(snapshotKey(url("/api/heartbeats?subject=a&since=5&until=9&limit=5000"), ["since", "until"])).toBe(
      "/api/heartbeats?limit=5000&subject=a",
    );
  });
});

const point = (time: number) => ({
  seq: time, time, category: "coding", type: "file", entity: "e", project: "p", language: null, editor: null, is_write: null,
});

const POINTS: HeartbeatWindow = {
  subject: "a", total: 4, first: 10, last: 40, limit: 5000, bucket_s: null,
  points: [10, 20, 30, 40].map(point), buckets: [],
};

const bucket = (start: number, heartbeats: number) => ({ start, end: start + 100, heartbeats, ai_coding: 0, writes: 0 });

const BUCKETS: HeartbeatWindow = {
  subject: "a", total: 7, first: 0, last: 300, limit: 5000, bucket_s: 100,
  points: [], buckets: [bucket(0, 2), bucket(100, 3), bucket(200, 2)],
};

describe("cutWindow", () => {
  it("keeps the points from `since` up to, and not including, `until`", () => {
    const cut = cutWindow(POINTS, 20, 40);
    expect(cut.points.map((p) => p.time)).toEqual([20, 30]);
    expect([cut.total, cut.first, cut.last]).toEqual([2, 20, 30]);
  });

  it("is open at an end that is not given", () => {
    expect(cutWindow(POINTS, null, 30).points.map((p) => p.time)).toEqual([10, 20]);
    expect(cutWindow(POINTS, 30, null).points.map((p) => p.time)).toEqual([30, 40]);
  });

  it("says nothing of a window with no heartbeat", () => {
    const cut = cutWindow(POINTS, 50, 60);
    expect([cut.total, cut.first, cut.last, cut.points]).toEqual([0, null, null, []]);
  });

  it("keeps the buckets that touch the window, whole, and counts them", () => {
    const cut = cutWindow(BUCKETS, 150, 220);
    expect(cut.buckets.map((b) => b.start)).toEqual([100, 200]);
    expect([cut.total, cut.first, cut.last, cut.bucket_s]).toEqual([5, 100, 300, 100]);
  });

  it("does not keep a bucket that ends where the window starts or starts where it ends", () => {
    expect(cutWindow(BUCKETS, 100, 200).buckets.map((b) => b.start)).toEqual([100]);
  });
});

const SNAPSHOT: Snapshot = {
  [META]: { synthetic: true, note: "n", tz: "UTC", subjects: ["a"], observed: "o", predicted: "p", requests: 2 },
  "/api/subjects": { subjects: [{ subject: "a", heartbeats: 4, first: 10, last: 40 }] },
  "/api/heartbeats?limit=5000&subject=a": POINTS,
};

describe("answer", () => {
  it("gives the snapshot's answer for a key", async () => {
    const response = answer(SNAPSHOT, url("/api/subjects"));
    expect(response.status).toBe(200);
    expect(await response.json()).toEqual(SNAPSHOT["/api/subjects"]);
  });

  it("cuts a zoomed window of heartbeats from the whole window's answer", async () => {
    const response = answer(SNAPSHOT, url("/api/heartbeats?subject=a&limit=5000&since=15&until=35"));
    expect(((await response.json()) as HeartbeatWindow).points.map((p) => p.time)).toEqual([20, 30]);
  });

  it("answers 404 with a sentence for a request it has no answer to", async () => {
    const response = answer(SNAPSHOT, url("/api/summary?subject=a"));
    expect(response.status).toBe(404);
    const { detail } = (await response.json()) as { detail: string };
    expect(detail).toContain("/api/summary?subject=a");
    expect(detail).toContain("fixed set of answers");
  });

  it("is no better for a window of a subject it has no whole window of", () => {
    expect(answer(SNAPSHOT, url("/api/heartbeats?subject=b&limit=5000&since=1")).status).toBe(404);
  });

  it("names the two subjects the runs view has data for", () => {
    expect(missing(url("/api/runs/validation?observed=a&predicted=b&tolerance=60"))).toContain("run-observed");
    expect(missing(url("/api/summary?subject=a"))).not.toContain("run-observed");
  });
});

describe("the demo's client", () => {
  afterEach(() => vi.restoreAllMocks());

  it("is the API client over the snapshot", async () => {
    const api = createDemoApi(SNAPSHOT);
    expect(await unwrap(api.GET("/api/subjects"))).toEqual(SNAPSHOT["/api/subjects"]);
  });

  it("fails with the sentence, and in the console, for a request that is not in it", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const api = createDemoApi(SNAPSHOT);
    await expect(unwrap(api.GET("/api/summary", { params: { query: { subject: "a" } } }))).rejects.toThrow(
      ApiError,
    );
    expect(error).toHaveBeenCalledOnce();
  });
});

describe("loadSnapshot", () => {
  it("is the snapshot that demo-data.js set", () => {
    expect(loadSnapshot({ HEARTLINE_DEMO: SNAPSHOT })).toBe(SNAPSHOT);
  });

  it("is null when the script did not load", () => {
    expect(loadSnapshot({})).toBeNull();
  });
});
