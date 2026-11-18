import type { Api } from "./api/client";
import { describeHealth, loadHealth } from "./health";
import { Async } from "./Async";
import { useLoad } from "./useLoad";

/** One line saying which versions the API runs, or why it cannot be reached. */
export function ApiStatus({ api }: { api: Api }) {
  const health = useLoad(() => loadHealth(api), [api]);
  return (
    <Async state={health}>
      {(state) =>
        state.kind === "ok" ? (
          <p className="muted">{describeHealth(state.health)}</p>
        ) : (
          <p role="alert">{state.message}</p>
        )
      }
    </Async>
  );
}
