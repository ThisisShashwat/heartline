import type { DemoMeta } from "./answer";

/** Shown above every view of the demo: the data is generated, and the way back to the demo's home
 * page, which is one folder up from the dashboard. */
export function DemoBanner({ meta }: { meta: DemoMeta }) {
  return (
    <aside className="demo-banner" aria-label="About this demo">
      <p>
        <strong>Demo data, synthetic: this is not a real person's time.</strong> {meta.note} Days are UTC days.{" "}
        <a href="../index.html">Back to the demo's home page</a>
      </p>
    </aside>
  );
}
