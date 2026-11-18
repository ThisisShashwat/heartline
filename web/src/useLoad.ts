import { useEffect, useState } from "react";

export type Load<T> =
  | { kind: "loading" }
  | { kind: "ok"; data: T }
  | { kind: "error"; message: string };

/** What a load that keeps its last answer says: that answer, whether another is on its way and
 * the reason the last request failed. */
export interface Refresh<T> {
  data: T | null;
  pending: boolean;
  error: string | null;
}

/** Like `useLoad`, but the answer before stays in `data` while the next one loads or fails, so a
 * chart the viewer is zooming does not vanish and come back. An answer that arrives after `deps`
 * changed again is dropped, as in `useLoad`. */
export function useRefresh<T>(load: () => Promise<T>, deps: readonly unknown[]): Refresh<T> {
  const [state, setState] = useState<Refresh<T>>({ data: null, pending: true, error: null });
  useEffect(() => {
    let current = true;
    setState((before) => ({ ...before, pending: true }));
    load().then(
      (data) => current && setState({ data, pending: false, error: null }),
      (error: unknown) =>
        current &&
        setState((before) => ({
          ...before,
          pending: false,
          error: error instanceof Error ? error.message : String(error),
        })),
    );
    return () => {
      current = false;
    };
    // As in `useLoad`: `deps` decides when to run `load` again.
  }, deps);
  return state;
}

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
