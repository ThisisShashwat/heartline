import { Suspense, lazy } from "react";
import type { Api } from "./api/client";
import { ApiStatus } from "./ApiStatus";
import { Overview } from "./overview/Overview";

// ECharts is most of the app's size, so the timeline is its own chunk and the overview is up before
// the chart's code has arrived.
const Timeline = lazy(() => import("./timeline/Timeline").then((m) => ({ default: m.Timeline })));

export function App({ api, tz }: { api: Api; tz: string }) {
  return (
    <main>
      <h1>heartline</h1>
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
      <footer>
        <ApiStatus api={api} />
      </footer>
    </main>
  );
}
