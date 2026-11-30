import { type ReactNode, useEffect, useState } from "react";
import type { Api } from "../api/client";
import { unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { Async } from "../Async";
import { useLoad } from "../useLoad";
import { Breakdown } from "./Breakdown";
import { DailyBars } from "./DailyBars";
import { EngineTable } from "./EngineTable";
import { chooseSubject, pickEngine, summaryFacts } from "./model";

type Subject = components["schemas"]["Subject"];

const DEFAULT_ENGINE = "hackatime";

/** What the page has chosen, for the sections that sit under it: the subject, and the engine
 * (which they may change, since the page's engine control is the one the viewer sees). */
export interface Focus {
  subject: Subject;
  engine: string;
  onEngine: (engine: string) => void;
}

interface OverviewProps {
  api: Api;
  tz: string;
  /** More sections for the chosen subject, shown under the days and before the split. */
  sections?: (focus: Focus) => ReactNode;
  /** A subject another view asked to be shown. Each ask is a new object, so asking again for the
   * subject shown before the viewer picked another still changes it back. */
  requested?: { subject: string } | null;
}

/** The first page: pick a subject, see what each engine credits it, per day and per project. */
export function Overview({ api, tz, sections, requested }: OverviewProps) {
  const subjects = useLoad(async () => (await unwrap(api.GET("/api/subjects"))).subjects, [api]);
  const [chosen, setChosen] = useState<string | null>(requested?.subject ?? null);
  useEffect(() => {
    if (requested) setChosen(requested.subject);
  }, [requested]);
  return (
    <Async state={subjects}>
      {(list) => {
        const subject = chooseSubject(list, chosen);
        if (subject === null) {
          return (
            <p>
              No heartbeats are stored yet. Import a file with{" "}
              <code>heartline import FILE --subject NAME</code>.
            </p>
          );
        }
        return (
          <SubjectOverview
            api={api}
            tz={tz}
            subjects={list}
            subject={subject}
            onSubject={setChosen}
            sections={sections}
          />
        );
      }}
    </Async>
  );
}

interface SubjectOverviewProps {
  api: Api;
  tz: string;
  subjects: Subject[];
  subject: string;
  onSubject: (subject: string) => void;
  sections?: (focus: Focus) => ReactNode;
}

function SubjectOverview({ api, tz, subjects, subject, onSubject, sections }: SubjectOverviewProps) {
  const [engine, setEngine] = useState(DEFAULT_ENGINE);
  const [column, setColumn] = useState("project");
  const summary = useLoad(
    () => unwrap(api.GET("/api/summary", { params: { query: { subject } } })),
    [api, subject],
  );
  const byDay = useLoad(
    () => unwrap(api.GET("/api/durations", { params: { query: { subject, tz, group_by: ["day"] } } })),
    [api, subject, tz],
  );
  const byColumn = useLoad(
    () =>
      unwrap(
        api.GET("/api/durations", {
          params: { query: { subject, tz, engine: [engine], group_by: [column] } },
        }),
      ),
    [api, subject, tz, engine, column],
  );
  const engineNames = byDay.kind === "ok" ? byDay.data.engines.map((e) => e.engine) : [engine];
  const focus = subjects.find((s) => s.subject === subject);

  return (
    <>
      <div className="controls">
        <label>
          Subject{" "}
          <select value={subject} onChange={(event) => onSubject(event.target.value)}>
            {subjects.map((s) => (
              <option key={s.subject} value={s.subject}>
                {s.subject}
              </option>
            ))}
          </select>
        </label>
        <label>
          Engine{" "}
          <select value={engine} onChange={(event) => setEngine(event.target.value)}>
            {engineNames.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Async state={summary}>
        {(data) => (
          <dl className="facts">
            {summaryFacts(data, tz).map((fact) => (
              <div key={fact.label}>
                <dt>{fact.label}</dt>
                <dd>{fact.value}</dd>
              </div>
            ))}
          </dl>
        )}
      </Async>
      <Async state={byDay}>
        {(data) => {
          const chosenEngine = pickEngine(data, engine);
          return (
            <>
              <EngineTable durations={data} />
              {chosenEngine && <DailyBars engine={chosenEngine} tz={tz} />}
            </>
          );
        }}
      </Async>
      {focus && sections?.({ subject: focus, engine, onEngine: setEngine })}
      <Breakdown state={byColumn} engine={engine} column={column} onColumn={setColumn} />
    </>
  );
}
