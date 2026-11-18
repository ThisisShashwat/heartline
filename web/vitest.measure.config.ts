import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run measure`: the files `npm test` leaves out because they take timings. Not merged with
// vite.config.ts, whose list of test files would be added to this one and not replaced by it.
export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom", include: ["src/**/*.bench.{ts,tsx}"], testTimeout: 300_000 },
});
