import { Suspense, lazy, useState } from "react";
import type { Api } from "./api/client";
import { ApiStatus } from "./ApiStatus";
import { Overview } from "./overview/Overview";
import { Runs } from "./runs/Runs";

// ECharts is most of the app's size, so the timeline is its own chunk and the overview is up before
// the chart's code has arrived.
const Timeline = lazy(() => import("./timeline/Timeline").then((m) => ({ default: m.Timeline })));

const VIEWS = [
  { id: "overview", label: "Overview" },
  { id: "runs", label: "Runs" },
] as const;

type ViewId = (typeof VIEWS)[number]["id"];

export function App({ api, tz }: { api: Api; tz: string }) {
  const [view, setView] = useState<ViewId>("overview");
  return (
    <main>
      <h1>heartline</h1>
      <nav aria-label="Views">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            aria-current={v.id === view ? "page" : undefined}
            onClick={() => setView(v.id)}
          >
            {v.label}
          </button>
        ))}
      </nav>
      {/* Both stay mounted and the other is hidden, so going to the runs and back keeps the subject
          and the zoom the viewer had, and asks for nothing again. */}
      <div hidden={view !== "overview"}>
        <Overview
          api={api}
          tz={tz}
          sections={({ subject, engine, onEngine }) => (
            <Suspense fallback={<p className="muted">Loading the timeline…</p>}>
              <Timeline
                api={api}
                subject={subject.subject}
                first={subject.first}
                last={subject.last}
                tz={tz}
                engine={engine}
                onEngine={onEngine}
              />
            </Suspense>
          )}
        />
      </div>
      <div hidden={view !== "runs"}>
        <Runs api={api} tz={tz} />
      </div>
      <footer>
        <ApiStatus api={api} />
      </footer>
    </main>
  );
}
