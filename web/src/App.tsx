import type { Api } from "./api/client";
import { ApiStatus } from "./ApiStatus";
import { Overview } from "./overview/Overview";

export function App({ api, tz }: { api: Api; tz: string }) {
  return (
    <main>
      <h1>heartline</h1>
      <Overview api={api} tz={tz} />
      <footer>
        <ApiStatus api={api} />
      </footer>
    </main>
  );
}
