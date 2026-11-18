import { useEffect, useState } from "react";
import { type Theme, readTheme } from "./theme";

const same = (a: Theme, b: Theme) => (Object.keys(a) as (keyof Theme)[]).every((k) => a[k] === b[k]);

/** The page's colours as the chart needs them, read again when the OS setting or the page's
 * `data-theme` changes, because a canvas does not follow a CSS variable by itself. */
export function useTheme(): Theme {
  const [theme, setTheme] = useState(() => readTheme(document.documentElement));
  useEffect(() => {
    const update = () => {
      const next = readTheme(document.documentElement);
      setTheme((before) => (same(before, next) ? before : next));
    };
    // jsdom has no matchMedia.
    const media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null;
    media?.addEventListener("change", update);
    const watcher = new MutationObserver(update);
    watcher.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      media?.removeEventListener("change", update);
      watcher.disconnect();
    };
  }, []);
  return theme;
}
