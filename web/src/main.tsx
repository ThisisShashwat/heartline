import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { createApi } from "./api/client";
import "./styles.css";

// Days are the viewer's own days, so the zone is the browser's.
const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App api={createApi()} tz={tz} />
  </StrictMode>,
);
