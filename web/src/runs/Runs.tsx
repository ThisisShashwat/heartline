import { useState } from "react";
import type { Api } from "../api/client";
import { unwrap } from "../api/errors";
import type { components } from "../api/schema";
import { Async } from "../Async";
import { scrollable } from "../scrollable";
import { useLoad } from "../useLoad";
import { DEFAULT_TOLERANCE, TOLERANCES, engineOf, keyRows, labelTotals, runRows } from "./model";

type Subject = components["schemas"]["Subject"];
type RunsValidation = components["schemas"]["RunsValidation"];

export interface RunsProps {
  api: Api;
  tz: string;
}

/** The saved runs, each with what Hackatime recorded in its window against what the transcripts
 * predict, and whether the `ai_session` key attributes the window's heartbeats to it. */
export function Runs({ api, tz }: RunsProps) {
  const subjects = useLoad(async () => (await unwrap(api.GET("/api/subjects"))).subjects, [api]);
  const [observed, setObserved] = useState("");
  const [predicted, setPredicted] = useState("");
  const [tolerance, setTolerance] = useState<number>(DEFAULT_TOLERANCE);
  return (
    <section aria-labelledby="runs-title">
      <h2 id="runs-title">Runs</h2>
      <p className="muted">
        Each run (<code>heartline runs load</code>) owns a window of time. The observed subject is
        what Hackatime recorded; the predicted one is what <code>heartline transcripts predict</code>{" "}
        made from the transcripts.
      </p>
      <Async state={subjects}>
        {(list) => (
          <>
            <div className="controls">
              <SubjectSelect label="Observed subject" subjects={list} value={observed} onChange={setObserved} />
              <SubjectSelect label="Predicted subject" subjects={list} value={predicted} onChange={setPredicted} />
              <label>
                Pair heartbeats within{" "}
                <select value={tolerance} onChange={(e) => setTolerance(Number(e.target.value))}>
                  {TOLERANCES.map((seconds) => (
                    <option key={seconds} value={seconds}>
                      {seconds} s
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {observed === "" || predicted === "" ? (
              <p className="muted">Choose the observed and the predicted subject to compare.</p>
            ) : (
              <Validation api={api} observed={observed} predicted={predicted} tolerance={tolerance} tz={tz} />
            )}
          </>
        )}
      </Async>
    </section>
  );
}

function SubjectSelect(props: {
  label: string;
  subjects: Subject[];
  value: string;
  onChange: (subject: string) => void;
}) {
  return (
    <label>
      {props.label}{" "}
      <select value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        <option value="">Choose…</option>
        {props.subjects.map((s) => (
          <option key={s.subject} value={s.subject}>
            {s.subject}
          </option>
        ))}
      </select>
    </label>
  );
}

interface ValidationProps {
  api: Api;
  observed: string;
  predicted: string;
  tolerance: number;
  tz: string;
}

function Validation({ api, observed, predicted, tolerance, tz }: ValidationProps) {
  const answer = useLoad(
    () => unwrap(api.GET("/api/runs/validation", { params: { query: { observed, predicted, tolerance } } })),
    [api, observed, predicted, tolerance],
  );
  return (
    <Async state={answer}>
      {(runs) =>
        runs.runs.length === 0 ? (
          <p>
            No runs are saved. Load them with <code>heartline runs load FILE</code>, FILE being the
            file of runs you keep.
          </p>
        ) : (
          <Tables runs={runs} tz={tz} />
        )
      }
    </Async>
  );
}

function Tables({ runs, tz }: { runs: RunsValidation; tz: string }) {
  const engine = engineOf(runs);
  return (
    <>
      <h3 id="runs-by-label">By label</h3>
      <div className="table-scroll" ref={scrollable("By label")}>
        <table aria-labelledby="runs-by-label">
          <thead>
            <tr>
              <th>Label</th>
              <th className="num">Runs</th>
              <th className="num">Observed credit</th>
              <th className="num">Predicted credit</th>
            </tr>
          </thead>
          <tbody>
            {labelTotals(runs, engine).map((t) => (
              <tr key={t.label}>
                <th scope="row">{t.label}</th>
                <td className="num">{t.runs}</td>
                <td className="num">{t.observed}</td>
                <td className="num">{t.predicted}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h3 id="runs-observed-predicted">
        Observed against predicted{engine === null ? "" : `, credited by ${engine}`}
      </h3>
      <div className="table-scroll" ref={scrollable("Observed against predicted, per run")}>
        <table aria-labelledby="runs-observed-predicted">
          <thead>
            <tr>
              <th>Run</th>
              <th>Label</th>
              <th>Window ({tz})</th>
              <th className="num">Observed</th>
              <th className="num">Predicted</th>
              <th className="num">Paired</th>
              <th className="num">Precision</th>
              <th className="num">Recall</th>
              <th className="num">Observed credit</th>
              <th className="num">Predicted credit</th>
            </tr>
          </thead>
          <tbody>
            {runRows(runs, engine, tz).map((r) => (
              <tr key={r.runId}>
                <th scope="row">
                  {r.runId} <span className="muted">({r.status})</span>
                </th>
                <td>{r.label}</td>
                <td className="nowrap">{r.window}</td>
                <td className="num">{r.observed}</td>
                <td className="num">{r.predicted}</td>
                <td className="num">{r.matched}</td>
                <td className="num">{r.precision}</td>
                <td className="num">{r.recall}</td>
                <td className="num">
                  {r.observedCredit}
                  <br />
                  <span className="muted nowrap">{r.observedLost}</span>
                </td>
                <td className="num">
                  {r.predictedCredit}
                  <br />
                  <span className="muted nowrap">{r.predictedLost}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">
        Heartbeats are the observed <code>ai coding</code> ones and the predicted ones, paired one to one by type and
        entity. Precision is paired over predicted and recall paired over observed; n/a is an empty side.
      </p>
      <h3 id="runs-key">Does the ai_session key attribute the window?</h3>
      <div className="table-scroll" ref={scrollable("Does the ai_session key attribute the window?")}>
        <table aria-labelledby="runs-key">
          <thead>
            <tr>
              <th>Run</th>
              <th>Run's session</th>
              <th className="num">Heartbeats</th>
              <th className="num">Same</th>
              <th className="num">Other</th>
              <th className="num">None</th>
              <th className="num">Unattributed</th>
              <th>Key</th>
            </tr>
          </thead>
          <tbody>
            {keyRows(runs).map((k) => (
              <tr key={k.runId}>
                <th scope="row">{k.runId}</th>
                <td>{k.sessionId}</td>
                <td className="num">{k.window}</td>
                <td className="num">{k.same}</td>
                <td className="num">{k.other}</td>
                <td className="num">{k.none}</td>
                <td className="num">{k.unattributed}</td>
                <td>{k.holds}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
