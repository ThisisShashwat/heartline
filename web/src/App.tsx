import { Suspense, lazy, useState } from "react";
import type { Api } from "./api/client";
import { ApiStatus } from "./ApiStatus";
import { Cohort } from "./cohort/Cohort";
import type { DemoMeta } from "./demo/answer";
import { DemoBanner } from "./demo/DemoBanner";
import { Overview } from "./overview/Overview";
import { Runs } from "./runs/Runs";

// ECharts is most of the app's size, so the timeline is its own chunk and the overview is up before
// the chart's code has arrived.
const Timeline = lazy(() => import("./timeline/Timeline").then((m) => ({ default: m.Timeline })));

const VIEWS = [
  { id: "overview", label: "Overview" },
  { id: "runs", label: "Runs" },
  { id: "cohort", label: "Cohort" },
] as const;

type ViewId = (typeof VIEWS)[number]["id"];

/** `demo` is given by the static demo (web/src/demo), which has a link back to its home page above every view. */
export function App({ api, tz, demo }: { api: Api; tz: string; demo?: DemoMeta }) {
  const [view, setView] = useState<ViewId>("overview");
  // The cohort view reads every subject, about half a second each, so it is not asked for until
  // the viewer first opens it. From then on it stays mounted like the others.
  const [cohortOpened, setCohortOpened] = useState(false);
  // The subject a row of the cohort asked the overview to show. A new object each time, so asking
  // for the subject the overview already shows, after the viewer picked another, still counts.
  const [requested, setRequested] = useState<{ subject: string } | null>(null);
  const show = (id: ViewId) => {
    if (id === "cohort") setCohortOpened(true);
    setView(id);
  };
  const open = (subject: string) => {
    setRequested({ subject });
    setView("overview");
  };
  return (
    <main>
      <a className="skip" href="#content">
        Skip to the view
      </a>
      {demo && <DemoBanner />}
      <h1>heartline</h1>
      <nav aria-label="Views">
        {VIEWS.map((v) => (
          <button
            key={v.id}
            type="button"
            aria-current={v.id === view ? "page" : undefined}
            onClick={() => show(v.id)}
          >
            {v.label}
          </button>
        ))}
      </nav>
      {/* The views stay mounted and all but one are hidden, so going to the runs and back keeps the
          subject and the zoom the viewer had, and asks for nothing again. The skip link lands on
          the box around them, which is why it takes focus without being a stop of its own. */}
      <div id="content" tabIndex={-1}>
        <div hidden={view !== "overview"}>
          <Overview
            api={api}
            tz={tz}
            requested={requested}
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
        {cohortOpened && (
          <div hidden={view !== "cohort"}>
            <Cohort api={api} tz={tz} onOpen={open} />
          </div>
        )}
      </div>
      <footer>
        <ApiStatus api={api} />
      </footer>
    </main>
  );
}
