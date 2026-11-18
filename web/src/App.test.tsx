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
  const api = fakeApi((url) => (url.pathname === "/api/subjects" ? json([]) : json(HEALTH)));
  render(<App api={api} tz="UTC" />);
  expect(screen.getByRole("heading", { name: "heartline" })).toBeTruthy();
  expect(await screen.findByText(/No heartbeats are stored yet/)).toBeTruthy();
  expect(await screen.findByText("heartline 0.1.0 · DuckDB 2.0.0 · schema 3")).toBeTruthy();
});

const SUBJECT = { subject: "demo", heartbeats: 11, first: 1699952400, last: 1699966050 };
const SUMMARY = { ...SUBJECT, imports: 1, rejects: 0, counts: {} };

function appApi() {
  const subjectRequests: string[] = [];
  const api = fakeApi((url) => {
    if (url.pathname === "/api/subjects") {
      subjectRequests.push(url.pathname);
      return json([SUBJECT]);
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
    if (url.pathname === "/api/subjects") return json(subjects);
    if (url.pathname === "/api/summary") return json(summary);
    if (url.pathname === "/api/durations") return json({ subject: "demo", tz: "UTC", engines: [] });
    return json(HEALTH);
  });
  render(<App api={api} tz="Asia/Kolkata" />);
  expect(
    await screen.findByText("timeline of demo from 1699952400 to 1699966050 on hackatime in Asia/Kolkata"),
  ).toBeTruthy();
});
