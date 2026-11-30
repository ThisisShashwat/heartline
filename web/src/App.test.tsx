import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { fakeApi, json } from "./testing";

// The chart is tested in src/timeline. Here only what App gives the timeline matters.
vi.mock("./timeline/Timeline", () => ({
  Timeline: (p: { subject: string; first: number; last: number; engine: string; tz: string }) => (
    <p>
      timeline of {p.subject} from {p.first} to {p.last} on {p.engine} in {p.tz}
    </p>
  ),
}));

afterEach(cleanup);

const HEALTH = { status: "ok", heartline_version: "0.1.0", duckdb_version: "2.0.0", schema_version: 3 };

it("shows the overview and, under it, the versions the API runs", async () => {
  const api = fakeApi((url) => (url.pathname === "/api/subjects" ? json({ subjects: [] }) : json(HEALTH)));
  render(<App api={api} tz="UTC" />);
  expect(screen.getByRole("heading", { name: "heartline" })).toBeTruthy();
  expect(await screen.findByText(/No heartbeats are stored yet/)).toBeTruthy();
  expect(await screen.findByText("heartline 0.1.0 · DuckDB 2.0.0 · schema 3")).toBeTruthy();
});

it("starts with a link that skips to the view, which is a box the keyboard can be put in", async () => {
  const { container } = render(<App api={appApi().api} tz="UTC" />);
  const skip = screen.getByRole("link", { name: "Skip to the view" });
  expect(skip.getAttribute("href")).toBe("#content");
  expect(container.querySelector("a, button")).toBe(skip);
  const content = container.querySelector("#content") as HTMLElement;
  expect(content.getAttribute("tabindex")).toBe("-1");
  // The views are inside it and the navigation is not, which is what the link skips.
  expect(content.querySelector("nav")).toBeNull();
  expect(content.contains(await screen.findByText(/timeline of demo/))).toBe(true);
  content.focus();
  expect(document.activeElement).toBe(content);
});

const SUBJECT = { subject: "demo", heartbeats: 11, first: 1699952400, last: 1699966050 };
const SUMMARY = { ...SUBJECT, imports: 1, rejects: 0, counts: {} };

function appApi() {
  const subjectRequests: string[] = [];
  const api = fakeApi((url) => {
    if (url.pathname === "/api/subjects") {
      subjectRequests.push(url.pathname);
      return json({ subjects: [SUBJECT] });
    }
    if (url.pathname === "/api/summary") return json(SUMMARY);
    if (url.pathname === "/api/durations") return json({ subject: "demo", tz: "UTC", engines: [] });
    return json(HEALTH);
  });
  return { api, subjectRequests };
}

it("starts on the overview with the runs view out of sight", async () => {
  render(<App api={appApi().api} tz="UTC" />);
  expect(screen.getByRole("button", { name: "Overview" }).getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("button", { name: "Runs" }).getAttribute("aria-current")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Runs" })).toBeNull();
  expect(await screen.findByText(/timeline of demo/)).toBeTruthy();
});

it("shows the runs view from the navigation, and going back keeps the overview as it was", async () => {
  const { api, subjectRequests } = appApi();
  render(<App api={api} tz="UTC" />);
  await screen.findByText(/timeline of demo/);
  fireEvent.click(screen.getByRole("button", { name: "Runs" }));
  expect(screen.getByRole("heading", { name: "Runs" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Runs" }).getAttribute("aria-current")).toBe("page");
  // Still mounted, and out of sight.
  expect(screen.getByText(/timeline of demo/).closest("[hidden]")).not.toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Overview" }));
  expect(screen.getByText(/timeline of demo/).closest("[hidden]")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Runs" })).toBeNull();
  // One request for the overview's subjects and one for the runs view's, however often it switched.
  expect(subjectRequests).toHaveLength(2);
});

it("shows the timeline of the chosen subject, with its first and last heartbeat and the engine", async () => {
  const subjects = [{ subject: "demo", heartbeats: 11, first: 1699952400, last: 1699966050 }];
  const summary = { subject: "demo", heartbeats: 11, first: 1699952400, last: 1699966050, imports: 1, rejects: 0, counts: {} };
  const api = fakeApi((url) => {
    if (url.pathname === "/api/subjects") return json({ subjects });
    if (url.pathname === "/api/summary") return json(summary);
    if (url.pathname === "/api/durations") return json({ subject: "demo", tz: "UTC", engines: [] });
    return json(HEALTH);
  });
  render(<App api={api} tz="Asia/Kolkata" />);
  expect(
    await screen.findByText("timeline of demo from 1699952400 to 1699966050 on hackatime in Asia/Kolkata"),
  ).toBeTruthy();
});

const COHORT = {
  note: "Flags are evidence for a human reviewer, not verdicts.",
  session_threshold_s: 900,
  tz: "UTC",
  scope: "all",
  window: null,
  sort: null,
  columns: [
    { name: "subject", dtype: "VARCHAR", definition: "The subject." },
    { name: "heartbeats", dtype: "BIGINT", definition: "The heartbeats." },
  ],
  rows: [
    { subject: "alpha", heartbeats: 3 },
    { subject: "beta", heartbeats: 5 },
  ],
};

function cohortAppApi() {
  const seen: string[] = [];
  const api = fakeApi((url) => {
    seen.push(url.pathname);
    if (url.pathname === "/api/subjects")
      return json({
        subjects: [
          { subject: "alpha", heartbeats: 3, first: 1699952400, last: 1699966050 },
          { subject: "beta", heartbeats: 5, first: 1699952400, last: 1699966050 },
        ],
      });
    if (url.pathname === "/api/summary") {
      const subject = url.searchParams.get("subject") ?? "";
      return json({ subject, heartbeats: 3, first: 1699952400, last: 1699966050, imports: 1, rejects: 0, counts: {} });
    }
    if (url.pathname === "/api/durations") return json({ subject: "alpha", tz: "UTC", engines: [] });
    if (url.pathname === "/api/cohort") return json(COHORT);
    if (url.pathname === "/api/cohort/outliers")
      return json({ note: "An outlier is unusual.", limit: 3.5, min_subjects: 8, columns: [] });
    return json(HEALTH);
  });
  return { api, seen };
}

const cohortRequests = (seen: string[]) => seen.filter((path) => path.startsWith("/api/cohort"));

it("does not ask for the cohort until the viewer opens it, and not again when they come back", async () => {
  const { api, seen } = cohortAppApi();
  render(<App api={api} tz="UTC" />);
  await screen.findByText(/timeline of alpha/);
  expect(cohortRequests(seen)).toEqual([]);
  expect(screen.queryByRole("heading", { name: "Cohort" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Cohort" }));
  expect(screen.getByRole("button", { name: "Cohort" }).getAttribute("aria-current")).toBe("page");
  // `beta` is also an option of the overview's picker, so the row is found by its button.
  await screen.findByRole("button", { name: "Open the overview of beta" });
  const asked = cohortRequests(seen).length;
  expect(asked).toBeGreaterThan(0);

  // Away and back: still mounted and out of sight in between, and nothing is asked for again.
  fireEvent.click(screen.getByRole("button", { name: "Overview" }));
  expect(screen.getByRole("heading", { name: "Cohort", hidden: true }).closest("[hidden]")).not.toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Cohort" }));
  expect(screen.getByRole("heading", { name: "Cohort" }).closest("[hidden]")).toBeNull();
  expect(cohortRequests(seen)).toHaveLength(asked);
});

it("shows the overview of the subject a row of the cohort opens, and again after the viewer picked another", async () => {
  const { api } = cohortAppApi();
  render(<App api={api} tz="UTC" />);
  await screen.findByText(/timeline of alpha/);
  const picker = () => screen.getByRole("combobox", { name: "Subject" }) as HTMLSelectElement;
  expect(picker().value).toBe("alpha");

  fireEvent.click(screen.getByRole("button", { name: "Cohort" }));
  fireEvent.click(await screen.findByRole("button", { name: "Open the overview of beta" }));
  expect(screen.getByRole("button", { name: "Overview" }).getAttribute("aria-current")).toBe("page");
  expect(picker().closest("[hidden]")).toBeNull();
  expect(picker().value).toBe("beta");
  expect(await screen.findByText(/timeline of beta/)).toBeTruthy();

  // The viewer picks alpha by hand and asks the cohort for beta once more: beta it is.
  fireEvent.change(picker(), { target: { value: "alpha" } });
  expect(picker().value).toBe("alpha");
  fireEvent.click(screen.getByRole("button", { name: "Cohort" }));
  fireEvent.click(screen.getByRole("button", { name: "Open the overview of beta" }));
  expect(picker().value).toBe("beta");
});

const DEMO = {
  synthetic: true as const,
  note: "Made by heartline synth.",
  tz: "UTC",
  subjects: [],
  observed: "run-observed",
  predicted: "run-predicted",
  requests: 0,
};

it("shows a banner above every view of the demo, with the way back to its home page", async () => {
  render(<App api={cohortAppApi().api} tz="UTC" demo={DEMO} />);
  const banner = screen.getByLabelText("About this demo");
  expect(banner.textContent).toContain("Demo data, synthetic: this is not a real person's time.");
  expect(banner.textContent).toContain("Made by heartline synth.");
  const link = screen.getByRole("link", { name: "Back to the demo's home page" });
  expect(link.getAttribute("href")).toBe("../index.html");
  for (const view of ["Runs", "Cohort", "Overview"]) {
    fireEvent.click(screen.getByRole("button", { name: view }));
    expect(screen.getByLabelText("About this demo")).toBe(banner);
  }
  await screen.findByText(/timeline of alpha/);
});

it("has no banner when it is not the demo", () => {
  render(<App api={appApi().api} tz="UTC" />);
  expect(screen.queryByLabelText("About this demo")).toBeNull();
});
