import { useState } from "react";
import type { Api } from "../api/client";
import { unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { Async } from "../Async";
import { formatCount } from "../format";
import { scrollable } from "../scrollable";
import { useLoad, useRefresh } from "../useLoad";
import { ariaSort, cellText, flagFindingGroups, flagFindings, heading, isNumeric, nextSort, outlierLines, untested } from "./model";

type CohortAnswer = components["schemas"]["Cohort"];

export interface CohortProps {
  api: Api;
  tz: string;
  /** Show this subject's overview. */
  onOpen: (subject: string) => void;
}

/** Every subject side by side, from `/api/cohort`: a table that can be put in the order of any
 * one column, who stands out in which column, and, when asked for, where each flag found evidence.
 * A flag is evidence and an outlier is unusual compared with the rest, never a verdict. */
export function Cohort({ api, tz, onOpen }: CohortProps) {
  const [sort, setSort] = useState<string | null>(null);
  // The server builds the table once for a window and puts it in order, so a click is quick, and
  // the rows before stay on the page, dimmed, until the new order arrives.
  const table = useRefresh(
    () => unwrap(api.GET("/api/cohort", { params: { query: { tz, sort: sort ?? undefined } } })),
    [api, tz, sort],
  );
  return (
    <section aria-labelledby="cohort-title">
      <h2 id="cohort-title">Cohort</h2>
      <p className="muted">
        Every subject in the database side by side. A subject that stands out, or has evidence of a flag, is a place a
        reviewer may look and nothing more.
      </p>
      {table.error !== null && <p role="alert">{table.error}</p>}
      {table.data === null ? (
        table.error === null && (
          <p className="muted">Loading… each subject takes about half a second the first time.</p>
        )
      ) : (
        <Loaded answer={table.data} pending={table.pending} sort={sort} onSort={setSort} api={api} tz={tz} onOpen={onOpen} />
      )}
    </section>
  );
}

interface LoadedProps {
  answer: CohortAnswer;
  pending: boolean;
  sort: string | null;
  onSort: (sort: string | null) => void;
  api: Api;
  tz: string;
  onOpen: (subject: string) => void;
}

function Loaded({ answer, pending, sort, onSort, api, tz, onOpen }: LoadedProps) {
  const count = answer.rows.length;
  if (count === 0) return <p>No subject has heartbeats yet. Import a file with <code>heartline import FILE --subject NAME</code>.</p>;
  return (
    <>
      <p className="muted">
        {formatCount(count)} {count === 1 ? "subject" : "subjects"} · a session ends after{" "}
        {formatCount(answer.session_threshold_s)} s without a heartbeat · days in {answer.tz}. {answer.note} No column
        combines two flags, and nothing here ranks the subjects.
      </p>
      <div className="table-scroll" aria-busy={pending} ref={scrollable("The cohort, one row per subject")}>
        <table aria-label="The cohort, one row per subject">
          <thead>
            <tr>
              {answer.columns.map((c) => (
                <th key={c.name} scope="col" aria-sort={ariaSort(c, sort)} className={isNumeric(c) ? "num" : undefined}>
                  <button type="button" className="sort" title={c.definition} onClick={() => onSort(nextSort(sort, c.name))}>
                    {heading(c.name)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {answer.rows.map((row) => {
              const subject = String(row.subject);
              return (
                <tr key={subject}>
                  {answer.columns.map((c) =>
                    c.name === "subject" ? (
                      <th key={c.name} scope="row">
                        <button
                          type="button"
                          className="link"
                          aria-label={`Open the overview of ${subject}`}
                          onClick={() => onOpen(subject)}
                        >
                          {subject}
                        </button>
                      </th>
                    ) : (
                      <td key={c.name} className={isNumeric(c) ? "num nowrap" : "nowrap"}>
                        {cellText(c, row[c.name], tz)}
                      </td>
                    ),
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <details>
        <summary>What each column is</summary>
        <dl className="definitions">
          {answer.columns.map((c) => (
            <div key={c.name}>
              <dt>
                <code>{c.name}</code>
              </dt>
              <dd>{c.definition}</dd>
            </div>
          ))}
        </dl>
      </details>
      <Outliers api={api} tz={tz} subjects={count} />
      <FlagEvidence api={api} tz={tz} />
    </>
  );
}

/** Who stands out. Asked for only when there are two subjects or more: a cohort of one has no rest
 * to be unusual against, which is a sentence and not an error. */
function Outliers({ api, tz, subjects }: { api: Api; tz: string; subjects: number }) {
  return (
    <>
      <h3>Who stands out</h3>
      {subjects < 2 ? (
        <p className="muted">
          An outlier is unusual compared with the rest of a cohort, and this database has one subject. Import more
          subjects.
        </p>
      ) : (
        <OutlierList api={api} tz={tz} />
      )}
    </>
  );
}

function OutlierList({ api, tz }: { api: Api; tz: string }) {
  const answer = useLoad(() => unwrap(api.GET("/api/cohort/outliers", { params: { query: { tz } } })), [api, tz]);
  return (
    <Async state={answer}>
      {(found) => {
        const lines = outlierLines(found, tz);
        const skipped = untested(found);
        const untestedCount = skipped.reduce((sum, s) => sum + s.columns.length, 0);
        return (
          <>
            <p className="muted">{found.note}</p>
            {lines.length > 0 ? (
              <ul>
                {lines.map((line) => (
                  <li key={`${line.column}/${line.subject}`}>{line.text}</li>
                ))}
              </ul>
            ) : (
              <p>
                {untestedCount === found.columns.length
                  ? "No outlier is reported: no column has an outlier test, and the reasons are below."
                  : `No subject is beyond a robust z of ${found.limit} in ${untestedCount === 0 ? "any column" : "any of the columns that have an outlier test"}.`}
              </p>
            )}
            {untestedCount > 0 && (
              <details open={lines.length === 0}>
                <summary>
                  {untestedCount} of {found.columns.length} columns have no outlier test
                </summary>
                <ul>
                  {skipped.map((s) => (
                    <li key={s.note}>
                      {s.note}: {s.columns.map(heading).join(", ")}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </>
        );
      }}
    </Async>
  );
}

/** Where each flag found evidence, with what else could explain it. It reads every subject again,
 * so it waits to be asked for. */
function FlagEvidence({ api, tz }: { api: Api; tz: string }) {
  const [asked, setAsked] = useState(false);
  return (
    <>
      <h3>Where each flag found evidence</h3>
      {asked ? (
        <FlagList api={api} tz={tz} />
      ) : (
        <p>
          <button type="button" onClick={() => setAsked(true)}>
            Show the flag evidence
          </button>{" "}
          <span className="muted">Each subject takes about half a second.</span>
        </p>
      )}
    </>
  );
}

function FlagList({ api, tz }: { api: Api; tz: string }) {
  const answer = useLoad(() => unwrap(api.GET("/api/cohort/flags", { params: { query: { tz } } })), [api, tz]);
  return (
    <Async state={answer}>
      {(found) => (
        <>
          <p className="muted">{found.note}</p>
          {flagFindingGroups(flagFindings(found)).map((group) => (
            <section key={group.role} aria-labelledby={`finding-group-${group.role}`}>
              <h4 id={`finding-group-${group.role}`}>{group.title}</h4>
              <p className="muted">{group.what}</p>
              {group.findings.map((flag) => (
                <div key={flag.id} className="flag-finding">
                  <h5>
                    <code>{flag.id}</code>
                  </h5>
                  <p>{flag.description}</p>
                  <p className="muted">Could also be: {flag.caveat}</p>
                  <p className="muted">
                    Counted in {flag.unit}s.{flag.lookNext !== "" && <> What to look at next: {flag.lookNext}</>}
                  </p>
                  {flag.subjects.length === 0 ? (
                    <p className="muted">No subject has evidence of this flag.</p>
                  ) : (
                    <ul>
                      {flag.subjects.map((s) => (
                        <li key={s.subject}>
                          {s.subject}
                          {s.label !== null && ` (${s.label})`}: {s.evidence}, {s.credited} credited inside by Hackatime
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </section>
          ))}
        </>
      )}
    </Async>
  );
}
