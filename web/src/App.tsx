import { useEffect, useState } from "react";
import type { Api } from "./api/client";
import { describeHealth, loadHealth, type HealthState } from "./health";

export function App({ api }: { api: Api }) {
  const [health, setHealth] = useState<HealthState | null>(null);

  useEffect(() => {
    let current = true;
    void loadHealth(api).then((state) => {
      if (current) setHealth(state);
    });
    return () => {
      current = false;
    };
  }, [api]);

  return (
    <main>
      <h1>heartline</h1>
      {health === null && <p>Connecting to the API…</p>}
      {health?.kind === "ok" && <p>{describeHealth(health.health)}</p>}
      {health?.kind === "error" && <p role="alert">{health.message}</p>}
    </main>
  );
}
