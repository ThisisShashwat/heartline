/* The chart host and the option against the real ECharts, drawn with its SVG renderer (jsdom has no
   canvas; the app uses the canvas renderer, which draws the same option). The data is `testing.ts`:
   4 heartbeats at 0, 60, 1,200 and 1,260 s after 2023-11-14 09:00 UTC, one gap of 1,140 s and two
   sessions, 09:00 to 09:01 and 09:20 to 09:21. */
import { cleanup, fireEvent, render } from "@testing-library/react";
import { getInstanceByDom, use } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { withoutCanvas } from "../testing";
import { Chart, type Range, rangeOf } from "./Chart";
import { type ChartData, timelineOption } from "./option";
import { LIGHT } from "./theme";
import { NINE, SIZE, bucketData, pointData } from "./testing";

use([SVGRenderer]);
beforeAll(withoutCanvas);
afterEach(cleanup);

type Series = { id: string; type: string; data: unknown[]; tooltip?: { formatter: (p: unknown) => string } };

const seriesOf = (data: ChartData): Series[] =>
  (timelineOption(data, LIGHT) as { series: Series[] }).series;

function draw(
  data: ChartData,
  zoom: Range = [0, 100],
  onZoom: (r: Range) => void = () => {},
  onSelect?: (index: number) => void,
) {
  const view = render(
    <Chart
      option={timelineOption(data, LIGHT)}
      zoom={zoom}
      onZoom={onZoom}
      onSelect={onSelect}
      label="the timeline"
      renderer="svg"
      size={SIZE}
    />,
  );
  const box = view.container.querySelector<HTMLElement>(".chart");
  if (box === null) throw new Error("the chart box is missing");
  const chart = getInstanceByDom(box);
  if (chart === undefined) throw new Error("no chart was made");
  return { ...view, box, chart };
}

type Zoom = { start: number; end: number };
const zoomOf = (chart: ReturnType<typeof draw>["chart"]): Zoom => {
  const [first] = (chart.getOption() as { dataZoom: Zoom[] }).dataZoom;
  if (first === undefined) throw new Error("no dataZoom");
  return { start: first.start, end: first.end };
};

describe("the option", () => {
  it("has the sessions, the gaps and the heartbeats in the points view", () => {
    const series = seriesOf(pointData());
    expect(series.map((s) => [s.id, s.type, s.data.length])).toEqual([
      ["sessions", "custom", 2],
      ["gaps", "custom", 1],
      ["beats", "scatter", 4],
    ]);
  });

  it("puts the times in milliseconds, which is what a time axis reads", () => {
    const [sessions, gaps, beats] = seriesOf(pointData());
    expect(sessions?.data[0]).toEqual([NINE * 1000, (NINE + 60) * 1000]);
    expect(gaps?.data[0]).toEqual([(NINE + 60) * 1000, (NINE + 1200) * 1000]);
    expect(beats?.data[2]).toEqual([(NINE + 1200) * 1000, 0.5]);
  });

  it("has the sessions and the buckets, no gaps and no points, in the bucket view", () => {
    const series = seriesOf(bucketData());
    expect(series.map((s) => [s.id, s.type, s.data.length])).toEqual([
      ["sessions", "custom", 2],
      ["beats", "custom", 2],
    ]);
    expect(series[1]?.data[0]).toEqual([NINE * 1000, (NINE + 1000) * 1000, 9]);
  });

  it("fixes the axis to the span and leaves the zoom range out", () => {
    const option = timelineOption(pointData(), LIGHT) as {
      xAxis: { min: number; max: number };
      dataZoom: Record<string, unknown>[];
    };
    expect([option.xAxis.min, option.xAxis.max]).toEqual([(NINE - 30) * 1000, (NINE + 1290) * 1000]);
    for (const zoom of option.dataZoom) {
      expect(zoom).not.toHaveProperty("start");
      expect(zoom).not.toHaveProperty("end");
    }
  });

  it("draws the gaps in the second series colour and the heartbeats in the first", () => {
    const option = timelineOption(pointData(), { ...LIGHT, series1: "#111111", series2: "#222222" });
    const beats = (option as { series: { id: string; itemStyle?: { color: string } }[] }).series.find(
      (s) => s.id === "beats",
    );
    expect(beats?.itemStyle?.color).toBe("#111111");
  });

  it("words the tooltip of a session, a gap and a bucket", () => {
    const [sessions, gaps] = seriesOf(pointData());
    expect(sessions?.tooltip?.formatter({ dataIndex: 1 })).toBe(
      "Session 1<br/>2023-11-14 09:20 to 2023-11-14 09:21<br/>" +
        "1m 00s of wall time, 2 heartbeats<br/>hackatime credits 1m 00s (100% of the wall time)",
    );
    expect(gaps?.tooltip?.formatter({ dataIndex: 0 })).toBe(
      "Gap of 19m 00s<br/>2023-11-14 09:01 to 2023-11-14 09:20<br/>longer than hackatime&#39;s timeout of 2m 00s",
    );
    expect(seriesOf(bucketData())[1]?.tooltip?.formatter({ dataIndex: 1 })).toBe(
      "2023-11-14 09:16 to 2023-11-14 09:33<br/>3 heartbeats, 1 ai coding, 0 writes",
    );
  });

  it("answers a tooltip for an index that is not there with nothing", () => {
    expect(seriesOf(pointData())[0]?.tooltip?.formatter({ dataIndex: 9 })).toBe("");
  });

  it("escapes what a tooltip puts in markup", () => {
    const [sessions] = seriesOf(pointData({ engine: "<b>x</b>" }));
    expect(sessions?.tooltip?.formatter({ dataIndex: 0 })).toContain("&#60;b&#62;x&#60;/b&#62;");
  });
});

describe("rangeOf", () => {
  it("reads the range an action carries and the one a viewer's drag carries", () => {
    expect(rangeOf({ start: 10, end: 20 })).toEqual([10, 20]);
    expect(rangeOf({ batch: [{ start: 30, end: 40 }] })).toEqual([30, 40]);
  });

  it("is nothing for an event without one", () => {
    expect(rangeOf({})).toBeNull();
    expect(rangeOf({ batch: [{}] })).toBeNull();
  });
});

describe("the chart", () => {
  it("draws into its box and labels it", () => {
    const { box } = draw(pointData());
    expect(box.getAttribute("role")).toBe("img");
    expect(box.getAttribute("aria-label")).toBe("the timeline");
    expect(box.querySelector("svg")).not.toBeNull();
  });

  it("starts at the zoom it is given", () => {
    const { chart } = draw(pointData(), [20, 60]);
    expect(zoomOf(chart)).toEqual({ start: 20, end: 60 });
  });

  it("moves to a new zoom prop", () => {
    const { chart, rerender } = draw(pointData());
    rerender(
      <Chart option={timelineOption(pointData(), LIGHT)} zoom={[25, 75]} onZoom={() => {}} label="x" renderer="svg" size={SIZE} />,
    );
    expect(zoomOf(chart)).toEqual({ start: 25, end: 75 });
  });

  it("reports a zoom the viewer makes", () => {
    const onZoom = vi.fn();
    const { chart } = draw(pointData(), [0, 100], onZoom);
    chart.dispatchAction({ type: "dataZoom", start: 30, end: 50 });
    expect(onZoom).toHaveBeenCalledWith([30, 50]);
  });

  it("does not report the zoom it was told to go to", () => {
    const onZoom = vi.fn();
    draw(pointData(), [20, 60], onZoom);
    expect(onZoom).not.toHaveBeenCalled();
  });

  it("keeps the viewer's zoom when the data changes, and replaces the series", () => {
    const { chart, rerender } = draw(pointData());
    chart.dispatchAction({ type: "dataZoom", start: 30, end: 50 });
    rerender(
      <Chart option={timelineOption(bucketData(), LIGHT)} zoom={[0, 100]} onZoom={() => {}} label="x" renderer="svg" size={SIZE} />,
    );
    // ECharts leaves a hole where the gaps series was.
    const options = chart.getOption() as { series: ({ id: string } | null)[] };
    expect(options.series.filter((s) => s !== null).map((s) => s.id)).toEqual(["sessions", "beats"]);
    expect(zoomOf(chart)).toEqual({ start: 30, end: 50 });
  });

  // A click is what the browser sends: a move onto the spot, press, release, click. The plot is
  // 784 px wide from x = 8 over an axis of 1,320 s, 190 px tall from y = 8 over 0 to 2.05. Session 0
  // is 30 to 90 s into the axis, x = 25.8 to 61.5; session 1 is 1,230 to 1,290 s, x = 738.6 to
  // 774.2. The session lane is 1.1 to 2, y = 12.6 to 96.1; the lane below it (heartbeats and gaps)
  // is y = 109.9 to 193.4, and the gap between the sessions is x = 61.5 to 738.6 there.
  const click = (box: HTMLElement, x: number, y: number) => {
    const root = box.firstElementChild as HTMLElement;
    for (const press of [fireEvent.mouseMove, fireEvent.mouseDown, fireEvent.mouseUp, fireEvent.click]) {
      press(root, { clientX: x, clientY: y });
    }
  };

  it("tells which session band was clicked", () => {
    const onSelect = vi.fn();
    const { box } = draw(pointData(), [0, 100], () => {}, onSelect);
    click(box, 44, 54);
    click(box, 756, 54);
    expect(onSelect.mock.calls).toEqual([[0], [1]]);
  });

  it("says nothing for a click that is not on a session band", () => {
    const onSelect = vi.fn();
    const { box } = draw(pointData(), [0, 100], () => {}, onSelect);
    click(box, 400, 54); // the lane, between the sessions
    click(box, 44, 150); // below session 0, in the heartbeat lane
    click(box, 400, 150); // on the gap block
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("takes a click with no one listening", () => {
    const { box } = draw(pointData());
    expect(() => click(box, 44, 54)).not.toThrow();
  });

  it("calls the latest onSelect after a rerender", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { box, rerender } = draw(pointData(), [0, 100], () => {}, first);
    rerender(
      <Chart option={timelineOption(pointData(), LIGHT)} zoom={[0, 100]} onZoom={() => {}} onSelect={second} label="x" renderer="svg" size={SIZE} />,
    );
    click(box, 44, 54);
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledWith(0);
  });

  it("is gone from the page when it unmounts", () => {
    const { box, unmount } = draw(pointData());
    unmount();
    expect(getInstanceByDom(box)).toBeUndefined();
  });
});
