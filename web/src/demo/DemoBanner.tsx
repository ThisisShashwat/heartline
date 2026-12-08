/** Shown above every view of the demo: the way back to the demo's home page, which is one folder up
 * from the dashboard. */
export function DemoBanner() {
  return (
    <nav className="demo-banner" aria-label="Demo">
      <a href="../index.html">Back to the demo's home page</a>
    </nav>
  );
}
