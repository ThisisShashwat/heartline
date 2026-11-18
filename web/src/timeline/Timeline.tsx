import { useEffect, useMemo, useState } from "react";
import type { Api } from "../api/client";
import { unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { Async } from "../Async";
import { useLoad, useRefresh } from "../useLoad";
import { Chart, type ChartProps, type Range } from "./Chart";
import {
  POINT_LIMIT,
  type Span,
  axisSpan,
  engineUsed,
  legendItems,
  longGaps,
  sessionRows,
  viewOf,
  viewSummary,
  windowQuery,
  zoomRange,
} from "./model";
import { type ChartData, timelineOption } from "./option";
import { useTheme } from "./useTheme";

type Sessions = components["schemas"]["Sessions"];

/** Sessions in the table view: a table of thousands is no better than none. */
const TABLE_ROWS = 100;
const WHOLE: Range = [0, 100];

export interface TimelineProps {
  api: Api;
  subject: string;
  /** The subject's first and last heartbeat, epoch seconds: the ends of the time axis. */
  first: number;
  last: number;
  tz: string;
  engine: string;
  onEngine: (engine: string) => void;
  /** Milliseconds the viewer's zoom must rest before the window is asked for. */
  settleMs?: number;
  /** How the chart is made. A test draws an SVG chart of a fixed size. */
  chart?: Pick<ChartProps, "renderer" | "size">;
}

/** Sessions, heartbeats and the gaps an engine would not credit in full, on one zoomable time axis.
 * The zoom decides which window of heartbeats is asked for: all of them when the window holds few
 * enough, time buckets otherwise. */
export function Timeline({ api, subject, first, last, ...rest }: TimelineProps) {
  const sessions = useLoad(
    () => unwrap(api.GET("/api/sessions", { params: { query: { subject } } })),
    [api, subject],
  );
  const span = useMemo(() => axisSpan(first, last), [first, last]);
  return (
    <section aria-labelledby="timeline-title">
      <h2 id="timeline-title">Timeline</h2>
      <Async state={sessions}>
        {(answer) => <Body api={api} subject={subject} span={span} sessions={answer} {...rest} />}
      </Async>
    </section>
  );
}

/** The range, once it has stopped changing for `ms`. */
function useSettled(range: Range, ms: number): Range {
  const [settled, setSettled] = useState(range);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(range), ms);
    return () => clearTimeout(timer);
  }, [range[0], range[1], ms]);
  return settled;
}

interface BodyProps extends Omit<TimelineProps, "first" | "last" | "settleMs"> {
  span: Span;
  sessions: Sessions;
  settleMs?: number;
}

function Body({ api, subject, span, sessions, tz, engine, onEngine, settleMs = 250, chart }: BodyProps) {
  const [zoom, setZoom] = useState<Range>(WHOLE);
  const settled = useSettled(zoom, settleMs);
  const visible = windowQuery(span, settled[0], settled[1]);
  const beats = useRefresh(
    () =>
      unwrap(
        api.GET("/api/heartbeats", { params: { query: { subject, limit: POINT_LIMIT, ...visible } } }),
      ),
    [api, subject, visible.since, visible.until],
  );
  const theme = useTheme();
  const used = engineUsed(sessions.engines, engine);

  const data = useMemo<ChartData | null>(() => {
    if (beats.data === null || used === null) return null;
    const view = viewOf(beats.data);
    const gaps = view.kind === "points" ? longGaps(view.points, used.timeout_s) : [];
    return { span, view, gaps, sessions: sessions.sessions, engine: used.name, timeoutS: used.timeout_s, tz };
  }, [beats.data, used, span, sessions, tz]);
  const option = useMemo(() => (data === null ? null : timelineOption(data, theme)), [data, theme]);

  if (used === null) return <p className="muted">The server named no engine to draw gaps for.</p>;
  const summary = data === null ? "Loading…" : viewSummary(data.view, data.gaps, used.name);
  return (
    <>
      <div className="controls">
        <fieldset className="toggle">
          <legend>Engine</legend>
          {sessions.engines.map((e) => (
            <label key={e.name}>
              <input
                type="radio"
                name="timeline-engine"
                value={e.name}
                checked={e.name === used.name}
                onChange={() => onEngine(e.name)}
              />{" "}
              {e.name}
            </label>
          ))}
        </fieldset>
        <div role="group" aria-label="Zoom">
          <button type="button" onClick={() => setZoom((z) => zoomRange(z[0], z[1], 0.5))}>
            Zoom in
          </button>{" "}
          <button type="button" onClick={() => setZoom((z) => zoomRange(z[0], z[1], 2))}>
            Zoom out
          </button>{" "}
          <button type="button" onClick={() => setZoom(WHOLE)}>
            Show everything
          </button>
        </div>
      </div>
      <p className="muted" aria-live="polite">
        {beats.pending && data !== null ? `Loading… ${summary}` : summary}
      </p>
      {beats.error !== null && <p role="alert">{beats.error}</p>}
      {option !== null && data !== null && (
        <div className={beats.pending ? "chart-box refreshing" : "chart-box"}>
          <Chart
            {...chart}
            option={option}
            zoom={zoom}
            onZoom={setZoom}
            label={`Timeline. Sessions in the top row, heartbeats in the bottom row. ${summary}`}
          />
        </div>
      )}
      {data !== null && <Legend data={data} used={used} thresholdS={sessions.threshold_s} />}
      <SessionTable sessions={sessions} engine={used.name} tz={tz} />
    </>
  );
}

function Legend({
  data,
  used,
  thresholdS,
}: {
  data: ChartData;
  used: NonNullable<ReturnType<typeof engineUsed>>;
  thresholdS: number;
}) {
  return (
    <ul className="legend">
      {legendItems(data.view, used, thresholdS).map((item) => (
        <li key={item.text}>
          {item.mark !== "none" && <span className={`swatch ${item.mark}`} aria-hidden="true" />}
          {item.text}
        </li>
      ))}
    </ul>
  );
}

function SessionTable({ sessions, engine, tz }: { sessions: Sessions; engine: string; tz: string }) {
  const { rows, hidden } = sessionRows(sessions.sessions, engine, tz, TABLE_ROWS);
  return (
    <details>
      <summary>Table view of the sessions</summary>
      <table>
        <thead>
          <tr>
            <th>Session</th>
            <th>Start ({tz})</th>
            <th>End ({tz})</th>
            <th className="num">Wall time</th>
            <th className="num">Heartbeats</th>
            <th className="num">{engine} credit</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.session}>
              <th scope="row">{row.session}</th>
              <td>{row.start}</td>
              <td>{row.end}</td>
              <td className="num">{row.wall}</td>
              <td className="num">{row.heartbeats}</td>
              <td className="num">{row.credit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {hidden > 0 && <p className="muted">{hidden.toLocaleString("en-US")} more sessions are not listed.</p>}
    </details>
  );
}
