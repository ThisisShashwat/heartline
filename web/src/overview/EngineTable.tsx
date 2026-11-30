import type { components } from "../api/schema";
import { scrollable } from "../scrollable";
import { engineRows } from "./model";

type Durations = components["schemas"]["Durations"];

/** The time each engine credits over the whole of a subject, side by side. They disagree, and
 * why is the point of the tool, so each engine's trust label and rule stay next to its numbers. */
export function EngineTable({ durations }: { durations: Durations }) {
  const rows = engineRows(durations);
  return (
    <section aria-labelledby="engines-title">
      <h2 id="engines-title">Credited time by engine</h2>
      <div className="table-scroll" ref={scrollable("Credited time by engine")}>
        <table aria-labelledby="engines-title">
          <thead>
            <tr>
              <th>Engine</th>
              <th>Trust</th>
              <th className="num">Timeout</th>
              <th className="num">Credited</th>
              <th className="num">Hours</th>
              <th className="num">Server seconds</th>
              <th className="num">Lost to gaps</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.engine}>
                <th scope="row">{row.engine}</th>
                <td>{row.fidelity}</td>
                <td className="num">{row.timeout}</td>
                <td className="num">{row.credited}</td>
                <td className="num">{row.hours}</td>
                <td className="num">{row.server}</td>
                <td className="num">{row.lost}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>What each engine does</summary>
        <dl>
          {rows.map((row) => (
            <div key={row.engine}>
              <dt>{row.engine}</dt>
              <dd>{row.description}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}
