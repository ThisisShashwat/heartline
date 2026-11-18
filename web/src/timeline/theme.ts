/** The colours a chart takes, as the page's own CSS roles (`styles.css`). A canvas cannot read
 * `var(--series-1)`, so the values are read from the page and a chart is built from them. */
export interface Theme {
  surface: string;
  text: string;
  textSecondary: string;
  muted: string;
  grid: string;
  baseline: string;
  series1: string;
  series2: string;
  track: string;
}

/** The light values, which are also what a page without the stylesheet (a test) gets. */
export const LIGHT: Theme = {
  surface: "#fcfcfb",
  text: "#0b0b0b",
  textSecondary: "#52514e",
  muted: "#898781",
  grid: "#e1e0d9",
  baseline: "#c3c2b7",
  series1: "#2a78d6",
  series2: "#eb6834",
  track: "#cde2fb",
};

const ROLES: Record<keyof Theme, string> = {
  surface: "--surface",
  text: "--text",
  textSecondary: "--text-2",
  muted: "--muted",
  grid: "--grid",
  baseline: "--baseline",
  series1: "--series-1",
  series2: "--series-2",
  track: "--track",
};

/** The theme as `element` resolves it now: each role from its CSS custom property, the light value
 * for a property that is not set. */
export function readTheme(element: Element): Theme {
  const style = getComputedStyle(element);
  const theme = { ...LIGHT };
  for (const key of Object.keys(ROLES) as (keyof Theme)[]) {
    const value = style.getPropertyValue(ROLES[key]).trim();
    if (value !== "") theme[key] = value;
  }
  return theme;
}
