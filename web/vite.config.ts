import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run dev` proxies /api to a `heartline serve` on its default port. The built app calls /api
// on the origin it was served from, which is where T053 has FastAPI serve it.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  // The timeline is its own chunk (App.tsx) and is ECharts with only the chart types it draws: 548 kB
  // (185 kB gzipped) in run 013. That is the least this library makes it, so the limit is just over
  // it and a chunk that grows past it is a warning again.
  build: { chunkSizeWarningLimit: 600 },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
