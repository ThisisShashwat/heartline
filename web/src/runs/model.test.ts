/* The runs view's models. Three runs on 2023-11-14 (UTC), with the figures as `runs validate`
   would give them:

   r1, label autonomous: 09:00 to 10:00. 4 predicted and 4 observed heartbeats, 2 paired: precision
     2/4 and recall 2/4, 50% each. Of its 5 observed heartbeats 3 carry its session id, 1 another
     and 1 none, so 2 of 5 = 40% are unattributed and the key does not hold. Hackatime credits the
     observed side 390 s (6m 30s) and loses 2,580 s (43m 00s) to the cap, the predicted side 265 s
     (4m 25s) and loses 2,400 s (40m 00s).
   r2, label autonomous, an error with no end event: 10:00 until the next run. Nothing predicted,
     so precision has nothing to divide: n/a, and recall 0 of 3 is 0%. Observed credit 150 s
     (2m 30s), predicted 0 s, nothing lost either side. No session id, so no key to check.
   r3, no label: 11:00 to 11:30. 2 paired of 2 and 2: 100%. Its 2 heartbeats have no ai_session at
     all: 100% unattributed, which is no evidence about the key. Credit 30 s each side, the
     observed side losing 90 s to a join and 10 s to the cap.

   By label (Hackatime): autonomous has 2 runs, 390 + 150 = 540 s (9m 00s) observed and 265 + 0 s
   (4m 25s) predicted; (none) has 1 run and 30 s each side. */
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { NINE } from "../timeline/testing";
import { engineOf, keyRows, labelTotals, lostText, percentText, runRows } from "./model";

type RunsValidation = components["schemas"]["RunsValidation"];
type RunValidation = components["schemas"]["RunValidation"];

const side = (heartbeats: number, credited_s: number, lost_s: Record<string, number> = {}) => ({
  heartbeats, credited_s, lost_s,
});

const run = (over: Partial<RunValidation>): RunValidation => ({
  run_id: "r", task: null, label: "autonomous", status: "ok", end_source: "event", start: NINE,
  window_end: NINE + 3600, tolerance_s: 60,
  matching: { predicted: 0, observed: 0, matched: 0, precision: null, recall: null },
  session: null, observed: {}, predicted: {},
  ...over,
});

const R1 = run({
  run_id: "r1",
  matching: { predicted: 4, observed: 4, matched: 2, precision: 0.5, recall: 0.5 },
  session: { session_id: "s1", window: 5, same: 3, other: 1, none: 1, unattributed_share: 0.4, holds: false },
  observed: { hackatime: side(5, 390, { capped: 2580 }) },
  predicted: { hackatime: side(4, 265, { capped: 2400 }) },
});
const R2 = run({
  run_id: "r2", status: "error", end_source: null, start: NINE + 3600, window_end: null,
  matching: { predicted: 0, observed: 3, matched: 0, precision: null, recall: 0 },
  observed: { hackatime: side(3, 150) },
  predicted: { hackatime: side(0, 0) },
});
const R3 = run({
  run_id: "r3", label: null, start: NINE + 7200, window_end: NINE + 9000,
  matching: { predicted: 2, observed: 2, matched: 2, precision: 1, recall: 1 },
  session: { session_id: "s3", window: 2, same: 0, other: 0, none: 2, unattributed_share: 1, holds: null },
  observed: { hackatime: side(2, 30, { capped: 10, joined: 90 }) },
  predicted: { hackatime: side(2, 30) },
});
const ALL: RunsValidation = { runs: [R1, R2, R3] };

describe("percentText", () => {
  it("rounds a share to a whole percent and says n/a for one that cannot be given", () => {
    expect(percentText(0.5)).toBe("50%");
    expect(percentText(2 / 3)).toBe("67%");
    expect(percentText(0)).toBe("0%");
    expect(percentText(null)).toBe("n/a");
  });
});

describe("lostText", () => {
  it("lists the causes with the most seconds first", () => {
    expect(lostText({ a: 60, b: 3600 })).toBe("b 1h 00m 00s, a 1m 00s");
  });

  it("says so when nothing was lost, including causes that lost 0", () => {
    expect(lostText({})).toBe("nothing lost");
    expect(lostText({ capped: 0 })).toBe("nothing lost");
  });
});

describe("engineOf", () => {
  it("is Hackatime when the answer has it, else the first engine, else none", () => {
    expect(engineOf({ runs: [run({ observed: { wakatime: side(1, 1), hackatime: side(1, 1) } })] })).toBe("hackatime");
    expect(engineOf({ runs: [run({ observed: { wakatime: side(1, 1) } })] })).toBe("wakatime");
    expect(engineOf({ runs: [] })).toBeNull();
  });
});

describe("runRows", () => {
  const rows = runRows(ALL, "hackatime", "UTC");

  it("has a row per run in the answer's order, with its label (none for no label) and status", () => {
    expect(rows.map((r) => [r.runId, r.label, r.status])).toEqual([
      ["r1", "autonomous", "ok"],
      ["r2", "autonomous", "error"],
      ["r3", "(none)", "ok"],
    ]);
  });

  it("says when a run's end is the last line of its transcript and not an end event", () => {
    const killed = run({
      run_id: "r4", status: "incomplete", end_source: "transcript", window_end: NINE + 2460,
    });
    const [row] = runRows({ runs: [killed] }, "hackatime", "UTC");
    expect([row?.status, row?.window]).toEqual([
      "incomplete (end from its transcript)",
      "2023-11-14 09:00 to 2023-11-14 09:41",
    ]);
  });

  it("words the window, and a run with no end as owning the time to the next", () => {
    expect(rows.map((r) => r.window)).toEqual([
      "2023-11-14 09:00 to 2023-11-14 10:00",
      "2023-11-14 10:00 to the next run",
      "2023-11-14 11:00 to 2023-11-14 11:30",
    ]);
  });

  it("gives the heartbeats on each side, the pairs, and the precision and recall", () => {
    expect(rows.map((r) => [r.observed, r.predicted, r.matched, r.precision, r.recall])).toEqual([
      ["4", "4", "2", "50%", "50%"],
      ["3", "0", "0", "n/a", "0%"],
      ["2", "2", "2", "100%", "100%"],
    ]);
  });

  it("gives what the engine credits each side and what it lost, by cause", () => {
    expect(rows.map((r) => [r.observedCredit, r.observedLost, r.predictedCredit, r.predictedLost])).toEqual([
      ["6m 30s", "capped 43m 00s", "4m 25s", "capped 40m 00s"],
      ["2m 30s", "nothing lost", "0s", "nothing lost"],
      ["30s", "joined 1m 30s, capped 10s", "30s", "nothing lost"],
    ]);
  });

  it("reads the window in the zone asked for", () => {
    expect(runRows({ runs: [R1] }, "hackatime", "Asia/Kolkata")[0]?.window).toBe(
      "2023-11-14 14:30 to 2023-11-14 15:30",
    );
  });

  it("shows a dash for an engine a run has no credit for, and for no engine at all", () => {
    expect(runRows({ runs: [R1] }, "wakatime", "UTC")[0]).toMatchObject({ observedCredit: "-", predictedLost: "-" });
    expect(runRows({ runs: [R1] }, null, "UTC")[0]).toMatchObject({ observedCredit: "-" });
  });
});

describe("keyRows", () => {
  const rows = keyRows(ALL);

  it("counts the window's heartbeats by their session and gives the share left unattributed", () => {
    expect(rows[0]).toEqual({
      runId: "r1", sessionId: "s1", window: "5", same: "3", other: "1", none: "1",
      unattributed: "40%", holds: "does not hold",
    });
  });

  it("cannot check a run with no session id, and shows no counts for it", () => {
    expect(rows[1]).toMatchObject({
      runId: "r2", sessionId: "none: the run has no end event", same: "-", unattributed: "-",
      holds: "cannot be checked",
    });
  });

  it("says no evidence when no heartbeat has an ai_session, which is not the key failing", () => {
    expect(rows[2]).toMatchObject({
      unattributed: "100%", holds: "no evidence either way: no heartbeat has an ai_session",
    });
  });
});

describe("labelTotals", () => {
  it("groups the runs by label in the order the labels appear and adds the credit", () => {
    expect(labelTotals(ALL, "hackatime")).toEqual([
      { label: "autonomous", runs: "2", observed: "9m 00s", predicted: "4m 25s" },
      { label: "(none)", runs: "1", observed: "30s", predicted: "30s" },
    ]);
  });

  it("counts the runs and adds no credit for no engine", () => {
    expect(labelTotals(ALL, null)[0]).toEqual({ label: "autonomous", runs: "2", observed: "0s", predicted: "0s" });
  });

  it("is empty for no runs", () => {
    expect(labelTotals({ runs: [] }, null)).toEqual([]);
  });
});
