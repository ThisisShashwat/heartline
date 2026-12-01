/* The session detail's view models. One session of the synthetic day, 09:00 to 09:07 UTC on
   2023-11-14 (14:30 to 14:37 in Asia/Kolkata, which is UTC+5:30), so a wall time of 420 s:
   Hackatime credits 240 s, which is 240 / 420 = 57.14 percent of it (57%); WakaTime credits all
   420 s (100%). Six heartbeats, all writes. Of its six heartbeats four are Python and two have no
   language: 4/6 = 66.7 percent (67%) and 2/6 = 33.3 percent (33%). */
import { describe, expect, it } from "vitest";
import type { components } from "../api/schema";
import { NINE, session } from "../timeline/testing";
import { featureRows, flagGroups, flagSections, formatNumber, mixText, sessionFacts } from "./model";

type Flags = components["schemas"]["Flags"];
type Share = components["schemas"]["Share"];

const share = (value: string | null, heartbeats: number, of: number): Share => ({
  value,
  heartbeats,
  share: heartbeats / of,
});

const ENGINES = ["hackatime", "wakatime"].map((name) => ({
  name, fidelity: "reference-sql", timeout_s: 120, inside_s: 0, between_s: 0, total_s: 0,
}));

const THE_SESSION = {
  ...session(0, 0, 420),
  heartbeats: 6,
  writes: 6,
  known_writes: 6,
  write_ratio: 1,
  credited_s: { hackatime: 240, wakatime: 420 },
  credit_ratio: { hackatime: 240 / 420, wakatime: 1 },
  projects: [share("demo", 6, 6)],
  languages: [share("Python", 4, 6), share(null, 2, 6)],
};

const facts = (overrides = {}, tz = "UTC") =>
  Object.fromEntries(
    sessionFacts({ ...THE_SESSION, ...overrides }, ENGINES, tz).map((f) => [f.label, f.value]),
  );

describe("formatNumber", () => {
  it("writes a whole number with its thousands separated", () => {
    expect(formatNumber(6)).toBe("6");
    expect(formatNumber(1234567)).toBe("1,234,567");
    expect(formatNumber(0)).toBe("0");
  });

  it("writes anything else to four significant figures and drops the noise", () => {
    expect(formatNumber(4 / 7)).toBe("0.5714");
    expect(formatNumber(289.2)).toBe("289.2");
    expect(formatNumber(12 + 47 / 60)).toBe("12.78");
    expect(formatNumber(0.1 + 0.2)).toBe("0.3");
    expect(formatNumber(Math.sqrt(14580) / 84)).toBe("1.437");
  });

  it("says undefined for a feature with no value, which is not 0", () => {
    expect(formatNumber(null)).toBe("undefined");
  });
});

describe("mixText", () => {
  it("lists the values with their shares, a missing value as (none)", () => {
    expect(mixText(THE_SESSION.languages)).toBe("Python 67%, (none) 33%");
  });

  it("says none for an empty mix", () => {
    expect(mixText([])).toBe("none");
  });

  it("writes five values out and counts the rest", () => {
    const six = ["a", "b", "c", "d", "e", "f"].map((v) => share(v, 1, 6));
    expect(mixText(six)).toBe("a 17%, b 17%, c 17%, d 17%, e 17% and 1 more value");
    expect(mixText([...six, share("g", 1, 7)])).toContain("and 2 more values");
    expect(mixText(six.slice(0, 5))).toBe("a 17%, b 17%, c 17%, d 17%, e 17%");
  });
});

describe("sessionFacts", () => {
  it("has the labels in the order a reader wants them, engines in the answer's order", () => {
    expect(sessionFacts(THE_SESSION, ENGINES, "UTC").map((f) => f.label)).toEqual([
      "Span", "Wall time", "Heartbeats", "Writes", "hackatime credit", "wakatime credit",
      "Projects", "Languages",
    ]);
  });

  it("words the span, wall time, heartbeats and each engine's credit", () => {
    expect(facts()).toMatchObject({
      Span: "2023-11-14 09:00 to 2023-11-14 09:07",
      "Wall time": "7m 00s",
      Heartbeats: "6",
      "hackatime credit": "4m 00s (57% of the wall time)",
      "wakatime credit": "7m 00s (100% of the wall time)",
      Projects: "demo 100%",
      Languages: "Python 67%, (none) 33%",
    });
  });

  it("reads the span in the zone asked for", () => {
    expect(facts({}, "Asia/Kolkata").Span).toBe("2023-11-14 14:30 to 2023-11-14 14:37");
  });

  it("says how many heartbeats the write share is of", () => {
    expect(facts().Writes).toBe("100% of the 6 heartbeats that say");
    expect(facts({ write_ratio: 1 / 3, known_writes: 3 }).Writes).toBe("33% of the 3 heartbeats that say");
    expect(facts({ write_ratio: 1, known_writes: 1 }).Writes).toBe("100% of the 1 heartbeat that say");
  });

  it("does not turn an unknown write share into 0%", () => {
    expect(facts({ write_ratio: null, known_writes: 0 }).Writes).toBe("none of its heartbeats say");
  });

  it("leaves the ratio out for a session of one instant, and an engine it has no credit for", () => {
    const instant = facts({
      start: NINE, end: NINE, wall_s: 0, credited_s: { hackatime: 0 },
      credit_ratio: { hackatime: null },
    });
    expect(instant["hackatime credit"]).toBe("0s");
    expect(instant).not.toHaveProperty("wakatime credit");
  });
});

describe("featureRows", () => {
  it("keeps the order and the definition and formats each value", () => {
    const rows = featureRows([
      { name: "heartbeats", version: 1, dtype: "BIGINT", definition: "The number.", value: 6 },
      { name: "gap_cv", version: 1, dtype: "DOUBLE", definition: "The spread.", value: null },
      { name: "rate_per_min", version: 1, dtype: "DOUBLE", definition: "Per minute.", value: 5 / 7 },
    ]);
    expect(rows).toEqual([
      { name: "heartbeats", value: "6", definition: "The number." },
      { name: "gap_cv", value: "undefined", definition: "The spread." },
      { name: "rate_per_min", value: "0.7143", definition: "Per minute." },
    ]);
  });
});

describe("flagSections", () => {
  const flag = (id: string, count: number, rows: number) => ({
    id,
    role: "evidence" as const,
    unit: "session" as const,
    description: `${id} finds something`,
    caveat: `${id} could be innocent`,
    look_next: `Open the session of ${id}.`,
    settings: {},
    evidence_count: count,
    evidence: Array.from({ length: rows }, (_, n) => ({
      seq: n + 1, start_time: NINE + 30 * n, end_time: NINE + 30 * n, value: 630, detail: `row ${n}`,
    })),
  });
  const answer = (...flags: ReturnType<typeof flag>[]): Flags => ({
    subject: "demo",
    note: "Flags are evidence for a human reviewer, not verdicts.",
    scope: "all",
    window: null,
    evidence_span: [NINE, NINE + 420],
    session_threshold_s: 900,
    flags,
  });

  it("lists a flag with no evidence, and says so", () => {
    const [none] = flagSections(answer(flag("future_time", 0, 0)), "UTC");
    expect(none).toMatchObject({ id: "future_time", summary: "No evidence in this session", rows: [], hidden: null });
  });

  it("keeps each flag's description and the innocent explanation beside its evidence", () => {
    const [one] = flagSections(answer(flag("future_time", 1, 1)), "UTC");
    expect(one).toEqual({
      id: "future_time",
      role: "evidence",
      unit: "session",
      description: "future_time finds something",
      caveat: "future_time could be innocent",
      lookNext: "Open the session of future_time.",
      summary: "1 evidence row",
      evidenceCount: 1,
      rows: [{ time: "2023-11-14 09:00", value: "630", detail: "row 0" }],
      hidden: null,
    });
  });

  it("shows the sentence about where to look as plain text, without the registry's backticks", () => {
    const withTicks = { ...flag("a", 0, 0), look_next: "Compare `time` with `created_at`." };
    expect(flagSections(answer(withTicks), "UTC")[0]?.lookNext).toBe("Compare time with created_at.");
  });

  it("reads the evidence times in the zone asked for", () => {
    const [one] = flagSections(answer(flag("future_time", 1, 1)), "Asia/Kolkata");
    expect(one?.rows[0]?.time).toBe("2023-11-14 14:30");
  });

  it("counts what the limit left out", () => {
    const [many, almost] = flagSections(answer(flag("a", 25, 20), flag("b", 21, 20)), "UTC");
    expect(many).toMatchObject({ summary: "25 evidence rows", hidden: "5 more rows not shown" });
    expect(almost).toMatchObject({ summary: "21 evidence rows", hidden: "1 more row not shown" });
  });

  it("keeps the flags in the order the answer has them", () => {
    const ids = flagSections(answer(flag("b", 0, 0), flag("a", 0, 0)), "UTC").map((s) => s.id);
    expect(ids).toEqual(["b", "a"]);
  });
});

describe("flagGroups", () => {
  const flag = (id: string, role: "evidence" | "context", count: number) => ({
    id,
    role,
    unit: "session" as const,
    description: "",
    caveat: "",
    look_next: "",
    settings: {},
    evidence_count: count,
    evidence: [],
  });
  const answer = (...flags: ReturnType<typeof flag>[]): Flags => ({
    subject: "demo",
    note: "",
    scope: "all",
    window: null,
    evidence_span: null,
    session_threshold_s: 900,
    flags,
  });

  it("puts the signs of nobody attending before what produced the heartbeats, each in the answer's order", () => {
    const groups = flagGroups(answer(flag("a", "context", 0), flag("b", "evidence", 0), flag("c", "context", 0)), "UTC");
    expect(groups.map((g) => [g.role, g.flags.map((f) => f.id)])).toEqual([
      ["evidence", ["b"]],
      ["context", ["a", "c"]],
    ]);
  });

  it("counts the flags of a group that have evidence in the session", () => {
    const [group] = flagGroups(answer(flag("a", "evidence", 3), flag("b", "evidence", 0), flag("c", "evidence", 1)), "UTC");
    expect([group?.withEvidence, group?.flags.length]).toEqual([2, 3]);
  });

  it("leaves out a group with no flag in it", () => {
    expect(flagGroups(answer(flag("a", "context", 0)), "UTC").map((g) => g.role)).toEqual(["context"]);
    expect(flagGroups(answer(), "UTC")).toEqual([]);
  });
});
