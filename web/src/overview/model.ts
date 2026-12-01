import type { components } from "../api/schema";
import { formatCount, formatDay, formatDuration, formatHours, formatInstant } from "../format";

type Durations = components["schemas"]["Durations"];
type EngineDurations = components["schemas"]["EngineDurations"];
type Subject = components["schemas"]["Subject"];
type Summary = components["schemas"]["Summary"];

export const NONE_LABEL = "(none)";

export interface EngineRow {
  engine: string;
  fidelity: string;
  description: string;
  timeout: string;
  heartbeats: string;
  credited: string;
  hours: string;
  /** What a server reports for the credit: whole seconds. */
  server: string;
  lost: string;
}

export interface DayBar {
  day: string;
  label: string;
  seconds: number;
  credited: string;
  heartbeats: string;
  /** Of the tallest day shown, from 0 to 1. */
  height: number;
}

export interface BreakdownRow {
  label: string;
  seconds: number;
  credited: string;
  heartbeats: string;
  /** Of the most credited row, from 0 to 1. */
  width: number;
}

export function engineRows(durations: Durations): EngineRow[] {
  return durations.engines.map((e) => ({
    engine: e.engine,
    fidelity: e.fidelity,
    description: e.description,
    timeout: formatDuration(e.timeout_s),
    heartbeats: formatCount(e.total.heartbeats),
    credited: formatDuration(e.total.credited_s),
    hours: formatHours(e.total.credited_s),
    server: formatCount(e.total.server_s),
    lost: formatDuration(e.total.lost_s),
  }));
}

/** The engine's name if the answer has it, else the first engine, else null. */
export function pickEngine(durations: Durations, name: string): EngineDurations | null {
  return durations.engines.find((e) => e.engine === name) ?? durations.engines[0] ?? null;
}

/** One bar per calendar day from the first day with credit to the last, in date order, with the
 * days between that have none as bars of height 0: a quiet day is a fact, not a missing bar.
 * `groups` is the engine's answer for `group_by=day`, whose `day` is already in the API's zone. */
export function dailyBars(engine: EngineDurations): DayBar[] {
  const seconds = new Map<string, { credited: number; heartbeats: number }>();
  for (const g of engine.groups) {
    const day = g.group["day"];
    if (day != null) seconds.set(day, { credited: g.credited_s, heartbeats: g.heartbeats });
  }
  const days = [...seconds.keys()].sort();
  const first = days[0];
  const last = days[days.length - 1];
  if (first === undefined || last === undefined) return [];
  const tallest = Math.max(...[...seconds.values()].map((v) => v.credited));
  return daysBetween(first, last).map((day) => {
    const found = seconds.get(day) ?? { credited: 0, heartbeats: 0 };
    return {
      day,
      label: formatDay(day),
      seconds: found.credited,
      credited: formatDuration(found.credited),
      heartbeats: formatCount(found.heartbeats),
      height: tallest > 0 ? found.credited / tallest : 0,
    };
  });
}

/** The day with the most credit, the earliest of any tied, or null for no days. */
export function tallestDay(bars: DayBar[]): DayBar | null {
  let best: DayBar | null = null;
  for (const bar of bars) if (best === null || bar.seconds > best.seconds) best = bar;
  return best;
}

/** The day the keyboard moves to from day `at` of `count` for `key` (an arrow, Home or End): it stops
 * at the first and the last day, and is null for any other key, which is left to the page. */
export function dayAfterKey(key: string, at: number, count: number): number | null {
  const to: Record<string, number> = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: count - 1 };
  const wanted = to[key];
  return wanted === undefined ? null : Math.max(0, Math.min(count - 1, wanted));
}

/** Every ISO date from `first` to `last`, both included. */
export function daysBetween(first: string, last: string): string[] {
  const days: string[] = [];
  const end = Date.parse(`${last}T00:00:00Z`);
  for (let t = Date.parse(`${first}T00:00:00Z`); t <= end; t += 86_400_000) {
    days.push(new Date(t).toISOString().slice(0, 10));
  }
  return days;
}

/** The engine's groups for `group_by=<column>` as rows, most credited first as the API sends
 * them. A heartbeat with no value in the column is a group of its own, shown as `(none)`. The rows
 * need not add up to the engine's total (its `grouping` sentence says why). */
export function breakdownRows(engine: EngineDurations, column: string): BreakdownRow[] {
  const largest = Math.max(0, ...engine.groups.map((g) => g.credited_s));
  return engine.groups.map((g) => ({
    label: g.group[column] ?? NONE_LABEL,
    seconds: g.credited_s,
    credited: formatDuration(g.credited_s),
    heartbeats: formatCount(g.heartbeats),
    width: largest > 0 ? g.credited_s / largest : 0,
  }));
}

export interface Fact {
  label: string;
  value: string;
}

/** What `/api/summary` knows about a subject, as label and value pairs. The first and last
 * heartbeat are read in `tz`, and are a dash when the subject has none. */
export function summaryFacts(summary: Summary, tz: string): Fact[] {
  const instant = (t: number | null) => (t === null ? "-" : formatInstant(t, tz));
  return [
    { label: "Heartbeats", value: formatCount(summary.heartbeats) },
    { label: `First (${tz})`, value: instant(summary.first) },
    { label: `Last (${tz})`, value: instant(summary.last) },
    { label: "Imports", value: formatCount(summary.imports) },
    { label: "Rows rejected", value: formatCount(summary.rejects) },
  ];
}

/** Keep the chosen subject while it is still stored, else the first one, else none. */
export function chooseSubject(subjects: Subject[], current: string | null): string | null {
  if (current !== null && subjects.some((s) => s.subject === current)) return current;
  return subjects[0]?.subject ?? null;
}
