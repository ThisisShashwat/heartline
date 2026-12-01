import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { components } from "../api/schema";
import { fakeApi, json } from "../testing";
import { Cohort } from "./Cohort";

type CohortAnswer = components["schemas"]["Cohort"];

afterEach(cleanup);

const TZ = "Asia/Kolkata";
// 1,700,000,000 is 22:13:20 UTC on 14 November 2023, which is 03:43:20 on the 15th in Kolkata.
const E = 1_700_000_000;
const NOTE = "Flags are evidence for a human reviewer, not verdicts.";

const COLUMNS = [
  { name: "subject", dtype: "VARCHAR", definition: "The subject, as it was imported." },
  { name: "label", dtype: "VARCHAR", definition: "What labels the subject." },
  { name: "heartbeats", dtype: "BIGINT", definition: "The heartbeats the scope and the window leave." },
  { name: "first_time", dtype: "DOUBLE", definition: "Epoch seconds of the first of them." },
  { name: "credited_s_hackatime", dtype: "DOUBLE", definition: "The seconds the hackatime engine credits." },
  { name: "flag_future_time_sessions", dtype: "BIGINT", definition: "The sessions with evidence of future_time." },
];

// alpha: 3 heartbeats, first at E, credit 120 s. beta: 2000 heartbeats, first at E + 60, credit 3,725 s.
const ALPHA = {
  subject: "alpha",
  label: "human",
  heartbeats: 3,
  first_time: E,
  credited_s_hackatime: 120,
  flag_future_time_sessions: 0,
};
const BETA = {
  subject: "beta",
  label: null,
  heartbeats: 2000,
  first_time: E + 60,
  credited_s_hackatime: 3725,
  flag_future_time_sessions: 1,
};

function table(rows: CohortAnswer["rows"], sort: string | null = null): CohortAnswer {
  return {
    note: NOTE,
    session_threshold_s: 900,
    tz: TZ,
    scope: "all",
    window: null,
    sort,
    columns: COLUMNS,
    rows,
  };
}

const spread = (column: string, over: Record<string, unknown> = {}) => ({
  column,
  subjects: 2,
  median: 5,
  p10: 1,
  p90: 9,
  mad: 2,
  note: null,
  outliers: [],
  ...over,
});

const FEW = "2 subjects have a value, and fewer than 8 say nothing about usual";
const OUTLIERS = {
  note: "An outlier is unusual compared with this cohort and says nothing about why.",
  limit: 3.5,
  min_subjects: 8,
  columns: [
    spread("heartbeats", { subjects: 9, outliers: [{ subject: "beta", value: 2000, z: 32.04 }] }),
    spread("first_time", { note: FEW }),
  ],
};

const FLAGS = {
  note: NOTE,
  sort: null,
  flags: [
    {
      id: "future_time", role: "evidence", unit: "heartbeat", description: "Heartbeats from the future.",
      caveat: "A clock set ahead.", look_next: "Compare `time` with `created_at`.", settings: {},
    },
    {
      id: "late_arrival", role: "context", unit: "session", description: "Heartbeats that came late.",
      caveat: "A laptop offline.", look_next: "", settings: {},
    },
  ],
  columns: [],
  subjects: [
    {
      subject: "beta",
      label: null,
      flags: {
        future_time: { rows: 2, sessions: 1, credited_s: 90 },
        late_arrival: { rows: 0, sessions: 0, credited_s: 0 },
      },
    },
  ],
};

/** An API over the two subjects: the table in the order `sort` names, the outliers and the flags.
 * `seen` has every URL asked for, as path and query. */
function cohortApi(over: { rows?: CohortAnswer["rows"]; outliers?: unknown } = {}) {
  const seen: string[] = [];
  const api = fakeApi((url) => {
    seen.push(url.pathname + url.search);
    if (url.pathname === "/api/cohort") {
      const sort = url.searchParams.get("sort");
      const rows = over.rows ?? (sort === "heartbeats" ? [BETA, ALPHA] : [ALPHA, BETA]);
      return json(table(rows, sort));
    }
    if (url.pathname === "/api/cohort/outliers") return json(over.outliers ?? OUTLIERS);
    if (url.pathname === "/api/cohort/flags") return json(FLAGS);
    return json({ detail: "no such path" }, 404);
  });
  return { api, seen };
}

const head = (name: string) => screen.getByRole("button", { name });
const heads = () => Array.from(document.querySelectorAll("thead th"));
const order = () => Array.from(document.querySelectorAll("tbody th")).map((th) => th.textContent);

it("asks for the table in the page's zone, in the name order, and shows each subject's figures", async () => {
  const { api, seen } = cohortApi();
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  expect(screen.getByText(/Loading… each subject takes about half a second/)).toBeTruthy();
  await screen.findByText("alpha");
  expect(seen[0]).toBe(`/api/cohort?tz=${encodeURIComponent(TZ)}`);
  const rows = Array.from(document.querySelectorAll("tbody tr")).map((tr) =>
    Array.from(tr.children).map((cell) => cell.textContent),
  );
  // The first time of alpha is 03:43 on the 15th in Kolkata and beta's a minute later; 120 s is 2m 00s
  // and 3,725 s is 1h 02m 05s; null is a dash; 2,000 has its thousands separated.
  expect(rows).toEqual([
    ["alpha", "human", "3", "2023-11-15 03:43", "2m 00s", "0"],
    ["beta", "-", "2,000", "2023-11-15 03:44", "1h 02m 05s", "1"],
  ]);
  expect(screen.getByText(/2 subjects · a session ends after 900 s without a heartbeat · days in Asia\/Kolkata/)).toBeTruthy();
  expect(screen.getByText(new RegExp(NOTE))).toBeTruthy();
});

it("has a sort button in every column head, named by the column and described by its definition", async () => {
  render(<Cohort api={cohortApi().api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  expect(heads().map((th) => th.textContent)).toEqual([
    "subject",
    "label",
    "heartbeats",
    "first time",
    "hackatime s",
    "future_time sessions",
  ]);
  for (const th of heads()) expect(within(th as HTMLElement).getAllByRole("button")).toHaveLength(1);
  expect(head("heartbeats").getAttribute("title")).toBe("The heartbeats the scope and the window leave.");
});

it("has aria-sort on one head at a time, and a click puts the rows in that column's order", async () => {
  const { api, seen } = cohortApi();
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  // The arrow beside a sorted head is CSS, so what a test and a screen reader have is aria-sort.
  const sorted = () => heads().flatMap((th) => (th.getAttribute("aria-sort") ? [`${th.textContent} ${th.getAttribute("aria-sort")}`] : []));
  expect(sorted()).toEqual(["subject ascending"]);
  expect(order()).toEqual(["alpha", "beta"]);

  fireEvent.click(head("heartbeats"));
  await waitFor(() => expect(order()).toEqual(["beta", "alpha"]));
  expect(seen.at(-1)).toBe(`/api/cohort?tz=${encodeURIComponent(TZ)}&sort=heartbeats`);
  expect(sorted()).toEqual(["heartbeats descending"]);

  // The column that is sorted by is asked for again: the name order is back.
  fireEvent.click(head("heartbeats"));
  await waitFor(() => expect(order()).toEqual(["alpha", "beta"]));
  expect(seen.at(-1)).toBe(`/api/cohort?tz=${encodeURIComponent(TZ)}`);
  expect(sorted()).toEqual(["subject ascending"]);
});

it("keeps the rows it has, dimmed, while the next order loads, and drops an answer that was overtaken", async () => {
  const waiting: Array<(response: Response) => void> = [];
  const api = fakeApi((url) => {
    if (url.pathname !== "/api/cohort") return json(OUTLIERS);
    const sort = url.searchParams.get("sort");
    if (sort === null) return json(table([ALPHA, BETA]));
    return new Promise<Response>((resolve) => waiting.push((r) => resolve(r)));
  });
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  const box = () => document.querySelector(".table-scroll") as HTMLElement;
  expect(box().getAttribute("aria-busy")).toBe("false");

  fireEvent.click(head("heartbeats"));
  fireEvent.click(head("hackatime s"));
  await waitFor(() => expect(waiting).toHaveLength(2));
  expect(box().getAttribute("aria-busy")).toBe("true");
  expect(order()).toEqual(["alpha", "beta"]); // still the rows before

  // The answer for the second click comes first; the one for the first click arrives after and is dropped.
  waiting[1]?.(json(table([BETA, ALPHA], "credited_s_hackatime")));
  await waitFor(() => expect(order()).toEqual(["beta", "alpha"]));
  waiting[0]?.(json(table([ALPHA, BETA], "heartbeats")));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(order()).toEqual(["beta", "alpha"]);
  expect(box().getAttribute("aria-busy")).toBe("false");
});

it("opens a subject's overview from its row", async () => {
  const onOpen = vi.fn();
  render(<Cohort api={cohortApi().api} tz={TZ} onOpen={onOpen} />);
  await screen.findByText("alpha");
  fireEvent.click(screen.getByRole("button", { name: "Open the overview of beta" }));
  expect(onOpen).toHaveBeenCalledExactlyOnceWith("beta");
});

it("says who stands out, once, with the figures worked out from the answer", async () => {
  const { api, seen } = cohortApi();
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  expect(await screen.findByText("beta stands out in heartbeats: 2,000, 32.0 robust z above the median of 5.")).toBeTruthy();
  expect(screen.getByText(OUTLIERS.note)).toBeTruthy();
  expect(seen.filter((u) => u.startsWith("/api/cohort/outliers"))).toEqual([
    `/api/cohort/outliers?tz=${encodeURIComponent(TZ)}`,
  ]);
  // One column was not tested, and its reason is given once and not once per column.
  expect(screen.getByText("1 of 2 columns have no outlier test")).toBeTruthy();
  expect(screen.getByText(`${FEW}: first time`)).toBeTruthy();
});

it("does not ask for outliers of a cohort of one, and says why in a sentence and not an alert", async () => {
  const { api, seen } = cohortApi({ rows: [ALPHA] });
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  expect(screen.getByText(/this database has one subject/)).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(seen.some((u) => u.startsWith("/api/cohort/outliers"))).toBe(false);
});

it("says plainly when no column had an outlier test, with the reasons open", async () => {
  const untested = { ...OUTLIERS, columns: [spread("heartbeats", { note: FEW }), spread("first_time", { note: FEW })] };
  render(<Cohort api={cohortApi({ outliers: untested }).api} tz={TZ} onOpen={() => {}} />);
  expect(await screen.findByText(/No outlier is reported: no column has an outlier test/)).toBeTruthy();
  expect(screen.getByText("2 of 2 columns have no outlier test").closest("details")?.open).toBe(true);
  expect(screen.getByText(`${FEW}: heartbeats, first time`)).toBeTruthy();
});

it("says no subject is beyond the limit when every column was tested and none is", async () => {
  const quiet = { ...OUTLIERS, columns: [spread("heartbeats", { subjects: 9 })] };
  render(<Cohort api={cohortApi({ outliers: quiet }).api} tz={TZ} onOpen={() => {}} />);
  expect(await screen.findByText("No subject is beyond a robust z of 3.5 in any column.")).toBeTruthy();
  expect(screen.queryByText(/have no outlier test/)).toBeNull();
});

it("asks for the flags' evidence only when the viewer does, and shows what else could explain each", async () => {
  const { api, seen } = cohortApi();
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  await screen.findByText(/stands out in heartbeats/);
  expect(seen.some((u) => u.startsWith("/api/cohort/flags"))).toBe(false);

  fireEvent.click(screen.getByRole("button", { name: "Show the flag evidence" }));
  expect(await screen.findByText("Could also be: A clock set ahead.")).toBeTruthy();
  expect(screen.getByText("beta: 2 pieces of evidence in 1 session, 1m 30s credited inside by Hackatime")).toBeTruthy();
  expect(screen.getByText("Could also be: A laptop offline.")).toBeTruthy();
  expect(screen.getByText("No subject has evidence of this flag.")).toBeTruthy();
  // the flags come in two groups, each flag says what it counts and where to look next
  const headings = screen.getAllByRole("heading", { level: 4 }).map((h) => h.textContent);
  expect(headings).toEqual(["Signs that nobody was attending", "What produced these heartbeats"]);
  expect(screen.getByText("Counted in heartbeats. What to look at next: Compare time with created_at.")).toBeTruthy();
  expect(screen.getByText("Counted in sessions.")).toBeTruthy();
  expect(seen.filter((u) => u.startsWith("/api/cohort/flags"))).toEqual([`/api/cohort/flags?tz=${encodeURIComponent(TZ)}`]);
  expect(screen.queryByRole("button", { name: "Show the flag evidence" })).toBeNull();
});

it("says what a column is, for every column", async () => {
  render(<Cohort api={cohortApi().api} tz={TZ} onOpen={() => {}} />);
  await screen.findByText("alpha");
  const list = screen.getByText("What each column is").closest("details") as HTMLElement;
  for (const column of COLUMNS) {
    expect(within(list).getByText(column.name)).toBeTruthy();
    expect(within(list).getByText(column.definition)).toBeTruthy();
  }
});

it("says why when the table cannot be had, and shows no table", async () => {
  const api = fakeApi(() => json({ detail: "unknown time zone 'Nowhere/Land'" }, 400));
  render(<Cohort api={api} tz="Nowhere/Land" onOpen={() => {}} />);
  expect((await screen.findByRole("alert")).textContent).toContain("unknown time zone 'Nowhere/Land'");
  expect(document.querySelector("table")).toBeNull();
});

it("tells a database with no subject how to import one, and asks for no outliers", async () => {
  const { api, seen } = cohortApi({ rows: [] });
  render(<Cohort api={api} tz={TZ} onOpen={() => {}} />);
  expect(await screen.findByText(/No subject has heartbeats yet/)).toBeTruthy();
  expect(seen).toHaveLength(1);
});
