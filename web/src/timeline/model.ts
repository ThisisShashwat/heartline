import type { components } from "../api/schema";
import { formatCount, formatDuration, formatInstant } from "../format";

type Point = components["schemas"]["HeartbeatPoint"];
type Bucket = components["schemas"]["HeartbeatBucket"];
type HeartbeatWindow = components["schemas"]["HeartbeatWindow"];
type SessionMetrics = components["schemas"]["SessionMetrics"];
type EngineUsed = components["schemas"]["EngineUsed"];

/** How many heartbeats `/api/heartbeats` may send one by one for the window on screen. Past it the
 * answer is time buckets, which is also what keeps a 100,000 heartbeat window cheap to draw. */
export const POINT_LIMIT = 5_000;

/** The name of the chart, and the start of its table's: a reader who meets one knows the other. */
export const TIMELINE_LABEL = "Timeline of sessions and heartbeats";

/** A heartbeat the timeline needs: its time in epoch seconds. */
export interface Beat {
  time: number;
}

/** What the window on screen holds: every heartbeat, or too many for that and so time buckets. */
export type View =
  | { kind: "points"; points: Point[] }
  | { kind: "buckets"; width_s: number; buckets: Bucket[] };

export function viewOf(window: HeartbeatWindow): View {
  if (window.bucket_s === null) return { kind: "points", points: window.points };
  return { kind: "buckets", width_s: window.bucket_s, buckets: window.buckets };
}

/** The time axis in epoch seconds. */
export interface Span {
  first: number;
  last: number;
}

/** The axis for heartbeats from `first` to `last`: padded by 1 percent of the span on each side,
 * and by at least 30 s, so the end heartbeats are not on the edge and one instant has a width. */
export function axisSpan(first: number, last: number): Span {
  const pad = Math.max((last - first) * 0.01, 30);
  return { first: first - pad, last: last + pad };
}

/** The `since` and `until` of a request for the part of the axis from `start` to `end` percent.
 * A side at the edge is left out, because the API's window is `[since, until)` and a heartbeat at
 * the very end of the axis would be dropped by an `until` equal to it. */
export function windowQuery(span: Span, start: number, end: number): { since?: number; until?: number } {
  const at = (percent: number) => span.first + ((span.last - span.first) * percent) / 100;
  const query: { since?: number; until?: number } = {};
  if (start > 0) query.since = at(start);
  if (end < 100) query.until = at(end);
  return query;
}

/** The percents from `start` to `end` made `factor` times as wide around their middle, kept
 * inside 0 to 100 by sliding the range and not by narrowing it. A factor of 1 or more shows
 * everything once it reaches the whole axis. */
export function zoomRange(start: number, end: number, factor: number): [number, number] {
  const width = Math.min((end - start) * factor, 100);
  const middle = (start + end) / 2;
  const from = Math.min(Math.max(middle - width / 2, 0), 100 - width);
  return [from, from + width];
}

/** A pause between two consecutive heartbeats, in epoch seconds. */
export interface Gap {
  from: number;
  to: number;
  seconds: number;
}

/** The gaps between consecutive heartbeats that are longer than `timeoutS` and at most `withinS`,
 * in time order. A gap longer than the timeout is the one test the three engines share: it is where
 * an engine credits less than the whole of it (Hackatime the timeout, WakaTime and Wakapi nothing).
 * `withinS` is the session threshold: a longer gap ends a session, so it lies between two sessions
 * and is not a gap inside one (T050c: on a subject of weeks every night is such a gap, and drawing
 * them made the lane a wall of orange). A gap of exactly the timeout is not listed, which is right
 * for Hackatime and WakaTime's assumed boundary and not for Wakapi, whose boundary is strict; one of
 * exactly `withinS` is listed, since a session holds it. `beats` must be in time order, as the API
 * sends them. */
export function longGaps(beats: readonly Beat[], timeoutS: number, withinS = Number.POSITIVE_INFINITY): Gap[] {
  const gaps: Gap[] = [];
  let previous: Beat | undefined;
  for (const beat of beats) {
    if (previous !== undefined) {
      const seconds = beat.time - previous.time;
      if (seconds > timeoutS && seconds <= withinS) gaps.push({ from: previous.time, to: beat.time, seconds });
    }
    previous = beat;
  }
  return gaps;
}

/** How dark a bucket is drawn, from 0.25 for the emptiest to 1 for the fullest, so that darker
 * means more heartbeats and no bucket vanishes. */
export function bucketOpacity(heartbeats: number, most: number): number {
  return most > 0 ? 0.25 + (0.75 * heartbeats) / most : 1;
}

/** The most heartbeats in any one bucket, 0 for no buckets. */
export function fullestBucket(buckets: readonly Bucket[]): number {
  return Math.max(0, ...buckets.map((b) => b.heartbeats));
}

const range = (from: number, to: number, tz: string) =>
  `${formatInstant(from, tz)} to ${formatInstant(to, tz)}`;

/** The lines of a session's tooltip: its span, wall time, heartbeats and what `engine` credits. */
export function describeSession(session: SessionMetrics, engine: string, tz: string): string[] {
  const credited = session.credited_s[engine];
  const ratio = session.credit_ratio[engine];
  const credit =
    credited === undefined
      ? `${engine} has no credit for it`
      : `${engine} credits ${formatDuration(credited)}` +
        (ratio == null ? "" : ` (${Math.round(ratio * 100)}% of the wall time)`);
  return [
    `Session ${session.session}`,
    range(session.start, session.end, tz),
    `${formatDuration(session.wall_s)} of wall time, ${formatCount(session.heartbeats)} heartbeats`,
    credit,
  ];
}

/** The lines of a gap's tooltip. */
export function describeGap(gap: Gap, engine: string, timeoutS: number, tz: string): string[] {
  return [
    `Gap of ${formatDuration(gap.seconds)}`,
    range(gap.from, gap.to, tz),
    `longer than ${engine}'s timeout of ${formatDuration(timeoutS)}`,
  ];
}

/** The lines of a time bucket's tooltip. */
export function describeBucket(bucket: Bucket, tz: string): string[] {
  return [
    range(bucket.start, bucket.end, tz),
    `${formatCount(bucket.heartbeats)} heartbeats, ${formatCount(bucket.ai_coding)} ai coding, ${formatCount(bucket.writes)} writes`,
  ];
}

/** One line saying what the window on screen holds and how it is drawn. */
export function viewSummary(view: View, gaps: readonly Gap[], engine: string): string {
  if (view.kind === "buckets") {
    const total = view.buckets.reduce((sum, b) => sum + b.heartbeats, 0);
    return (
      `${formatCount(total)} heartbeats in view, drawn as ${formatCount(view.buckets.length)} time ` +
      `buckets of ${formatDuration(view.width_s)}. Zoom in to see each heartbeat and the gaps.`
    );
  }
  const plural = (n: number, noun: string) => `${formatCount(n)} ${noun}${n === 1 ? "" : "s"}`;
  return (
    `${plural(view.points.length, "heartbeat")} in view, each drawn. ` +
    `${plural(gaps.length, "gap")} inside a session longer than ${engine}'s timeout.`
  );
}

/** The engine named, else the first the answer has, else null. */
export function engineUsed(engines: readonly EngineUsed[], name: string): EngineUsed | null {
  return engines.find((e) => e.name === name) ?? engines[0] ?? null;
}

export interface LegendItem {
  /** The swatch drawn beside the text; `none` is a note with no mark of its own. */
  mark: "session" | "beat" | "gap" | "none";
  text: string;
}

/** What each mark on the chart means, in words, so that no meaning rests on colour alone. */
export function legendItems(view: View, engine: EngineUsed, thresholdS: number): LegendItem[] {
  const session = {
    mark: "session" as const,
    text: `Session: heartbeats with no gap over ${formatDuration(thresholdS)}`,
  };
  if (view.kind === "buckets") {
    return [
      session,
      { mark: "beat", text: "Heartbeats in a time bucket: darker is more" },
      {
        mark: "none",
        text: `Gaps are drawn once the window holds ${formatCount(POINT_LIMIT)} heartbeats or fewer. Zoom in.`,
      },
    ];
  }
  return [
    session,
    { mark: "beat", text: "Heartbeat" },
    {
      mark: "gap",
      text: `Gap inside a session, longer than ${engine.name}'s timeout of ${formatDuration(engine.timeout_s)}`,
    },
  ];
}

export interface SessionRow {
  session: string;
  start: string;
  end: string;
  wall: string;
  heartbeats: string;
  credit: string;
}

/** The first `limit` sessions as table rows, and how many more there are. The table is the
 * chart's twin for anyone who cannot see it, so a huge list is cut and says so. */
export function sessionRows(
  sessions: readonly SessionMetrics[],
  engine: string,
  tz: string,
  limit: number,
): { rows: SessionRow[]; hidden: number } {
  const rows = sessions.slice(0, limit).map((s) => {
    const credited = s.credited_s[engine];
    return {
      session: String(s.session),
      start: formatInstant(s.start, tz),
      end: formatInstant(s.end, tz),
      wall: formatDuration(s.wall_s),
      heartbeats: formatCount(s.heartbeats),
      credit: credited === undefined ? "-" : formatDuration(credited),
    };
  });
  return { rows, hidden: Math.max(0, sessions.length - limit) };
}
