import { createApi } from "./api/client";

/** An API client whose every request is answered by `answer`, so a test needs no server. A relative
 * URL is not a URL outside a browser, hence the made-up origin. */
export function fakeApi(answer: (url: URL) => Response | Promise<Response>) {
  const fetch = async (request: Request | string | URL) => {
    const url = new URL(request instanceof Request ? request.url : request);
    return answer(url);
  };
  return createApi("http://heartline.test", fetch as typeof globalThis.fetch);
}

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
