import type { components } from "../api/schema";
import { Async } from "../Async";
import { scrollable } from "../scrollable";
import type { Load } from "../useLoad";
import { breakdownRows, pickEngine } from "./model";

type Durations = components["schemas"]["Durations"];
type EngineDurations = components["schemas"]["EngineDurations"];

export const COLUMNS = ["project", "language", "category", "editor", "operating_system"] as const;

/** An engine's credit split by one heartbeat column. The rows are the engine's own groups, so they
 * need not add up to its total: its `grouping` sentence says why and is shown under the table.
 * The choice of column stays on screen while a new split loads. */
export function Breakdown({
  state,
  engine,
  column,
  onColumn,
}: {
  state: Load<Durations>;
  engine: string;
  column: string;
  onColumn: (column: string) => void;
}) {
  return (
    <section aria-labelledby="breakdown-title">
      <h2 id="breakdown-title">Breakdown</h2>
      <label>
        Split by{" "}
        <select value={column} onChange={(event) => onColumn(event.target.value)}>
          {COLUMNS.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <Async state={state}>
        {(data) => {
          const chosen = pickEngine(data, engine);
          return chosen && <BreakdownTable engine={chosen} column={column} />;
        }}
      </Async>
    </section>
  );
}

function BreakdownTable({ engine, column }: { engine: EngineDurations; column: string }) {
  const rows = breakdownRows(engine, column);
  return (
    <>
      {rows.length === 0 ? (
        <p className="muted">No heartbeats.</p>
      ) : (
        <div className="table-scroll" ref={scrollable("Breakdown")}>
          <table aria-labelledby="breakdown-title">
            <thead>
              <tr>
                <th>{column}</th>
                <th className="num">Credited</th>
                <th className="num">Heartbeats</th>
                <th aria-label="Share of the most credited row" />
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  <td className="num">{row.credited}</td>
                  <td className="num">{row.heartbeats}</td>
                  <td className="meter-cell">
                    <span className="meter">
                      <span style={{ width: `${row.width * 100}%` }} />
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted">
        {engine.engine}: {engine.grouping}
      </p>
    </>
  );
}
