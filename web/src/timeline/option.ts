import type { CustomSeriesRenderItem, EChartsCoreOption } from "echarts";
import { graphic } from "echarts/core";
import type { components } from "../api/schema";
import {
  type Gap,
  type Span,
  type View,
  bucketOpacity,
  describeBucket,
  describeGap,
  describeSession,
  fullestBucket,
} from "./model";
import type { Theme } from "./theme";

type SessionMetrics = components["schemas"]["SessionMetrics"];

/** Everything the chart draws, in the API's units (epoch seconds). */
export interface ChartData {
  span: Span;
  view: View;
  /** Empty when the view is time buckets, which have no single heartbeats to measure gaps between. */
  gaps: Gap[];
  sessions: SessionMetrics[];
  engine: string;
  timeoutS: number;
  tz: string;
  /** The index into `sessions` of the session the viewer chose, outlined; null for none. */
  selected: number | null;
}

/** The two lanes on the value axis, which is hidden: sessions above, heartbeats below. */
const AXIS_MAX = 2.05;
const SESSION_LANE: [number, number] = [1.1, 2];
const BEAT_LANE: [number, number] = [0.05, 0.95];
const BEAT_MIDDLE = 0.5;
/** Pixels, so that a heartbeat is a thin tick whatever the zoom. */
const TICK = [1, 44];
/** Pixels: the outline of the session the viewer chose. */
const SELECTED_OUTLINE = 2;

const ms = (seconds: number) => seconds * 1000;

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

const tooltipHtml = (lines: string[]) => lines.map(escapeHtml).join("<br/>");

interface Plot {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface RectStyle {
  fill: string;
  opacity?: number;
  stroke?: string;
  lineWidth?: number;
}

/** A rectangle from the item's first time to its second across a lane, at least a pixel wide so a
 * short session or gap is still there, and clipped to the plot. `style` gives its fill, and may
 * give an outline, from the item's value and its index in the series. */
function laneRects(
  lane: [number, number],
  style: (value: (dimension: number) => number, index: number) => RectStyle,
): CustomSeriesRenderItem {
  return (params, api) => {
    const value = (dimension: number) => api.value(dimension) as number;
    const [left, top] = api.coord([value(0), lane[1]]) as [number, number];
    const [right, bottom] = api.coord([value(1), lane[0]]) as [number, number];
    const plot = params.coordSys as unknown as Plot;
    const rect = graphic.clipRectByRect(
      { x: left, y: top, width: Math.max(right - left, 1), height: bottom - top },
      { x: plot.x, y: plot.y, width: plot.width, height: plot.height },
    );
    return rect && { type: "rect", shape: rect, style: style(value, params.dataIndex) };
  };
}

function lanes(data: ChartData, theme: Theme) {
  const sessions = {
    id: "sessions",
    name: "Sessions",
    type: "custom",
    z: 1,
    data: data.sessions.map((s) => [ms(s.start), ms(s.end)]),
    renderItem: laneRects(SESSION_LANE, (_, index) =>
      index === data.selected
        ? { fill: theme.track, stroke: theme.series1, lineWidth: SELECTED_OUTLINE }
        : { fill: theme.track },
    ),
    tooltip: {
      formatter: (p: { dataIndex: number }) => {
        const session = data.sessions[p.dataIndex];
        return session ? tooltipHtml(describeSession(session, data.engine, data.tz)) : "";
      },
    },
  };
  if (data.view.kind === "buckets") {
    const { buckets } = data.view;
    const most = fullestBucket(buckets);
    return [
      sessions,
      {
        id: "beats",
        name: "Heartbeats",
        type: "custom",
        z: 2,
        data: buckets.map((b) => [ms(b.start), ms(b.end), b.heartbeats]),
        renderItem: laneRects(BEAT_LANE, (value) => ({
          fill: theme.series1,
          opacity: bucketOpacity(value(2), most),
        })),
        tooltip: {
          formatter: (p: { dataIndex: number }) => {
            const bucket = buckets[p.dataIndex];
            return bucket ? tooltipHtml(describeBucket(bucket, data.tz)) : "";
          },
        },
      },
    ];
  }
  return [
    sessions,
    {
      id: "gaps",
      name: "Gaps",
      type: "custom",
      z: 2,
      data: data.gaps.map((g) => [ms(g.from), ms(g.to)]),
      renderItem: laneRects(BEAT_LANE, () => ({ fill: theme.series2 })),
      tooltip: {
        formatter: (p: { dataIndex: number }) => {
          const gap = data.gaps[p.dataIndex];
          return gap ? tooltipHtml(describeGap(gap, data.engine, data.timeoutS, data.tz)) : "";
        },
      },
    },
    {
      // One path for all of them, and no hover: a tick a pixel wide is not a target, the gaps and
      // sessions are.
      id: "beats",
      name: "Heartbeats",
      type: "scatter",
      z: 3,
      large: true,
      largeThreshold: 200,
      silent: true,
      symbol: "rect",
      symbolSize: TICK,
      itemStyle: { color: theme.series1 },
      data: data.view.points.map((p) => [ms(p.time), BEAT_MIDDLE]),
    },
  ];
}

/** The ECharts option for the timeline. The zoom range is left out on purpose: a `setOption` that
 * leaves `start` and `end` out keeps whatever range the viewer has zoomed to, so new data for the
 * window does not snap the zoom back. */
export function timelineOption(data: ChartData, theme: Theme): EChartsCoreOption {
  return {
    animation: false,
    grid: { left: 8, right: 8, top: 8, bottom: 62 },
    xAxis: {
      type: "time",
      min: ms(data.span.first),
      max: ms(data.span.last),
      axisLine: { lineStyle: { color: theme.baseline } },
      axisTick: { lineStyle: { color: theme.baseline } },
      axisLabel: { color: theme.muted },
      splitLine: { show: true, lineStyle: { color: theme.grid } },
    },
    yAxis: { type: "value", min: 0, max: AXIS_MAX, show: false },
    dataZoom: [
      { type: "inside", filterMode: "none" },
      {
        type: "slider",
        filterMode: "none",
        height: 22,
        bottom: 6,
        showDataShadow: false,
        backgroundColor: "transparent",
        borderColor: theme.baseline,
        fillerColor: theme.track,
        handleStyle: { color: theme.series1, borderColor: theme.surface },
        moveHandleStyle: { color: theme.series1 },
        textStyle: { color: theme.muted },
      },
    ],
    tooltip: {
      trigger: "item",
      confine: true,
      backgroundColor: theme.surface,
      borderColor: theme.baseline,
      textStyle: { color: theme.text, fontSize: 12 },
    },
    series: lanes(data, theme),
  };
}
