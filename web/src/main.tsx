import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { createApi } from "./api/client";
import { createDemoApi, loadSnapshot } from "./demo/answer";
import "./styles.css";

// Days are the viewer's own days, so the zone is the browser's. The demo's snapshot was made for
// one zone, so the demo has that one.
const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

function Root() {
  // `npm run build:demo` builds in the mode `demo`, which reads the answers `demo-data.js` set.
  if (import.meta.env.MODE !== "demo") return <App api={createApi()} tz={tz} />;
  const snapshot = loadSnapshot(window);
  if (snapshot === null) {
    return <p role="alert">demo-data.js did not load, so the demo has no data. Keep it beside index.html.</p>;
  }
  return <App api={createDemoApi(snapshot)} tz={snapshot._meta.tz} demo={snapshot._meta} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
