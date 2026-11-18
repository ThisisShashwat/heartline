import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "./App";
import { fakeApi, json } from "./testing";

afterEach(cleanup);

describe("App", () => {
  it("shows that it is connecting, then the versions the API reports", async () => {
    const api = fakeApi(() =>
      json({ status: "ok", heartline_version: "0.1.0", duckdb_version: "2.0.0", schema_version: 3 }),
    );
    render(<App api={api} />);
    expect(screen.getByText("Connecting to the API…")).toBeTruthy();
    expect(await screen.findByText("heartline 0.1.0 · DuckDB 2.0.0 · schema 3")).toBeTruthy();
    expect(screen.queryByText("Connecting to the API…")).toBeNull();
  });

  it("shows an alert when the API cannot be reached", async () => {
    const api = fakeApi(() => {
      throw new TypeError("fetch failed");
    });
    render(<App api={api} />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("The API cannot be reached. Is `heartline serve` running?");
  });
});
