import { vi } from "vitest";
import { createApi } from "./api/client";
import type { components } from "./api/schema";

type EngineDurations = components["schemas"]["EngineDurations"];
type Group = components["schemas"]["Group"];

/** An API client whose every request is answered by `answer`, so a test needs no server. A relative
 * URL is not a URL outside a browser, hence the made-up origin. */
export function fakeApi(answer: (url: URL) => Response | Promise<Response>) {
  const fetch = async (request: Request | string | URL) => {
    const url = new URL(request instanceof Request ? request.url : request);
    return answer(url);
  };
  return createApi("http://heartline.test", fetch as typeof globalThis.fetch);
}

/** jsdom has no canvas and logs "not implemented" each time ECharts asks for one to measure text.
 * ECharts copes with none, so a test that draws a chart says so once and gets no noise. */
export function withoutCanvas() {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(() => null);
}

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** A group of an engine's answer: the value of each `group_by` column, the credit and the count. */
export function group(
  values: Record<string, string | null>,
  credited_s: number,
  heartbeats: number,
): Group {
  return { group: values, heartbeats, credited_s, server_s: Math.round(credited_s), lost_s: 0 };
}

/** One engine of a `/api/durations` answer, with a total of `total_s` over 11 heartbeats. */
export function engine(name: string, groups: Group[], total_s = 0): EngineDurations {
  return {
    engine: name,
    fidelity: "reference-sql",
    description: `${name} credits time`,
    grouping: `${name} groups do not add up.`,
    timeout_s: 120,
    total: { heartbeats: 11, credited_s: total_s, server_s: Math.round(total_s), lost_s: 12900 },
    group_by: [],
    groups,
  };
}
