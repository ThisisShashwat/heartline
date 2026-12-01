import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { ariaSort, cellText, flagFindingGroups, flagFindings, formatValue, heading, nextSort, outlierLines, untested } from "./model";

type CohortColumn = components["schemas"]["CohortColumn"];
type CohortFlags = components["schemas"]["CohortFlags"];
type CohortOutliers = components["schemas"]["CohortOutliers"];
type ColumnSpread = components["schemas"]["ColumnSpread"];

const column = (name: string, dtype = "BIGINT"): CohortColumn => ({ name, dtype, definition: `The ${name}.` });

// 1,700,000,000 is 22:13:20 UTC on 14 November 2023, which is 03:43:20 on the 15th in Kolkata.
const E = 1_700_000_000;

describe("heading", () => {
  it("writes the seconds an engine credits as `<engine> s`", () => {
    expect(heading("credited_s_hackatime")).toBe("hackatime s");
  });

  it("keeps a flag's id whole in its two columns", () => {
    expect(heading("flag_future_time_sessions")).toBe("future_time sessions");
    expect(heading("flag_future_time_credited_s")).toBe("future_time credited s");
  });

  it("puts spaces for the rest", () => {
    expect(heading("active_days")).toBe("active days");
    expect(heading("subject")).toBe("subject");
  });
});

describe("formatValue", () => {
  it("reads a time in the zone it is given", () => {
    expect(formatValue("first_time", E, "UTC")).toBe("2023-11-14 22:13");
    expect(formatValue("last_time", E, "Asia/Kolkata")).toBe("2023-11-15 03:43");
  });

  it("writes credited seconds as a duration, for an engine and for a flag", () => {
    expect(formatValue("credited_s_hackatime", 120, "UTC")).toBe("2m 00s");
    expect(formatValue("flag_future_time_credited_s", 3725, "UTC")).toBe("1h 02m 05s");
    expect(formatValue("credited_s_wakapi", 0, "UTC")).toBe("0s");
  });

  it("separates the thousands of a count and rounds anything else to two decimals", () => {
    expect(formatValue("heartbeats", 1234, "UTC")).toBe("1,234");
    expect(formatValue("sessions", 1_000_000, "UTC")).toBe("1,000,000");
    expect(formatValue("x", 0.456, "UTC")).toBe("0.46");
  });
});

describe("cellText", () => {
  it("is `-` for no value, which is null, and for a value the row does not have", () => {
    expect(cellText(column("first_time", "DOUBLE"), null, "UTC")).toBe("-");
    expect(cellText(column("first_time", "DOUBLE"), undefined, "UTC")).toBe("-");
  });

  it("is a text as it is, so a label that looks like a number stays text", () => {
    expect(cellText(column("subject", "VARCHAR"), "007", "UTC")).toBe("007");
  });

  it("formats a number by its column", () => {
    expect(cellText(column("heartbeats"), 3, "UTC")).toBe("3");
    expect(cellText(column("credited_s_hackatime", "DOUBLE"), 120, "UTC")).toBe("2m 00s");
  });
});

describe("the order of the rows", () => {
  const columns = [column("subject", "VARCHAR"), column("label", "VARCHAR"), column("heartbeats"), column("sessions")];
  const heads = (sort: string | null) => columns.map((c) => ariaSort(c, sort));

  it("is the name order, which is the subject column's, until a column is asked for", () => {
    expect(heads(null)).toEqual(["ascending", undefined, undefined, undefined]);
    expect(heads("subject")).toEqual(["ascending", undefined, undefined, undefined]);
  });

  it("is on the one column the rows are in the order of: text A to Z, a number largest first", () => {
    expect(heads("label")).toEqual([undefined, "ascending", undefined, undefined]);
    expect(heads("heartbeats")).toEqual([undefined, undefined, "descending", undefined]);
    expect(heads("sessions")).toEqual([undefined, undefined, undefined, "descending"]);
  });

  it("is never on two columns at once", () => {
    for (const sort of [null, "subject", "label", "heartbeats", "sessions", "future_time", "nope"]) {
      expect(heads(sort).filter((value) => value !== undefined).length).toBeLessThanOrEqual(1);
    }
  });

  it("asks for a column, and for the name order when the column is the current one", () => {
    expect(nextSort(null, "heartbeats")).toBe("heartbeats");
    expect(nextSort("sessions", "heartbeats")).toBe("heartbeats");
    expect(nextSort("heartbeats", "heartbeats")).toBeNull();
  });
});

const spread = (over: Partial<ColumnSpread> & { column: string }): ColumnSpread => ({
  subjects: 9,
  median: 5,
  p10: 1.8,
  p90: 26.4,
  mad: 2,
  note: null,
  outliers: [],
  ...over,
});

const outliers = (columns: ColumnSpread[]): CohortOutliers => ({
  note: "An outlier is unusual compared with this cohort and says nothing about why.",
  limit: 3.5,
  min_subjects: 8,
  columns,
});

describe("outlierLines", () => {
  // The cohort of nine of tests/cohort/test_outliers.py: 1 to 8 heartbeats and 100, the median 5
  // and the MAD 2, so the robust z of 100 is 95 / (1.4826 * 2) = 32.04, which is 32.0 to a decimal.
  // The credit is 30 s a gap: 2,970 s is 49 min 30 s and the median 120 s is 2 min.
  const nine = outliers([
    spread({ column: "heartbeats", outliers: [{ subject: "s9", value: 100, z: 32.04 }] }),
    spread({
      column: "credited_s_hackatime",
      median: 120,
      mad: 60,
      outliers: [{ subject: "s9", value: 2970, z: 32.04 }],
    }),
  ]);

  it("says what the value is and how far from the median, and nothing about why", () => {
    expect(outlierLines(nine, "UTC")).toEqual([
      {
        column: "heartbeats",
        subject: "s9",
        text: "s9 stands out in heartbeats: 100, 32.0 robust z above the median of 5.",
      },
      {
        column: "credited_s_hackatime",
        subject: "s9",
        text: "s9 stands out in hackatime s: 49m 30s, 32.0 robust z above the median of 2m 00s.",
      },
    ]);
  });

  it("says below for a negative z and writes its size without the sign", () => {
    const low = outliers([spread({ column: "heartbeats", outliers: [{ subject: "s0", value: 1, z: -4.04 }] })]);
    expect(outlierLines(low, "UTC")[0]?.text).toBe(
      "s0 stands out in heartbeats: 1, 4.0 robust z below the median of 5.",
    );
  });

  it("is nothing when no column has an outlier", () => {
    expect(outlierLines(outliers([spread({ column: "heartbeats" })]), "UTC")).toEqual([]);
  });

  it("reads a time column in the zone it is given", () => {
    const late = outliers([
      spread({ column: "first_time", median: E, outliers: [{ subject: "s9", value: E + 86400, z: 9 }] }),
    ]);
    expect(outlierLines(late, "Asia/Kolkata")[0]?.text).toBe(
      "s9 stands out in first time: 2023-11-16 03:43, 9.0 robust z above the median of 2023-11-15 03:43.",
    );
  });
});

describe("untested", () => {
  const mad = "the median absolute deviation is 0";
  const few = "4 subjects have a value, and fewer than 8 say nothing about usual";

  it("groups the columns with no outlier test by the reason, in the order the reasons appear", () => {
    const answer = outliers([
      spread({ column: "heartbeats" }),
      spread({ column: "sessions", mad: 0, note: mad }),
      spread({ column: "first_time", note: few }),
      spread({ column: "active_days", mad: 0, note: mad }),
      spread({ column: "last_time", note: few }),
    ]);
    expect(untested(answer)).toEqual([
      { note: mad, columns: ["sessions", "active_days"] },
      { note: few, columns: ["first_time", "last_time"] },
    ]);
  });

  it("is nothing when every column was tested", () => {
    expect(untested(outliers([spread({ column: "heartbeats" })]))).toEqual([]);
  });
});

describe("flagFindings", () => {
  const flags: CohortFlags = {
    note: "Flags are evidence for a human reviewer, not verdicts.",
    sort: null,
    flags: [
      {
        id: "future_time",
        role: "evidence",
        unit: "heartbeat",
        description: "Heartbeats from the future.",
        caveat: "A clock set ahead.",
        look_next: "Compare `time` with `created_at`.",
        settings: {},
      },
      {
        id: "late_arrival",
        role: "context",
        unit: "session",
        description: "Heartbeats that came late.",
        caveat: "A laptop offline.",
        look_next: "",
        settings: {},
      },
    ],
    columns: [],
    subjects: [
      {
        subject: "a",
        label: "human",
        flags: {
          future_time: { rows: 2, sessions: 1, credited_s: 90 },
          late_arrival: { rows: 0, sessions: 0, credited_s: 0 },
        },
      },
      {
        subject: "b",
        label: null,
        flags: {
          future_time: { rows: 0, sessions: 0, credited_s: 0 },
          late_arrival: { rows: 0, sessions: 0, credited_s: 0 },
        },
      },
      {
        subject: "c",
        label: null,
        flags: {
          future_time: { rows: 1, sessions: 1, credited_s: 0 },
          late_arrival: { rows: 1200, sessions: 3, credited_s: 3725 },
        },
      },
    ],
  };

  it("keeps the flags in the answer's order, each with what else could explain it", () => {
    const found = flagFindings(flags);
    expect(found.map((f) => [f.id, f.caveat])).toEqual([
      ["future_time", "A clock set ahead."],
      ["late_arrival", "A laptop offline."],
    ]);
  });

  it("lists only the subjects that have evidence of a flag, in the answer's order", () => {
    const [future, late] = flagFindings(flags);
    expect(future?.subjects).toEqual([
      { subject: "a", label: "human", evidence: "2 pieces of evidence in 1 session", credited: "1m 30s" },
      { subject: "c", label: null, evidence: "1 piece of evidence in 1 session", credited: "0s" },
    ]);
    expect(late?.subjects).toEqual([
      { subject: "c", label: null, evidence: "1,200 pieces of evidence in 3 sessions", credited: "1h 02m 05s" },
    ]);
  });

  it("is an empty list of subjects for a flag nobody has evidence of, not a missing flag", () => {
    const quiet = { ...flags, subjects: flags.subjects.slice(1, 2) };
    expect(flagFindings(quiet).map((f) => f.subjects)).toEqual([[], []]);
  });

  it("carries each flag's role, unit and where to look next, as plain text", () => {
    const [future, late] = flagFindings(flags);
    expect([future?.role, future?.unit, future?.lookNext]).toEqual(["evidence", "heartbeat", "Compare time with created_at."]);
    expect([late?.role, late?.unit, late?.lookNext]).toEqual(["context", "session", ""]);
  });
});

describe("flagFindingGroups", () => {
  const flag = (id: string, role: "evidence" | "context") => ({
    id,
    role,
    unit: "session" as const,
    description: "",
    caveat: "",
    look_next: "",
    settings: {},
  });
  const findings = (...flags: ReturnType<typeof flag>[]) =>
    flagFindings({ note: "", sort: null, columns: [], subjects: [], flags });

  it("puts the signs of nobody attending first and keeps each group in the answer's order", () => {
    const groups = flagFindingGroups(findings(flag("a", "context"), flag("b", "evidence"), flag("c", "context")));
    expect(groups.map((g) => [g.role, g.title, g.findings.map((f) => f.id)])).toEqual([
      ["evidence", "Signs that nobody was attending", ["b"]],
      ["context", "What produced these heartbeats", ["a", "c"]],
    ]);
  });

  it("leaves out a group that has no flag", () => {
    expect(flagFindingGroups(findings(flag("a", "context"))).map((g) => g.role)).toEqual(["context"]);
    expect(flagFindingGroups([])).toEqual([]);
  });
});
