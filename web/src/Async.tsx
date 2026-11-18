import type { ReactNode } from "react";
import type { Load } from "./useLoad";

/** What a load shows until it has an answer: a note while it runs, the reason when it failed. */
export function Async<T>({ state, children }: { state: Load<T>; children: (data: T) => ReactNode }) {
  if (state.kind === "loading") return <p className="muted">Loading…</p>;
  if (state.kind === "error") return <p role="alert">{state.message}</p>;
  return <>{children(state.data)}</>;
}
