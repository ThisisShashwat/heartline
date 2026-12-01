import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { engine, group } from "../testing";
import {
  breakdownRows,
  chooseSubject,
  dailyBars,
  dayAfterKey,
  daysBetween,
  engineRows,
  pickEngine,
  summaryFacts,
  tallestDay,
} from "./model";

type Durations = components["schemas"]["Durations"];

describe("engineRows", () => {
  it("formats each engine's totals", () => {
    // The synthetic day: 750 s credited by Hackatime out of 13,650 s of gaps, 12,900 s lost.
    const durations: Durations = {
      subject: "demo",
      tz: "UTC",
      engines: [engine("hackatime", [], 750.4), engine("wakatime", [], 3600)],
    };
    const [hackatime, wakatime] = engineRows(durations);
    expect(hackatime).toEqual({
      engine: "hackatime",
      fidelity: "reference-sql",
      description: "hackatime credits time",
      timeout: "2m 00s",
      heartbeats: "11",
      credited: "12m 30s",
      hours: "0.21 h",
      server: "750",
      lost: "3h 35m 00s",
    });
    expect(wakatime?.credited).toBe("1h 00m 00s");
    expect(wakatime?.hours).toBe("1.00 h");
  });

  it("is empty for an answer with no engines", () => {
    expect(engineRows({ subject: "demo", tz: "UTC", engines: [] })).toEqual([]);
  });
});

describe("pickEngine", () => {
  const durations: Durations = {
    subject: "demo",
    tz: "UTC",
    engines: [engine("hackatime", []), engine("wakatime", [])],
  };

  it("finds the engine by name, else the first", () => {
    expect(pickEngine(durations, "wakatime")?.engine).toBe("wakatime");
    expect(pickEngine(durations, "wakapi")?.engine).toBe("hackatime");
  });

  it("is null when there are no engines", () => {
    expect(pickEngine({ subject: "demo", tz: "UTC", engines: [] }, "hackatime")).toBeNull();
  });
});

describe("daysBetween", () => {
  it("includes both ends and crosses months, years and a leap day", () => {
    expect(daysBetween("2023-11-14", "2023-11-14")).toEqual(["2023-11-14"]);
    expect(daysBetween("2023-12-30", "2024-01-02")).toEqual([
      "2023-12-30",
      "2023-12-31",
      "2024-01-01",
      "2024-01-02",
    ]);
    expect(daysBetween("2024-02-28", "2024-03-01")).toEqual(["2024-02-28", "2024-02-29", "2024-03-01"]);
  });

  it("is empty when the end is before the start", () => {
    expect(daysBetween("2023-11-15", "2023-11-14")).toEqual([]);
  });
});

describe("dailyBars", () => {
  // Hackatime credited 750 s on the 14th (11 heartbeats) and 375 s on the 16th (5), nothing on the
  // 15th, so the tallest is 750 s and the bars are 1, 0 and 0.5 of it. The API sends the most
  // credited day first, which is not date order.
  const hackatime = engine("hackatime", [
    group({ day: "2023-11-16" }, 375, 5),
    group({ day: "2023-11-14" }, 750, 11),
  ]);

  it("is in date order and fills the quiet day between with a bar of 0", () => {
    expect(dailyBars(hackatime)).toEqual([
      {
        day: "2023-11-14",
        label: "Tue 14 Nov",
        seconds: 750,
        credited: "12m 30s",
        heartbeats: "11",
        height: 1,
      },
      { day: "2023-11-15", label: "Wed 15 Nov", seconds: 0, credited: "0s", heartbeats: "0", height: 0 },
      {
        day: "2023-11-16",
        label: "Thu 16 Nov",
        seconds: 375,
        credited: "6m 15s",
        heartbeats: "5",
        height: 0.5,
      },
    ]);
  });

  it("is empty when no day has credit", () => {
    expect(dailyBars(engine("hackatime", []))).toEqual([]);
  });

  it("has heights of 0 when every day has a credit of 0 (one heartbeat a day)", () => {
    const bars = dailyBars(engine("hackatime", [group({ day: "2023-11-14" }, 0, 1)]));
    expect(bars.map((b) => b.height)).toEqual([0]);
  });

  it("ignores a group with no day", () => {
    const bars = dailyBars(engine("hackatime", [group({ day: null }, 99, 1), group({ day: "2023-11-14" }, 60, 2)]));
    expect(bars.map((b) => b.day)).toEqual(["2023-11-14"]);
  });
});

describe("dayAfterKey", () => {
  it("moves one day with the arrows and to the ends with Home and End", () => {
    expect([
      dayAfterKey("ArrowRight", 1, 5),
      dayAfterKey("ArrowLeft", 1, 5),
      dayAfterKey("Home", 3, 5),
      dayAfterKey("End", 1, 5),
    ]).toEqual([2, 0, 0, 4]);
  });

  it("stops at the first and the last day", () => {
    expect([dayAfterKey("ArrowLeft", 0, 5), dayAfterKey("ArrowRight", 4, 5), dayAfterKey("ArrowRight", 0, 1)]).toEqual([
      0, 4, 0,
    ]);
  });

  it("leaves any other key alone", () => {
    expect([dayAfterKey("Tab", 1, 5), dayAfterKey("a", 1, 5), dayAfterKey("ArrowUp", 1, 5)]).toEqual([null, null, null]);
  });
});

describe("tallestDay", () => {
  const bars = dailyBars(
    engine("hackatime", [
      group({ day: "2023-11-14" }, 300, 4),
      group({ day: "2023-11-15" }, 900, 4),
      group({ day: "2023-11-16" }, 900, 4),
    ]),
  );

  it("is the day with the most credit, the earliest when tied", () => {
    expect(tallestDay(bars)?.day).toBe("2023-11-15");
  });

  it("is null for no days", () => {
    expect(tallestDay([])).toBeNull();
  });
});

describe("summaryFacts", () => {
  // 1699952400 is 2023-11-14 09:00 UTC, which is 14:30 in Kolkata; 1699966050 is 12:47 UTC, 18:17 there.
  const summary = {
    subject: "demo",
    heartbeats: 11000,
    first: 1699952400,
    last: 1699966050,
    imports: 2,
    rejects: 5,
    counts: {},
  };

  it("counts, and reads the first and last heartbeat in the zone", () => {
    expect(summaryFacts(summary, "Asia/Kolkata")).toEqual([
      { label: "Heartbeats", value: "11,000" },
      { label: "First (Asia/Kolkata)", value: "2023-11-14 14:30" },
      { label: "Last (Asia/Kolkata)", value: "2023-11-14 18:17" },
      { label: "Imports", value: "2" },
      { label: "Rows rejected", value: "5" },
    ]);
  });

  it("shows a dash for a subject with no heartbeats", () => {
    const empty = { ...summary, heartbeats: 0, first: null, last: null };
    expect(summaryFacts(empty, "UTC").map((f) => f.value).slice(0, 3)).toEqual(["0", "-", "-"]);
  });
});

describe("breakdownRows", () => {
  // Project `a` credited 600 s (7 heartbeats), `b` 150 s (3) and the heartbeats with no project 30 s
  // (1), most credited first. Widths are of the largest row: 1, 0.25 and 0.05.
  const rows = breakdownRows(
    engine("hackatime", [
      group({ project: "a" }, 600, 7),
      group({ project: "b" }, 150, 3),
      group({ project: null }, 30, 1),
    ]),
    "project",
  );

  it("keeps the API's order and names the group with no value", () => {
    expect(rows.map((r) => r.label)).toEqual(["a", "b", "(none)"]);
    expect(rows.map((r) => r.credited)).toEqual(["10m 00s", "2m 30s", "30s"]);
    expect(rows.map((r) => r.heartbeats)).toEqual(["7", "3", "1"]);
  });

  it("scales the widths to the largest row", () => {
    expect(rows.map((r) => r.width)).toEqual([1, 0.25, 0.05]);
  });

  it("is empty with no groups and has widths of 0 when nothing is credited", () => {
    expect(breakdownRows(engine("hackatime", []), "project")).toEqual([]);
    const zero = breakdownRows(engine("hackatime", [group({ project: "a" }, 0, 1)]), "project");
    expect(zero.map((r) => r.width)).toEqual([0]);
  });
});

describe("chooseSubject", () => {
  const subjects = [
    { subject: "a", heartbeats: 1, first: 0, last: 1 },
    { subject: "b", heartbeats: 2, first: 0, last: 1 },
  ];

  it("keeps the current subject while it is stored", () => {
    expect(chooseSubject(subjects, "b")).toBe("b");
  });

  it("falls back to the first, and to none for an empty database", () => {
    expect(chooseSubject(subjects, null)).toBe("a");
    expect(chooseSubject(subjects, "gone")).toBe("a");
    expect(chooseSubject([], "a")).toBeNull();
  });
});
