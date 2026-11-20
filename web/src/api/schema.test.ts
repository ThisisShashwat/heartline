// @vitest-environment node
import { readFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";
import { expect, it } from "vitest";

const read = (name: string) => readFileSync(new URL(name, import.meta.url), "utf8").replaceAll("\r\n", "\n");

it("schema.d.ts is what openapi-typescript makes of openapi.json (run `npm run generate`)", async () => {
  const generated = astToString(await openapiTS(new URL("../../openapi.json", import.meta.url)));
  const committed = read("./schema.d.ts").replace(/^\/\*\*[\s\S]*?\*\/\n/, "");
  expect(committed.trim()).toBe(generated.trim());
});

it("has a path for every endpoint the API serves", () => {
  const paths = Object.keys(JSON.parse(read("../../openapi.json")).paths);
  expect(paths).toEqual([
    "/api/health",
    "/api/subjects",
    "/api/summary",
    "/api/heartbeats",
    "/api/sessions",
    "/api/durations",
    "/api/features",
    "/api/flags",
    "/api/runs",
    "/api/runs/validation",
    "/api/cohort",
    "/api/cohort/outliers",
    "/api/cohort/flags",
  ]);
});
