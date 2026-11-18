import createClient from "openapi-fetch";
import type { paths } from "./schema";

/** A client whose paths, parameters and answers are the API's own, from its OpenAPI schema.
 * `baseUrl` is empty in the browser (the origin that served the page); a test gives one, because
 * a relative URL is not a URL outside a browser. */
export function createApi(baseUrl = "", fetch?: typeof globalThis.fetch) {
  return createClient<paths>({ baseUrl, fetch });
}

export type Api = ReturnType<typeof createApi>;
