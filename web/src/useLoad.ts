import { useEffect, useState } from "react";

export type Load<T> =
  | { kind: "loading" }
  | { kind: "ok"; data: T }
  | { kind: "error"; message: string };

/** Run `load` when the page first shows and again whenever `deps` change, and say where it
 * stands. An answer that arrives after the dependencies changed again is dropped, so a slow
 * request for the subject picked before cannot overwrite the one picked now. */
export function useLoad<T>(load: () => Promise<T>, deps: readonly unknown[]): Load<T> {
  const [state, setState] = useState<Load<T>>({ kind: "loading" });
  useEffect(() => {
    let current = true;
    setState({ kind: "loading" });
    load().then(
      (data) => current && setState({ kind: "ok", data }),
      (error: unknown) =>
        current &&
        setState({ kind: "error", message: error instanceof Error ? error.message : String(error) }),
    );
    return () => {
      current = false;
    };
    // `load` is a new function on every render; `deps` is what decides when to run it again.
  }, deps);
  return state;
}
