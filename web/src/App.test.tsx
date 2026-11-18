import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { App } from "./App";
import { fakeApi, json } from "./testing";

afterEach(cleanup);

it("shows the overview and, under it, the versions the API runs", async () => {
  const api = fakeApi((url) =>
    url.pathname === "/api/subjects"
      ? json([])
      : json({ status: "ok", heartline_version: "0.1.0", duckdb_version: "2.0.0", schema_version: 3 }),
  );
  render(<App api={api} tz="UTC" />);
  expect(screen.getByRole("heading", { name: "heartline" })).toBeTruthy();
  expect(await screen.findByText(/No heartbeats are stored yet/)).toBeTruthy();
  expect(await screen.findByText("heartline 0.1.0 · DuckDB 2.0.0 · schema 3")).toBeTruthy();
});
