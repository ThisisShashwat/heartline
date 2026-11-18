import type { Api } from "./api/client";
import type { components } from "./api/schema";

export type Health = components["schemas"]["Health"];

export type HealthState =
  | { kind: "ok"; health: Health }
  | { kind: "error"; message: string };

/** Ask the API whether it is up. A server that cannot be reached and one that answers with an
 * error both come back as an `error` state with a sentence for the person looking, never as a
 * thrown exception. */
export async function loadHealth(api: Api): Promise<HealthState> {
  try {
    const { data, response } = await api.GET("/api/health");
    if (data) return { kind: "ok", health: data };
    return { kind: "error", message: `The API answered ${response.status} ${response.statusText}.` };
  } catch {
    return { kind: "error", message: "The API cannot be reached. Is `heartline serve` running?" };
  }
}

export function describeHealth(health: Health): string {
  return `heartline ${health.heartline_version} · DuckDB ${health.duckdb_version} · schema ${health.schema_version}`;
}
