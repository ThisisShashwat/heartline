/* The timeline against a fake API, with the real ECharts (SVG renderer) drawing it.

   `demo`: five heartbeats at 0, 60, 500, 560 and 1,600 s after 2023-11-14 09:00 UTC (NINE), so the
   axis is NINE - 30 to NINE + 1,630, which is 1,660 s (the 30 s pad beats 1 percent of 1,600).
   The gaps are 60, 440, 60 and 1,040 s. At a timeout of 120 s (Hackatime) two are longer, 440 and
   1,040. At 900 s (WakaTime) and 600 s (Wakapi) only 1,040 is. Sessions at a threshold of 900 s:
   session 0 from 0 to 560 s (4 heartbeats, 560 s of wall time, since the 440 s gap joins) and
   session 1 of the one heartbeat at 1,600 s. Hackatime credits session 0 with 60 + 120 + 60 =
   240 s (43 percent of 560), WakaTime and Wakapi with all 560 s.

   Zooming to 25 to 75 percent asks for NINE - 30 + 0.25 * 1,660 = NINE + 385 up to NINE - 30 +
   0.75 * 1,660 = NINE + 1,215, which holds the heartbeats at 500 and 560 s. Zooming in once more
   makes it 37.5 to 62.5 percent, NINE + 592.5 to NINE + 1,007.5, which holds none. The viewer
   dragging to 10 to 20 percent asks for NINE + 136 to NINE + 302. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { getInstanceByDom, use } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useState } from "react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { fakeApi, json, withoutCanvas } from "../testing";
import { Timeline } from "./Timeline";
import { LIGHT } from "./theme";
import { NINE, SIZE, point, rects } from "./testing";

use([SVGRenderer]);
beforeAll(withoutCanvas);
afterEach(cleanup);

const OFFSETS = [0, 60, 500, 560, 1600];

const ENGINES = [
  { name: "hackatime", timeout_s: 120, credit: 240 },
  { name: "wakatime", timeout_s: 900, credit: 560 },
  { name: "wakapi", timeout_s: 600, credit: 560 },
];

const sessionsAnswer = (engines = ENGINES) => ({
  subject: "demo",
  threshold_s: 900,
  tz: "UTC",
  engines: engines.map((e) => ({
    name: e.name, fidelity: "reference-sql", timeout_s: e.timeout_s, inside_s: 0, between_s: 0, total_s: 0,
  })),
  sessions: [
    {
      session: 0, start: NINE, end: NINE + 560, wall_s: 560, heartbeats: 4, writes: 0, known_writes: 0,
      write_ratio: null,
      credited_s: Object.fromEntries(engines.map((e) => [e.name, e.credit])),
      credit_ratio: Object.fromEntries(engines.map((e) => [e.name, e.credit / 560])),
      projects: [], languages: [],
    },
    {
      session: 1, start: NINE + 1600, end: NINE + 1600, wall_s: 0, heartbeats: 1, writes: 0,
      known_writes: 0, write_ratio: null,
      credited_s: Object.fromEntries(engines.map((e) => [e.name, 0])),
      credit_ratio: Object.fromEntries(engines.map((e) => [e.name, null])),
      projects: [], languages: [],
    },
  ],
});

const BUCKETS = [
  { start: NINE, end: NINE + 1000, heartbeats: 9, ai_coding: 0, writes: 7 },
  { start: NINE + 1000, end: NINE + 2000, heartbeats: 3, ai_coding: 1, writes: 0 },
];

interface Options {
  /** Held until released, keyed by the `since` of the heartbeats request (`"-"` for none). */
  gates?: Record<string, Promise<void>>;
  /** The heartbeats request for the whole range comes back as these buckets. */
  bucketed?: boolean;
  sessionsStatus?: number;
  /** The heartbeats request with a `since` fails with a 400. */
  windowFails?: boolean;
  engines?: typeof ENGINES;
}

function server({ gates = {}, bucketed = false, sessionsStatus = 200, windowFails = false, engines = ENGINES }: Options = {}) {
  const requests: URL[] = [];
  const api = fakeApi(async (url) => {
    requests.push(url);
    if (url.pathname === "/api/sessions") {
      if (sessionsStatus !== 200) return json({ detail: "no heartbeats for subject 'demo'" }, sessionsStatus);
      return json(sessionsAnswer(engines));
    }
    const since = url.searchParams.get("since");
    const until = url.searchParams.get("until");
    await gates[since ?? "-"];
    if (since !== null && windowFails) return json({ detail: "the window is wrong" }, 400);
    const base = { subject: "demo", limit: 5000, first: NINE, last: NINE + 1600 };
    if (bucketed && since === null) {
      return json({ ...base, total: 12, bucket_s: 1000, points: [], buckets: BUCKETS });
    }
    const inWindow = OFFSETS.map(point).filter(
      (p) => (since === null || p.time >= Number(since)) && (until === null || p.time < Number(until)),
    );
    return json({ ...base, total: inWindow.length, bucket_s: null, points: inWindow, buckets: [] });
  });
  const heartbeats = () => requests.filter((r) => r.pathname === "/api/heartbeats");
  return { api, requests, heartbeats };
}

function Harness({ api, settleMs = 0 }: { api: ReturnType<typeof fakeApi>; settleMs?: number }) {
  const [engine, setEngine] = useState("hackatime");
  return (
    <Timeline
      api={api}
      subject="demo"
      first={NINE}
      last={NINE + 1600}
      tz="UTC"
      engine={engine}
      onEngine={setEngine}
      settleMs={settleMs}
      chart={{ renderer: "svg", size: SIZE }}
    />
  );
}

const chartBox = async () => (await screen.findByRole("img", { name: /^Timeline\./ })) as HTMLElement;
const gapRects = (box: HTMLElement) => rects(box, LIGHT.series2).length;
const sessionRects = (box: HTMLElement) => rects(box, LIGHT.track).length;

describe("the first window", () => {
  it("asks for the sessions and every heartbeat, and draws the sessions, the gaps and the ticks", async () => {
    const { api, requests } = server();
    render(<Harness api={api} />);
    const box = await chartBox();
    expect(requests.map((r) => `${r.pathname}?${r.searchParams}`).sort()).toEqual([
      "/api/heartbeats?subject=demo&limit=5000",
      "/api/sessions?subject=demo",
    ]);
    expect(sessionRects(box)).toBe(2);
    expect(gapRects(box)).toBe(2);
    expect(
      screen.getByText("5 heartbeats in view, each drawn. 2 gaps longer than hackatime's timeout."),
    ).toBeTruthy();
    expect(box.getAttribute("aria-label")).toContain("5 heartbeats in view");
  });

  it("explains each mark in words", async () => {
    render(<Harness api={server().api} />);
    await chartBox();
    expect(screen.getByText("Session: heartbeats with no gap over 15m 00s")).toBeTruthy();
    expect(screen.getByText("Heartbeat")).toBeTruthy();
    expect(screen.getByText("Gap longer than hackatime's timeout of 2m 00s")).toBeTruthy();
  });
});

describe("the engine toggle", () => {
  it("moves which gaps are marked and does not ask for the heartbeats again", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    const box = await chartBox();
    expect(gapRects(box)).toBe(2);

    fireEvent.click(screen.getByRole("radio", { name: "wakatime" }));
    expect(
      await screen.findByText("5 heartbeats in view, each drawn. 1 gap longer than wakatime's timeout."),
    ).toBeTruthy();
    expect(gapRects(box)).toBe(1);
    expect(screen.getByText("Gap longer than wakatime's timeout of 15m 00s")).toBeTruthy();
    expect(heartbeats()).toHaveLength(1);
  });

  it("offers each engine the sessions answer has and shows the one chosen", async () => {
    render(<Harness api={server().api} />);
    await chartBox();
    const radios = screen.getAllByRole("radio") as HTMLInputElement[];
    expect(radios.map((r) => [r.value, r.checked])).toEqual([
      ["hackatime", true],
      ["wakatime", false],
      ["wakapi", false],
    ]);
  });
});

describe("zooming", () => {
  it("asks for the window zoomed to and draws what comes back", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    const box = await chartBox();

    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(
      await screen.findByText("2 heartbeats in view, each drawn. 0 gaps longer than hackatime's timeout."),
    ).toBeTruthy();
    const asked = heartbeats().at(-1)?.searchParams;
    expect(Number(asked?.get("since"))).toBeCloseTo(NINE + 385, 6);
    expect(Number(asked?.get("until"))).toBeCloseTo(NINE + 1215, 6);
    expect(asked?.get("limit")).toBe("5000");
    expect(gapRects(box)).toBe(0);
    expect(heartbeats()).toHaveLength(2);
  });

  it("asks for everything again when told to show everything", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    await chartBox();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await screen.findByText(/^2 heartbeats in view/);

    fireEvent.click(screen.getByRole("button", { name: "Show everything" }));
    expect(await screen.findByText(/^5 heartbeats in view/)).toBeTruthy();
    const last = heartbeats().at(-1)?.searchParams;
    expect([last?.get("since"), last?.get("until")]).toEqual([null, null]);
  });

  it("zooms out around the middle", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    await chartBox();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await screen.findByText(/^2 heartbeats in view/);
    fireEvent.click(screen.getByRole("button", { name: "Zoom out" }));
    expect(await screen.findByText(/^5 heartbeats in view/)).toBeTruthy();
    expect(heartbeats()).toHaveLength(3);
  });

  it("asks for the window the viewer drags to on the chart", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    const box = await chartBox();
    getInstanceByDom(box)?.dispatchAction({ type: "dataZoom", start: 10, end: 20 });
    expect(await screen.findByText(/^0 heartbeats in view/)).toBeTruthy();
    const asked = heartbeats().at(-1)?.searchParams;
    expect(Number(asked?.get("since"))).toBeCloseTo(NINE + 136, 6);
    expect(Number(asked?.get("until"))).toBeCloseTo(NINE + 302, 6);
  });

  it("waits for the zoom to rest and asks only for where it stopped", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} settleMs={400} />);
    await chartBox();
    // Two zooms 150 ms apart with a rest of 400 ms: the first would be asked for at 400 ms if the
    // second did not cancel it, and the margin of 250 ms is for a slow machine. The window at the
    // end is 37.5 to 62.5 percent, NINE + 592.5 to NINE + 1,007.5.
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await new Promise((resolve) => setTimeout(resolve, 150));
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(heartbeats()).toHaveLength(1);
    expect(await screen.findByText(/^0 heartbeats in view/)).toBeTruthy();
    expect(heartbeats()).toHaveLength(2);
    expect(Number(heartbeats().at(-1)?.searchParams.get("since"))).toBeCloseTo(NINE + 592.5, 6);
  });

  it("does not ask again for a window it is already showing", async () => {
    const { api, heartbeats } = server();
    render(<Harness api={api} />);
    const box = await chartBox();
    getInstanceByDom(box)?.dispatchAction({ type: "dataZoom", start: 0, end: 100 });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(heartbeats()).toHaveLength(1);
  });

  it("holds the drawing, dimmed, while the next window loads", async () => {
    let release = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    const { api, heartbeats } = server({ gates: { [String(NINE + 385)]: gate } });
    const { container } = render(<Harness api={api} />);
    const box = await chartBox();

    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await waitFor(() => expect(heartbeats()).toHaveLength(2));
    expect(container.querySelector(".chart-box.refreshing")).not.toBeNull();
    expect(gapRects(box)).toBe(2);
    expect(screen.getByText(/^Loading… 5 heartbeats in view/)).toBeTruthy();

    release();
    await screen.findByText(/^2 heartbeats in view/);
    expect(container.querySelector(".chart-box.refreshing")).toBeNull();
  });

  it("drops the answer for a window the viewer has left", async () => {
    let release = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    const { api, heartbeats } = server({ gates: { [String(NINE + 385)]: gate } });
    render(<Harness api={api} />);
    await chartBox();

    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    await waitFor(() => expect(heartbeats()).toHaveLength(2));
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(await screen.findByText(/^0 heartbeats in view/)).toBeTruthy();

    release();
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.getByText(/^0 heartbeats in view/)).toBeTruthy();
    expect(screen.queryByText(/^2 heartbeats in view/)).toBeNull();
  });

  it("keeps the drawing and says why when the window cannot be had", async () => {
    render(<Harness api={server({ windowFails: true }).api} />);
    const box = await chartBox();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "the window is wrong");
    expect(gapRects(box)).toBe(2);
    expect(screen.getByText(/^5 heartbeats in view/)).toBeTruthy();
  });
});

describe("a window with too many heartbeats for points", () => {
  it("draws buckets, says so and where the gaps went", async () => {
    render(<Harness api={server({ bucketed: true }).api} />);
    const box = await chartBox();
    expect(
      screen.getByText(
        "12 heartbeats in view, drawn as 2 time buckets of 16m 40s. Zoom in to see each heartbeat and the gaps.",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Heartbeats in a time bucket: darker is more")).toBeTruthy();
    expect(screen.getByText(/^Gaps are drawn once the window holds 5,000 heartbeats or fewer/)).toBeTruthy();
    expect(gapRects(box)).toBe(0);
    expect(rects(box, LIGHT.series1)).toHaveLength(2);
    expect(sessionRects(box)).toBe(2);
  });

  it("goes back to points when zoomed in far enough", async () => {
    render(<Harness api={server({ bucketed: true }).api} />);
    await chartBox();
    fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(await screen.findByText(/^2 heartbeats in view, each drawn/)).toBeTruthy();
    expect(screen.getByText("Heartbeat")).toBeTruthy();
  });
});

describe("the table view", () => {
  it("lists the sessions with what the engine credits, and follows the engine", async () => {
    render(<Harness api={server().api} />);
    await chartBox();
    const table = screen.getByRole("table");
    const cells = () =>
      within(table).getAllByRole("row").slice(1).map((row) =>
        Array.from(row.querySelectorAll("th, td")).map((c) => c.textContent),
      );
    expect(cells()).toEqual([
      ["0", "2023-11-14 09:00", "2023-11-14 09:09", "9m 20s", "4", "4m 00s"],
      ["1", "2023-11-14 09:26", "2023-11-14 09:26", "0s", "1", "0s"],
    ]);
    expect(within(table).getByText("hackatime credit")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "wakatime" }));
    await waitFor(() => expect(cells()[0]?.[5]).toBe("9m 20s"));
    expect(within(table).getByText("wakatime credit")).toBeTruthy();
  });
});

describe("failures", () => {
  it("says why when the sessions cannot be had, and draws nothing", async () => {
    render(<Harness api={server({ sessionsStatus: 404 }).api} />);
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "no heartbeats for subject 'demo'");
    expect(screen.queryByRole("img", { name: /^Timeline\./ })).toBeNull();
  });

  it("says so when the server names no engine", async () => {
    render(<Harness api={server({ engines: [] }).api} />);
    expect(await screen.findByText("The server named no engine to draw gaps for.")).toBeTruthy();
  });
});
