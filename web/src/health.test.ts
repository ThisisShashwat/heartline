import { describe, expect, it } from "vitest";
import { describeHealth, loadHealth } from "./health";
import { fakeApi, json } from "./testing";

const HEALTH = {
  status: "ok",
  heartline_version: "0.1.0",
  duckdb_version: "2.0.0",
  schema_version: 3,
} as const;

describe("loadHealth", () => {
  it("returns what the API answered and asks /api/health", async () => {
    const seen: string[] = [];
    const api = fakeApi((url) => {
      seen.push(url.pathname);
      return json(HEALTH);
    });
    expect(await loadHealth(api)).toEqual({ kind: "ok", health: HEALTH });
    expect(seen).toEqual(["/api/health"]);
  });

  it("turns an error status into a sentence that names it", async () => {
    const api = fakeApi(() => new Response("boom", { status: 503, statusText: "Service Unavailable" }));
    expect(await loadHealth(api)).toEqual({
      kind: "error",
      message: "The API answered 503 Service Unavailable.",
    });
  });

  it("turns a server that cannot be reached into a sentence, not an exception", async () => {
    const api = fakeApi(() => {
      throw new TypeError("fetch failed");
    });
    expect(await loadHealth(api)).toEqual({
      kind: "error",
      message: "The API cannot be reached. Is `heartline serve` running?",
    });
  });
});

describe("describeHealth", () => {
  it("names the three versions", () => {
    expect(describeHealth(HEALTH)).toBe("heartline 0.1.0 · DuckDB 2.0.0 · schema 3");
  });
});
