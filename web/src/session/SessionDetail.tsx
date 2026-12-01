import { useEffect, useRef } from "react";
import type { Api } from "../api/client";
import { unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { Async } from "../Async";
import { scrollable } from "../scrollable";
import { useLoad } from "../useLoad";
import { EVIDENCE_LIMIT, featureRows, flagGroups, sessionFacts, type FlagSection } from "./model";

type SessionMetrics = components["schemas"]["SessionMetrics"];
type EngineUsed = components["schemas"]["EngineUsed"];

export interface SessionDetailProps {
  api: Api;
  subject: string;
  session: SessionMetrics;
  engines: readonly EngineUsed[];
  /** The gap that ended sessions in the answer `session` came from: the number means nothing at another. */
  thresholdS: number;
  tz: string;
  onClose: () => void;
}

/** One session: its metrics (already in hand), its flags with their evidence and its features. The
 * flags and features are asked for when the session is chosen, by its number. */
export function SessionDetail({ api, subject, session, engines, thresholdS, tz, onClose }: SessionDetailProps) {
  const number = session.session;
  const flags = useLoad(
    () =>
      unwrap(
        api.GET("/api/flags", {
          params: { query: { subject, session: number, threshold: thresholdS, limit: EVIDENCE_LIMIT } },
        }),
      ),
    [api, subject, number, thresholdS],
  );
  const features = useLoad(
    () =>
      unwrap(
        api.GET("/api/features", {
          params: { query: { subject, session: number, threshold: thresholdS, tz } },
        }),
      ),
    [api, subject, number, thresholdS, tz],
  );
  // Choosing a session puts the keyboard at its heading: the detail is above the table whose button
  // chose it, so without this a viewer who cannot see the page would have to tab back to find it.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), [number]);
  return (
    <section aria-labelledby="session-title" className="session-detail">
      <h3 id="session-title" ref={heading} tabIndex={-1}>
        Session {number}
      </h3>
      <button type="button" onClick={onClose}>
        Close session {number}
      </button>
      <dl className="facts">
        {sessionFacts(session, engines, tz).map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>
      <h4>Flags</h4>
      <Async state={flags}>
        {(answer) => (
          <>
            <p className="muted">{answer.note}</p>
            {flagGroups(answer, tz).map((group) => (
              <section key={group.role} aria-labelledby={`flag-group-${group.role}`} className="flag-group">
                <h5 id={`flag-group-${group.role}`}>{group.title}</h5>
                <p className="muted">
                  {group.what} {group.withEvidence} of {group.flags.length} flags here have evidence in this session.
                </p>
                {group.flags.map((flag) => (
                  <FlagArticle key={flag.id} flag={flag} tz={tz} />
                ))}
              </section>
            ))}
          </>
        )}
      </Async>
      <h4>Features</h4>
      <Async state={features}>
        {(answer) => (
          <div className="table-scroll" ref={scrollable(`Features of session ${number}`)}>
            <table aria-label={`Features of session ${number}`}>
              <thead>
                <tr>
                  <th>Feature</th>
                  <th className="num">Value</th>
                  <th>Definition</th>
                </tr>
              </thead>
              <tbody>
                {featureRows(answer.features).map((row) => (
                  <tr key={row.name}>
                    <th scope="row">
                      <code>{row.name}</code>
                    </th>
                    <td className="num">{row.value}</td>
                    <td>{row.definition}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </section>
  );
}

/** One flag: what its rows show, what else could explain them, the unit it counts in and where to
 * look next, then the evidence. */
function FlagArticle({ flag, tz }: { flag: FlagSection; tz: string }) {
  return (
    <article className="flag">
      <h6>
        <code>{flag.id}</code>: {flag.summary}
      </h6>
      <p>{flag.description}</p>
      <p className="muted">Could also be: {flag.caveat}</p>
      <p className="muted">
        Counted in {flag.unit}s.{flag.lookNext !== "" && <> What to look at next: {flag.lookNext}</>}
      </p>
      {flag.rows.length > 0 && (
        <div className="table-scroll" ref={scrollable(`Evidence of ${flag.id}`)}>
          <table aria-label={`Evidence of ${flag.id}`}>
            <thead>
              <tr>
                <th>Time ({tz})</th>
                <th className="num">Value</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {flag.rows.map((row, n) => (
                <tr key={n}>
                  <td>{row.time}</td>
                  <td className="num">{row.value}</td>
                  <td>{row.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {flag.hidden !== null && <p className="muted">{flag.hidden}</p>}
    </article>
  );
}
