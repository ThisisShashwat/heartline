import type { components } from "../api/schema";
import { formatCount, formatDuration, formatInstant } from "../format";

type RunsValidation = components["schemas"]["RunsValidation"];
type RunValidation = components["schemas"]["RunValidation"];
type SideCredit = components["schemas"]["SideCredit"];

export const NO_LABEL = "(none)";

/** How far apart in time a predicted and an observed heartbeat may be to pair, in seconds. These
 * are the three the backlog (T034b) wants the precision and recall at. */
export const TOLERANCES = [10, 30, 60] as const;
export const DEFAULT_TOLERANCE = 60;

const HACKATIME = "hackatime";

/** A share as a whole percent, and "n/a" for one the API says it cannot give (null: an empty side). */
export function percentText(share: number | null): string {
  return share === null ? "n/a" : `${Math.round(share * 100)}%`;
}

/** The engine whose credit is shown: Hackatime when the answer has it, else the first it has. */
export function engineOf(runs: RunsValidation): string | null {
  const names = runs.runs.flatMap((run) => Object.keys(run.observed));
  return names.includes(HACKATIME) ? HACKATIME : (names[0] ?? null);
}

/** `capped 43m 00s, joined 1m 00s`: what an engine did not credit, by cause, most seconds first.
 * Nothing lost is said so. */
export function lostText(lost: Readonly<Record<string, number>>): string {
  const causes = Object.entries(lost)
    .filter(([, seconds]) => seconds > 0)
    .sort(([, a], [, b]) => b - a)
    .map(([cause, seconds]) => `${cause} ${formatDuration(seconds)}`);
  return causes.length === 0 ? "nothing lost" : causes.join(", ");
}

function sideText(side: SideCredit | undefined): { credited: string; lost: string } {
  if (side === undefined) return { credited: "-", lost: "-" };
  return { credited: formatDuration(side.credited_s), lost: lostText(side.lost_s) };
}

export interface RunRow {
  runId: string;
  label: string;
  status: string;
  /** The window the run owns in `tz`; a run with no end event owns the time to the next one. */
  window: string;
  observed: string;
  predicted: string;
  matched: string;
  precision: string;
  recall: string;
  observedCredit: string;
  observedLost: string;
  predictedCredit: string;
  predictedLost: string;
}

/** One row per run, in the answer's order: how many heartbeats each side has in its window, how
 * many pair up, the precision and recall, and what `engine` credits each side. */
export function runRows(runs: RunsValidation, engine: string | null, tz: string): RunRow[] {
  return runs.runs.map((run) => {
    const end = run.window_end === null ? "the next run" : formatInstant(run.window_end, tz);
    const observed = sideText(engine === null ? undefined : run.observed[engine]);
    const predicted = sideText(engine === null ? undefined : run.predicted[engine]);
    return {
      runId: run.run_id,
      label: run.label ?? NO_LABEL,
      status: run.end_source === "transcript" ? `${run.status} (end from its transcript)` : run.status,
      window: `${formatInstant(run.start, tz)} to ${end}`,
      observed: formatCount(run.matching.observed),
      predicted: formatCount(run.matching.predicted),
      matched: formatCount(run.matching.matched),
      precision: percentText(run.matching.precision),
      recall: percentText(run.matching.recall),
      observedCredit: observed.credited,
      observedLost: observed.lost,
      predictedCredit: predicted.credited,
      predictedLost: predicted.lost,
    };
  });
}

export interface KeyRow {
  runId: string;
  /** The run's own session id, or why there is none. */
  sessionId: string;
  window: string;
  same: string;
  other: string;
  none: string;
  unattributed: string;
  holds: string;
}

/** What the key `ai_session` says of each run: how many of its window's heartbeats carry the run's
 * session id, another one or none, and whether the key holds. A run with no end event has no
 * session id to compare with, and a window where no heartbeat has any `ai_session` is no evidence
 * either way, which is not the same as the key failing. */
export function keyRows(runs: RunsValidation): KeyRow[] {
  return runs.runs.map((run) => {
    const key = run.session;
    if (key === null) {
      const none = "-";
      return {
        runId: run.run_id,
        sessionId: "none: the run has no end event",
        window: none,
        same: none,
        other: none,
        none,
        unattributed: none,
        holds: "cannot be checked",
      };
    }
    return {
      runId: run.run_id,
      sessionId: key.session_id,
      window: formatCount(key.window),
      same: formatCount(key.same),
      other: formatCount(key.other),
      none: formatCount(key.none),
      unattributed: percentText(key.unattributed_share),
      holds: holdsText(key.holds),
    };
  });
}

function holdsText(holds: boolean | null): string {
  if (holds === null) return "no evidence either way: no heartbeat has an ai_session";
  return holds ? "holds" : "does not hold";
}

export interface LabelTotal {
  label: string;
  runs: string;
  observed: string;
  predicted: string;
}

const creditOf = (side: Record<string, SideCredit>, engine: string | null) =>
  engine === null ? 0 : (side[engine]?.credited_s ?? 0);

/** The runs by label, in the order the labels first appear: how many runs each has and the time
 * `engine` credits in their windows, observed and predicted. This is what the dataset holds. */
export function labelTotals(runs: RunsValidation, engine: string | null): LabelTotal[] {
  const totals = new Map<string, { runs: number; observed: number; predicted: number }>();
  for (const run of runs.runs as RunValidation[]) {
    const label = run.label ?? NO_LABEL;
    const total = totals.get(label) ?? { runs: 0, observed: 0, predicted: 0 };
    total.runs += 1;
    total.observed += creditOf(run.observed, engine);
    total.predicted += creditOf(run.predicted, engine);
    totals.set(label, total);
  }
  return [...totals].map(([label, t]) => ({
    label,
    runs: formatCount(t.runs),
    observed: formatDuration(t.observed),
    predicted: formatDuration(t.predicted),
  }));
}
