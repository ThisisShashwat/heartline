/* The timeline's data preparation, every figure worked out by hand.

   Times are epoch seconds. 1699952400 is 2023-11-14 09:00 UTC (14:30 in Kolkata).

   axisSpan: 1 percent of a span of 1,000 s is 10 s, under the 30 s minimum, so the pad is 30; of
   10,000 s it is 100 s, which wins.

   windowQuery on the axis 0 to 1,000: 25 to 75 percent is 250 to 750; a side at 0 or 100 is left
   out because `[since, until)` would drop a heartbeat at the edge.

   zoomRange keeps the middle and scales the width; a range that would leave 0 to 100 slides
   instead. 0 to 100 at 1/2: width 50 around 50, from 25. 0 to 20 at 1/2: width 10 around 10, from
   5. 90 to 100 at 2: width 20 around 95 is 85 to 105, slid to 80 to 100. 40 to 60 at 10: width 200
   is capped at 100, all of it.

   longGaps at a timeout of 120 s over the times 0, 100, 220, 341, 341.5 and 1,000: the gaps are 100
   (no), 120 (exactly the timeout, no), 121 (yes), 0.5 (no) and 658.5 (yes). */
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import {
  POINT_LIMIT,
  axisSpan,
  bucketOpacity,
  describeBucket,
  describeGap,
  describeSession,
  engineUsed,
  fullestBucket,
  legendItems,
  longGaps,
  sessionRows,
  viewOf,
  viewSummary,
  windowQuery,
  zoomRange,
} from "./model";

type Bucket = components["schemas"]["HeartbeatBucket"];
type Point = components["schemas"]["HeartbeatPoint"];
type SessionMetrics = components["schemas"]["SessionMetrics"];

const NINE = 1699952400;

const point = (time: number): Point => ({
  seq: 1,
  time,
  category: "coding",
  type: "file",
  entity: "a.py",
  project: "demo",
  language: "Python",
  editor: null,
  is_write: false,
});

const bucket = (start: number, heartbeats: number): Bucket => ({
  start,
  end: start + 20_000,
  heartbeats,
  ai_coding: 0,
  writes: 0,
});

function session(overrides: Partial<SessionMetrics> = {}): SessionMetrics {
  return {
    session: 2,
    start: NINE,
    end: NINE + 3600,
    wall_s: 3600,
    heartbeats: 1234,
    writes: 0,
    known_writes: 0,
    write_ratio: null,
    credited_s: { hackatime: 1800, wakatime: 3600 },
    credit_ratio: { hackatime: 0.5, wakatime: 1 },
    projects: [],
    languages: [],
    ...overrides,
  };
}

describe("viewOf", () => {
  it("is the points when there is no bucket width", () => {
    const answer = { subject: "s", total: 1, first: 1, last: 1, limit: 4, bucket_s: null, buckets: [] };
    expect(viewOf({ ...answer, points: [point(1)] })).toEqual({ kind: "points", points: [point(1)] });
  });

  it("is the buckets and their width when there is one", () => {
    const answer = { subject: "s", total: 11, first: 1, last: 2, limit: 4, bucket_s: 20_000, points: [] };
    const buckets = [bucket(0, 9), bucket(20_000, 2)];
    expect(viewOf({ ...answer, buckets })).toEqual({ kind: "buckets", width_s: 20_000, buckets });
  });
});

describe("axisSpan", () => {
  it("pads by at least 30 s", () => {
    expect(axisSpan(1000, 2000)).toEqual({ first: 970, last: 2030 });
  });

  it("pads a long span by 1 percent", () => {
    expect(axisSpan(0, 10_000)).toEqual({ first: -100, last: 10_100 });
  });

  it("gives one instant a width", () => {
    expect(axisSpan(500, 500)).toEqual({ first: 470, last: 530 });
  });
});

describe("windowQuery", () => {
  const span = { first: 0, last: 1000 };

  it("maps the percents onto the axis", () => {
    expect(windowQuery(span, 25, 75)).toEqual({ since: 250, until: 750 });
  });

  it("asks for everything when the whole axis is in view", () => {
    expect(windowQuery(span, 0, 100)).toEqual({});
  });

  it("leaves out the side that is at the edge", () => {
    expect(windowQuery(span, 0, 50)).toEqual({ until: 500 });
    expect(windowQuery(span, 50, 100)).toEqual({ since: 500 });
  });

  it("keeps a side that is not quite at the edge", () => {
    expect(windowQuery(span, 0.5, 99.5)).toEqual({ since: 5, until: 995 });
  });

  it("follows an axis that does not start at 0", () => {
    expect(windowQuery({ first: 1000, last: 2000 }, 10, 20)).toEqual({ since: 1100, until: 1200 });
  });
});

describe("zoomRange", () => {
  it("zooms in around the middle", () => {
    expect(zoomRange(0, 100, 0.5)).toEqual([25, 75]);
    expect(zoomRange(0, 20, 0.5)).toEqual([5, 15]);
  });

  it("zooms out around the middle", () => {
    expect(zoomRange(10, 20, 2)).toEqual([5, 25]);
  });

  it("slides back inside the axis and does not narrow", () => {
    expect(zoomRange(90, 100, 2)).toEqual([80, 100]);
    expect(zoomRange(0, 10, 2)).toEqual([0, 20]);
  });

  it("stops at the whole axis", () => {
    expect(zoomRange(25, 75, 2)).toEqual([0, 100]);
    expect(zoomRange(40, 60, 10)).toEqual([0, 100]);
  });
});

describe("longGaps", () => {
  const beats = [0, 100, 220, 341, 341.5, 1000].map((time) => ({ time }));

  it("lists the gaps longer than the timeout and not one of exactly the timeout", () => {
    expect(longGaps(beats, 120)).toEqual([
      { from: 220, to: 341, seconds: 121 },
      { from: 341.5, to: 1000, seconds: 658.5 },
    ]);
  });

  it("lists fewer at a longer timeout", () => {
    expect(longGaps(beats, 600)).toEqual([{ from: 341.5, to: 1000, seconds: 658.5 }]);
    expect(longGaps(beats, 900)).toEqual([]);
  });

  it("has no gap for no heartbeat or one", () => {
    expect(longGaps([], 120)).toEqual([]);
    expect(longGaps([{ time: 5 }], 120)).toEqual([]);
  });

  it("lists a gap between two equal times as no gap", () => {
    expect(longGaps([{ time: 5 }, { time: 5 }], 0)).toEqual([]);
  });

  it("leaves out a gap longer than the session threshold, which lies between two sessions", () => {
    // The gaps are 100, 120, 121, 0.5 and 658.5 s. At a threshold of 600 s the last ends a session.
    expect(longGaps(beats, 120, 600)).toEqual([{ from: 220, to: 341, seconds: 121 }]);
    expect(longGaps(beats, 120, 658)).toEqual([{ from: 220, to: 341, seconds: 121 }]);
  });

  it("keeps a gap of exactly the threshold, since a session holds it", () => {
    expect(longGaps(beats, 120, 658.5).map((g) => g.seconds)).toEqual([121, 658.5]);
  });

  it("draws nothing when the timeout is the threshold, as WakaTime's is", () => {
    expect(longGaps(beats, 600, 600)).toEqual([]);
  });

  it("is the old rule when no threshold is given", () => {
    expect(longGaps(beats, 120).length).toBe(2);
    expect(longGaps(beats, 120, Number.POSITIVE_INFINITY)).toEqual(longGaps(beats, 120));
  });

  it("does not draw the nights of a month: a month of days is no wall of gaps", () => {
    // Thirty days, each with a heartbeat at 00:00 and one an hour later: 30 gaps of an hour and 29
    // nights of 23 hours. All 59 are longer than 120 s and none is within a 15 minute session.
    const days = Array.from({ length: 30 }, (_, d) => [0, 3600].map((t) => ({ time: d * 86_400 + t })));
    const month = days.flat();
    expect(longGaps(month, 120)).toHaveLength(59);
    expect(longGaps(month, 120, 900)).toEqual([]);
  });
});

describe("buckets", () => {
  it("is darker for more heartbeats and never invisible", () => {
    expect(bucketOpacity(0, 10)).toBeCloseTo(0.25);
    expect(bucketOpacity(5, 10)).toBeCloseTo(0.625);
    expect(bucketOpacity(10, 10)).toBeCloseTo(1);
  });

  it("is fully dark when there is nothing to compare with", () => {
    expect(bucketOpacity(0, 0)).toBe(1);
  });

  it("finds the fullest bucket", () => {
    expect(fullestBucket([bucket(0, 9), bucket(20_000, 2)])).toBe(9);
    expect(fullestBucket([])).toBe(0);
  });
});

describe("tooltips", () => {
  it("describes a session with what the engine credits, in the zone asked for", () => {
    expect(describeSession(session(), "hackatime", "UTC")).toEqual([
      "Session 2",
      "2023-11-14 09:00 to 2023-11-14 10:00",
      "1h 00m 00s of wall time, 1,234 heartbeats",
      "hackatime credits 30m 00s (50% of the wall time)",
    ]);
    expect(describeSession(session(), "wakatime", "Asia/Kolkata")[1]).toBe(
      "2023-11-14 14:30 to 2023-11-14 15:30",
    );
    expect(describeSession(session(), "wakatime", "UTC")[3]).toBe(
      "wakatime credits 1h 00m 00s (100% of the wall time)",
    );
  });

  it("leaves out the ratio of a session of one instant", () => {
    const lone = session({ wall_s: 0, end: NINE, credited_s: { hackatime: 0 }, credit_ratio: { hackatime: null } });
    expect(describeSession(lone, "hackatime", "UTC")[3]).toBe("hackatime credits 0s");
  });

  it("says so when the engine has no figure for the session", () => {
    expect(describeSession(session(), "wakapi", "UTC")[3]).toBe("wakapi has no credit for it");
  });

  it("describes a gap against the engine's timeout", () => {
    const gap = { from: NINE, to: NINE + 900, seconds: 900 };
    expect(describeGap(gap, "hackatime", 120, "UTC")).toEqual([
      "Gap of 15m 00s",
      "2023-11-14 09:00 to 2023-11-14 09:15",
      "longer than hackatime's timeout of 2m 00s",
    ]);
  });

  it("describes a bucket", () => {
    const b = { start: NINE, end: NINE + 60, heartbeats: 1200, ai_coding: 1000, writes: 15 };
    expect(describeBucket(b, "UTC")).toEqual([
      "2023-11-14 09:00 to 2023-11-14 09:01",
      "1,200 heartbeats, 1,000 ai coding, 15 writes",
    ]);
  });
});

describe("viewSummary", () => {
  it("counts the heartbeats in the buckets and says how to see more", () => {
    // 9 + 2 heartbeats in two buckets of 20,000 s (5 h 33 m 20 s).
    const view = viewOf({
      subject: "s", total: 11, first: 1, last: 2, limit: 4, bucket_s: 20_000, points: [],
      buckets: [bucket(0, 9), bucket(20_000, 2)],
    });
    expect(viewSummary(view, [], "hackatime")).toBe(
      "11 heartbeats in view, drawn as 2 time buckets of 5h 33m 20s. Zoom in to see each heartbeat and the gaps.",
    );
  });

  it("counts the points and the gaps and uses the singular", () => {
    const view = { kind: "points" as const, points: [point(0), point(500), point(501)] };
    const gaps = longGaps(view.points, 120, 900);
    expect(viewSummary(view, gaps, "hackatime")).toBe(
      "3 heartbeats in view, each drawn. 1 gap inside a session longer than hackatime's timeout.",
    );
    expect(viewSummary({ kind: "points", points: [point(0)] }, [], "wakatime")).toBe(
      "1 heartbeat in view, each drawn. 0 gaps inside a session longer than wakatime's timeout.",
    );
  });
});

describe("sessionRows", () => {
  const sessions = [session({ session: 0 }), session({ session: 1 }), session({ session: 2 })];

  it("gives a row per session with the credit of the engine", () => {
    const { rows, hidden } = sessionRows(sessions, "hackatime", "UTC", 5);
    expect(hidden).toBe(0);
    expect(rows[1]).toEqual({
      session: "1",
      start: "2023-11-14 09:00",
      end: "2023-11-14 10:00",
      wall: "1h 00m 00s",
      heartbeats: "1,234",
      credit: "30m 00s",
    });
  });

  it("cuts a long list and counts what it left out", () => {
    const { rows, hidden } = sessionRows(sessions, "hackatime", "UTC", 2);
    expect(rows.map((r) => r.session)).toEqual(["0", "1"]);
    expect(hidden).toBe(1);
  });

  it("shows a dash for an engine with no figure", () => {
    expect(sessionRows(sessions, "wakapi", "UTC", 1).rows[0]?.credit).toBe("-");
  });
});

describe("engineUsed", () => {
  const engines = ["hackatime", "wakatime"].map((name) => ({
    name, fidelity: "reference-sql", timeout_s: 120, inside_s: 0, between_s: 0, total_s: 0,
  }));

  it("finds the engine by name", () => {
    expect(engineUsed(engines, "wakatime")?.name).toBe("wakatime");
  });

  it("falls back to the first engine for a name the answer does not have", () => {
    expect(engineUsed(engines, "wakapi")?.name).toBe("hackatime");
  });

  it("is null for no engines", () => {
    expect(engineUsed([], "hackatime")).toBeNull();
  });
});

describe("legendItems", () => {
  const hackatime = { name: "hackatime", fidelity: "reference-sql", timeout_s: 120, inside_s: 0, between_s: 0, total_s: 0 };

  it("names the session threshold, the heartbeat and the gap against the engine's timeout", () => {
    expect(legendItems({ kind: "points", points: [] }, hackatime, 900)).toEqual([
      { mark: "session", text: "Session: heartbeats with no gap over 15m 00s" },
      { mark: "beat", text: "Heartbeat" },
      { mark: "gap", text: "Gap inside a session, longer than hackatime's timeout of 2m 00s" },
    ]);
  });

  it("says in the bucket view that darker is more and where the gaps went", () => {
    expect(legendItems({ kind: "buckets", width_s: 1000, buckets: [] }, hackatime, 900)).toEqual([
      { mark: "session", text: "Session: heartbeats with no gap over 15m 00s" },
      { mark: "beat", text: "Heartbeats in a time bucket: darker is more" },
      { mark: "none", text: "Gaps are drawn once the window holds 5,000 heartbeats or fewer. Zoom in." },
    ]);
  });
});

describe("POINT_LIMIT", () => {
  it("is inside what the API accepts", () => {
    expect(POINT_LIMIT).toBeGreaterThanOrEqual(4);
    expect(POINT_LIMIT).toBeLessThanOrEqual(100_000);
  });
});
