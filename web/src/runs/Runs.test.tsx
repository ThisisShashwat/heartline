/* The runs page against a fake API. Subjects `obs` and `pred`; one run, r1, as in model.test.ts:
   09:00 to 10:00 on 2023-11-14, 4 observed and 4 predicted heartbeats of which 2 pair (50% each),
   5 heartbeats in the window of which 3 carry the run's session id (40% unattributed, the key does
   not hold), 390 s observed credit (6m 30s) and 265 s predicted (4m 25s). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { fakeApi, json } from "../testing";
import { NINE } from "../timeline/testing";
import { Runs } from "./Runs";

afterEach(cleanup);

const SUBJECTS = ["obs", "pred", "other"].map((subject) => ({ subject, heartbeats: 5, first: NINE, last: NINE + 60 }));

const side = (heartbeats: number, credited_s: number, capped: number) => ({
  heartbeats, credited_s, lost_s: { capped },
});

const R1 = {
  run_id: "r1", task: null, label: "autonomous", status: "ok", end_source: "event", start: NINE,
  window_end: NINE + 3600, tolerance_s: 60,
  matching: { predicted: 4, observed: 4, matched: 2, precision: 0.5, recall: 0.5 },
  session: { session_id: "s1", window: 5, same: 3, other: 1, none: 1, unattributed_share: 0.4, holds: false },
  observed: { hackatime: side(5, 390, 2580) },
  predicted: { hackatime: side(4, 265, 2400) },
};

interface Options {
  runs?: unknown[];
  /** Held until released, keyed by the `predicted` of the request. */
  gates?: Record<string, Promise<void>>;
  fail?: boolean;
}

function server({ runs = [R1], gates = {}, fail = false }: Options = {}) {
  const requests: URL[] = [];
  const api = fakeApi(async (url) => {
    requests.push(url);
    if (url.pathname === "/api/subjects") return json({ subjects: SUBJECTS });
    await gates[url.searchParams.get("predicted") ?? ""];
    if (fail) return json({ detail: "no heartbeats for subject 'nobody'" }, 400);
    return json({ runs });
  });
  const asked = () => requests.filter((r) => r.pathname === "/api/runs/validation").map((r) => r.search);
  return { api, asked };
}

async function choose(observed: string, predicted: string) {
  fireEvent.change(await screen.findByLabelText("Observed subject"), { target: { value: observed } });
  fireEvent.change(screen.getByLabelText("Predicted subject"), { target: { value: predicted } });
}

const cells = (table: HTMLElement) =>
  within(table).getAllByRole("row").slice(1).map((row) =>
    Array.from(row.querySelectorAll("th, td")).map((c) => c.textContent),
  );

describe("before the subjects are chosen", () => {
  it("asks for nothing and says what to choose, with one subject or none", async () => {
    const { api, asked } = server();
    render(<Runs api={api} tz="UTC" />);
    expect(await screen.findByText(/Choose the observed and the predicted subject/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Observed subject"), { target: { value: "obs" } });
    expect(screen.getByText(/Choose the observed and the predicted subject/)).toBeTruthy();
    expect(asked()).toEqual([]);
  });
});

describe("a chosen pair of subjects", () => {
  it("asks for the validation of the pair at the default tolerance and shows each table", async () => {
    const { api, asked } = server();
    render(<Runs api={api} tz="UTC" />);
    await choose("obs", "pred");
    expect(await screen.findByText("Observed against predicted, credited by hackatime")).toBeTruthy();
    expect(asked()).toEqual(["?observed=obs&predicted=pred&tolerance=60"]);

    const [byLabel, runs, key] = screen.getAllByRole("table");
    expect(cells(byLabel as HTMLElement)).toEqual([["autonomous", "1", "6m 30s", "4m 25s"]]);
    expect(cells(runs as HTMLElement)).toEqual([
      [
        "r1 (ok)", "autonomous", "2023-11-14 09:00 to 2023-11-14 10:00", "4", "4", "2", "50%", "50%",
        "6m 30scapped 43m 00s", "4m 25scapped 40m 00s",
      ],
    ]);
    expect(cells(key as HTMLElement)).toEqual([
      ["r1", "s1", "5", "3", "1", "1", "40%", "does not hold"],
    ]);
  });

  it("reads the windows in the zone it is given", async () => {
    render(<Runs api={server().api} tz="Asia/Kolkata" />);
    await choose("obs", "pred");
    expect(await screen.findByText("2023-11-14 14:30 to 2023-11-14 15:30")).toBeTruthy();
  });

  it("asks again at the tolerance chosen, and for another subject", async () => {
    const { api, asked } = server();
    render(<Runs api={api} tz="UTC" />);
    await choose("obs", "pred");
    await screen.findByText(/Observed against predicted/);
    fireEvent.change(screen.getByLabelText(/Pair heartbeats within/), { target: { value: "10" } });
    await waitFor(() => expect(asked()).toHaveLength(2));
    fireEvent.change(screen.getByLabelText("Predicted subject"), { target: { value: "other" } });
    await waitFor(() => expect(asked()).toHaveLength(3));
    expect(asked().slice(1)).toEqual([
      "?observed=obs&predicted=pred&tolerance=10",
      "?observed=obs&predicted=other&tolerance=10",
    ]);
  });

  it("drops the answer for a pair the viewer has moved on from", async () => {
    let release: () => void = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    const slow = { ...R1, run_id: "slow-run" };
    // The held request answers with `slow-run`; the later one is the default answer.
    const gated = fakeApi(async (url) => {
      if (url.pathname === "/api/subjects") return json({ subjects: SUBJECTS });
      if (url.searchParams.get("predicted") === "pred") {
        await held;
        return json({ runs: [slow] });
      }
      return json({ runs: [R1] });
    });
    render(<Runs api={gated} tz="UTC" />);
    await choose("obs", "pred");
    fireEvent.change(screen.getByLabelText("Predicted subject"), { target: { value: "other" } });
    expect(await screen.findAllByText(/^r1/)).not.toHaveLength(0);
    release();
    await waitFor(() => expect(screen.queryByText(/slow-run/)).toBeNull());
    expect(screen.queryByText(/slow-run/)).toBeNull();
  });
});

describe("what the answer can be", () => {
  it("says how to save runs when there are none", async () => {
    render(<Runs api={server({ runs: [] }).api} tz="UTC" />);
    await choose("obs", "pred");
    expect(await screen.findByText(/No runs are saved/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("says why the API refused", async () => {
    render(<Runs api={server({ fail: true }).api} tz="UTC" />);
    await choose("obs", "pred");
    expect((await screen.findByRole("alert")).textContent).toBe("no heartbeats for subject 'nobody'");
  });
});
