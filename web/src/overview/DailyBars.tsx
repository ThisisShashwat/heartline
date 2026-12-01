import { useRef, useState, type KeyboardEvent } from "react";
import type { components } from "../api/schema";
import { scrollable } from "../scrollable";
import { dailyBars, dayAfterKey, tallestDay } from "./model";

type EngineDurations = components["schemas"]["EngineDurations"];

/** The name of the chart, and the start of its table's: a reader who meets one knows the other. */
const DAYS_LABEL = "Credited time per day";
const HINT = "Left and right arrows, Home and End move between the days.";

/** One column per calendar day, grown from a single baseline. A day with no credit is a short
 * faint tick and not a gap, so a quiet day reads as quiet. The columns are one stop of the keyboard
 * (a roving tabindex: the arrows, Home and End move between days, and each has a tooltip on hover or
 * focus), so a month is not thirty Tab presses, and the numbers are in the table below for anyone
 * who cannot see the chart. */
export function DailyBars({ engine, tz }: { engine: EngineDurations; tz: string }) {
  const bars = dailyBars(engine);
  const first = bars[0];
  const last = bars[bars.length - 1];
  const tallest = tallestDay(bars);
  const [chosen, setChosen] = useState(0);
  const days = useRef<(HTMLLIElement | null)[]>([]);
  // another engine or subject can have fewer days than the one the keyboard was on
  const here = Math.min(chosen, Math.max(0, bars.length - 1));
  const onKeyDown = (event: KeyboardEvent<HTMLOListElement>) => {
    const to = dayAfterKey(event.key, here, bars.length);
    if (to === null) return;
    event.preventDefault();
    setChosen(to);
    days.current[to]?.focus();
  };
  return (
    <section aria-labelledby="days-title">
      <h2 id="days-title">Credited time per day</h2>
      {first === undefined || last === undefined || tallest === null ? (
        <p className="muted">No heartbeat has credit to show.</p>
      ) : (
        <>
          <p className="muted">
            {engine.engine}, days read in {tz}. Longest day: {tallest.label}, {tallest.credited}.
          </p>
          <div className="bar-chart">
            <ol className="bars" aria-label={DAYS_LABEL} aria-describedby="days-hint" onKeyDown={onKeyDown}>
              {bars.map((bar, n) => (
                <li
                  key={bar.day}
                  ref={(el) => {
                    days.current[n] = el;
                  }}
                  className={bar.seconds > 0 ? "day" : "day quiet"}
                  tabIndex={n === here ? 0 : -1}
                  onFocus={() => setChosen(n)}
                  aria-label={`${bar.label}: ${bar.credited}, ${bar.heartbeats} heartbeats`}
                >
                  <span className="column" style={{ height: `${bar.height * 100}%` }} />
                  <span className="tip" aria-hidden="true">
                    {bar.label}
                    <br />
                    {bar.credited}
                    <br />
                    {bar.heartbeats} heartbeats
                  </span>
                </li>
              ))}
            </ol>
            <p className="axis muted">
              <span>{first.label}</span>
              <span>{last.label}</span>
            </p>
            <p id="days-hint" className="muted">
              {HINT}
            </p>
          </div>
          <details>
            <summary>Table view</summary>
            <div className="table-scroll" ref={scrollable(`${DAYS_LABEL}, as a table`)}>
              <table aria-label={`${DAYS_LABEL}, as a table`}>
                <thead>
                  <tr>
                    <th>Day</th>
                    <th className="num">Credited</th>
                    <th className="num">Heartbeats</th>
                  </tr>
                </thead>
                <tbody>
                  {bars.map((bar) => (
                    <tr key={bar.day}>
                      <th scope="row">{bar.day}</th>
                      <td className="num">{bar.credited}</td>
                      <td className="num">{bar.heartbeats}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </section>
  );
}
