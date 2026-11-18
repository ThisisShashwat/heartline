import { CustomChart, ScatterChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, TooltipComponent } from "echarts/components";
import { type ECharts, type EChartsCoreOption, init, use } from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

// Only what the timeline draws. The SVG renderer is not here: tests register it themselves, so it
// is not in the bundle.
use([CustomChart, ScatterChart, DataZoomComponent, GridComponent, TooltipComponent, CanvasRenderer]);

export type Range = [start: number, end: number];

export interface ChartProps {
  option: EChartsCoreOption;
  /** The part of the time axis to show, in percent. */
  zoom: Range;
  /** Called when the viewer changes the zoom by dragging, scrolling or the slider. */
  onZoom: (range: Range) => void;
  /** Called with the index into the option's `sessions` series when the viewer clicks a session band. */
  onSelect?: (index: number) => void;
  /** What the chart shows, in words, for anyone who cannot see it. */
  label: string;
  /** Read once, as is `size`. */
  renderer?: "canvas" | "svg";
  /** A fixed size in pixels. Left out, the chart takes the size of its box and follows it. */
  size?: { width: number; height: number };
}

interface ZoomEvent {
  start?: number;
  end?: number;
  batch?: { start?: number; end?: number }[];
}

/** The range in a `datazoom` event, which carries it directly when `dispatchAction` made it and in
 * `batch` when the viewer did. */
export function rangeOf(event: ZoomEvent): Range | null {
  const { start, end } = event.batch?.[0] ?? event;
  return start === undefined || end === undefined ? null : [start, end];
}

/** An ECharts chart in a box. A change of `option` replaces the series and keeps the zoom the viewer
 * is at; a change of `zoom` moves the chart there. */
export function Chart({ option, zoom, onZoom, onSelect, label, renderer = "canvas", size }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const shown = useRef(zoom);
  const report = useRef(onZoom);
  const select = useRef(onSelect);
  shown.current = zoom;
  report.current = onZoom;
  select.current = onSelect;

  useEffect(() => {
    const element = box.current;
    if (element === null) return;
    const made = init(element, undefined, { renderer, ...size });
    chart.current = made;
    made.on("datazoom", (event) => {
      const range = rangeOf(event as ZoomEvent);
      if (range !== null && (range[0] !== shown.current[0] || range[1] !== shown.current[1])) {
        report.current(range);
      }
    });
    made.on("click", { seriesId: "sessions" }, (event) => {
      select.current?.((event as { dataIndex: number }).dataIndex);
    });
    const watcher =
      size === undefined && typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => made.resize())
        : null;
    watcher?.observe(element);
    return () => {
      watcher?.disconnect();
      made.dispose();
      chart.current = null;
    };
    // `renderer` and `size` are read once: a chart made again would be empty, since the effects
    // below run only when their own inputs change. A caller that needs another gives a new `key`.
  }, []);

  useEffect(() => {
    chart.current?.setOption(option, { replaceMerge: ["series"] });
  }, [option]);

  useEffect(() => {
    chart.current?.dispatchAction({ type: "dataZoom", start: zoom[0], end: zoom[1] });
  }, [zoom[0], zoom[1]]);

  return <div ref={box} className="chart" role="img" aria-label={label} />;
}
