import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

// `npm run dev` proxies /api to a `heartline serve` on its default port. The built app calls /api
// on the origin it was served from, and is built straight into the Python package (gitignored),
// where `heartline serve` serves it from and the wheel picks it up.
//
// `npm run build:demo` builds the static demo (mode `demo`, docs/demo.md): the same app reading the
// answers of `demo-data.js` instead of calling /api, as one classic script and one stylesheet with
// relative links, so that the folder opens from disk and from any sub-path.

/** What the demo's page needs to open from `file://`, where a browser refuses a module script and a
 * stylesheet that is fetched with CORS: both become plain, the script `defer`red, and `demo-data.js`
 * is loaded first. */
const openFromDisk = (): Plugin => ({
  name: "heartline-open-from-disk",
  transformIndexHtml: {
    order: "post",
    handler: (html) => ({
      html: html.replace(/ type="module"/g, " defer").replace(/ crossorigin/g, ""),
      tags: [{ tag: "script", attrs: { src: "./demo-data.js" }, injectTo: "head-prepend" }],
    }),
  },
});

export default defineConfig(({ mode }) => {
  const demo = mode === "demo";
  return {
    plugins: [react(), ...(demo ? [openFromDisk()] : [])],
    base: demo ? "./" : "/",
    server: { proxy: { "/api": "http://127.0.0.1:8000" } },
    build: {
      // The directory is outside the project root, so Vite wants to be told it may clear it. It
      // holds nothing but the previous build.
      outDir: demo ? "../build/demo/dashboard" : "../src/heartline/web/static",
      emptyOutDir: true,
      // The timeline is its own chunk (App.tsx) and is ECharts with only the chart types it draws:
      // 548 kB (185 kB gzipped) in run 013. That is the least this library makes it, so the limit
      // is just over it and a chunk that grows past it is a warning again.
      chunkSizeWarningLimit: demo ? 900 : 600, // the demo is the timeline and the rest in one script
      // A module script and a dynamic import do not load from `file://`, so the demo is one script
      // (with no preload helper, which has nothing to load and reads `import.meta`).
      ...(demo && {
        modulePreload: false as const,
        rolldownOptions: {
          // Vite's preload helper reads `import.meta`, which an iife has none of and never runs here.
          checks: { emptyImportMeta: false },
          output: { format: "iife" as const, inlineDynamicImports: true },
        },
      }),
    },
    test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
  };
});
