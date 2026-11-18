export class ApiError extends Error {}

const UNREACHABLE = "The API cannot be reached. Is `heartline serve` running?";

interface Failure {
  detail?: unknown;
}

/** The sentence for a failed answer. The API gives a 400 as `{"detail": "<reason>"}`, the
 * reason being what the command line would print, and a 422 as a list of what was wrong with
 * which parameter; anything else is its status. */
export function describeFailure(error: unknown, response: Response): string {
  const detail = (error as Failure | undefined)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const reasons = detail.map((d: { loc?: unknown[]; msg?: string }) =>
      `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? "invalid"}`,
    );
    if (reasons.length > 0) return reasons.join("; ");
  }
  return `The API answered ${response.status} ${response.statusText}.`;
}

/** What an `openapi-fetch` call answered, or an `ApiError` that says in a sentence what went
 * wrong: the server cannot be reached, or it refused with a reason. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await call;
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  if (result.data !== undefined) return result.data;
  throw new ApiError(describeFailure(result.error, result.response));
}
