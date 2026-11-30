import { describe, expect, it } from "vitest";
import { ApiError, describeFailure, unwrap } from "./errors";
import { fakeApi, json } from "../testing";

const response = (status: number, statusText = "") => new Response(null, { status, statusText });

describe("describeFailure", () => {
  it("gives a 400's reason as it is", () => {
    expect(describeFailure({ detail: "unknown engine 'nope'" }, response(400))).toBe(
      "unknown engine 'nope'",
    );
  });

  it("names the parameter and the problem of a 422, without the `query` part of the location", () => {
    const error = {
      detail: [
        { loc: ["query", "limit"], msg: "Input should be greater than or equal to 4" },
        { loc: ["query", "since"], msg: "Input should be a valid number" },
      ],
    };
    expect(describeFailure(error, response(422))).toBe(
      "limit: Input should be greater than or equal to 4; since: Input should be a valid number",
    );
  });

  it("falls back to the status for anything else", () => {
    expect(describeFailure(undefined, response(503, "Service Unavailable"))).toBe(
      "The API answered 503 Service Unavailable.",
    );
    expect(describeFailure({ detail: [] }, response(500, "Internal Server Error"))).toBe(
      "The API answered 500 Internal Server Error.",
    );
  });
});

describe("unwrap", () => {
  it("returns the data of an answer", async () => {
    const api = fakeApi(() => json({ subjects: [{ subject: "demo", heartbeats: 11, first: 1, last: 2 }] }));
    expect(await unwrap(api.GET("/api/subjects"))).toEqual({
      subjects: [{ subject: "demo", heartbeats: 11, first: 1, last: 2 }],
    });
  });

  it("throws the API's reason for a refusal", async () => {
    const api = fakeApi(() => json({ detail: "no heartbeats for subject 'x'" }, 404));
    await expect(unwrap(api.GET("/api/summary", { params: { query: { subject: "x" } } }))).rejects.toThrow(
      new ApiError("no heartbeats for subject 'x'"),
    );
  });

  it("throws one sentence for a server that cannot be reached", async () => {
    const api = fakeApi(() => {
      throw new TypeError("fetch failed");
    });
    await expect(unwrap(api.GET("/api/subjects"))).rejects.toThrow(
      "The API cannot be reached. Is `heartline serve` running?",
    );
  });
});
