import type { components } from "../api/schema";
import { FLAG_GROUPS, type FlagRole } from "../flagGroups";
import { formatCount, formatDuration, formatInstant } from "../format";

type CohortColumn = components["schemas"]["CohortColumn"];
type CohortFlags = components["schemas"]["CohortFlags"];
type CohortOutliers = components["schemas"]["CohortOutliers"];

export type Value = string | number | null | undefined;

const FLAG_COLUMN = /^flag_(.+)_(sessions|credited_s)$/;
const CREDIT_PREFIX = "credited_s_";
const TIME_COLUMNS = new Set(["first_time", "last_time"]);

/** A column's short name for a table head: `hackatime s` for the seconds an engine credits, the
 * flag's own id kept whole for its two columns, and spaces for the rest. */
export function heading(name: string): string {
  if (name.startsWith(CREDIT_PREFIX)) return `${name.slice(CREDIT_PREFIX.length)} s`;
  const flag = FLAG_COLUMN.exec(name);
  if (flag) return `${flag[1]} ${flag[2] === "sessions" ? "sessions" : "credited s"}`;
  return name.replaceAll("_", " ");
}

/** A number of a column as the page shows it: a time in the page's zone, seconds of credit as a
 * duration, a whole number with its thousands separated, anything else to two decimals. */
export function formatValue(name: string, value: number, tz: string): string {
  if (TIME_COLUMNS.has(name)) return formatInstant(value, tz);
  if (name.startsWith(CREDIT_PREFIX) || name.endsWith("_credited_s")) return formatDuration(value);
  if (Number.isInteger(value)) return formatCount(value);
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** A cell: `-` for no value, which the API says with null. */
export function cellText(column: CohortColumn, value: Value, tz: string): string {
  if (value === null || value === undefined) return "-";
  return typeof value === "string" ? value : formatValue(column.name, value, tz);
}

export function isNumeric(column: CohortColumn): boolean {
  return column.dtype !== "VARCHAR";
}

/** What a click on a column's button asks for: that column, or the name order again when it is
 * the one the rows are in already. */
export function nextSort(current: string | null, clicked: string): string | null {
  return current === clicked ? null : clicked;
}

/** The `aria-sort` of a column's head: on the one column the rows are in the order of and on no
 * other, so the attribute is on a single head at a time. Numbers are largest first, text A to Z,
 * and the name order is the subject column's. */
export function ariaSort(column: CohortColumn, sort: string | null): "ascending" | "descending" | undefined {
  if (column.name !== (sort ?? "subject")) return undefined;
  return isNumeric(column) ? "descending" : "ascending";
}

export interface OutlierLine {
  column: string;
  subject: string;
  text: string;
}

/** One sentence for each subject that stands out in a column, the most distant first within the
 * column, columns in the answer's order. It says what the subject's value is and how far it is
 * from the median, and nothing about why. */
export function outlierLines(answer: CohortOutliers, tz: string): OutlierLine[] {
  return answer.columns.flatMap((spread) =>
    spread.outliers.map((o) => {
      const side = o.z > 0 ? "above" : "below";
      const median = spread.median === null ? "-" : formatValue(spread.column, spread.median, tz);
      return {
        column: spread.column,
        subject: o.subject,
        text:
          `${o.subject} stands out in ${heading(spread.column)}: ${formatValue(spread.column, o.value, tz)}, ` +
          `${Math.abs(o.z).toFixed(1)} robust z ${side} the median of ${median}.`,
      };
    }),
  );
}

/** The columns the outlier test was not made for, grouped by the API's reason (fewer than 8
 * subjects have a value, or the median absolute deviation is 0) in the order the reasons first
 * appear, so a cohort of four says its one sentence once and not once per column. */
export function untested(answer: CohortOutliers): { note: string; columns: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const spread of answer.columns) {
    if (spread.note !== null) groups.set(spread.note, [...(groups.get(spread.note) ?? []), spread.column]);
  }
  return [...groups].map(([note, columns]) => ({ note, columns }));
}

export interface FlagFinding {
  id: string;
  role: FlagRole;
  /** What one piece of evidence is a piece of: a heartbeat, a session, a Claude session or a day. */
  unit: string;
  description: string;
  caveat: string;
  /** Where to look next, empty for an answer that predates the sentence. */
  lookNext: string;
  /** The subjects with at least one piece of evidence, in the answer's order. */
  subjects: { subject: string; label: string | null; evidence: string; credited: string }[];
}

export interface FlagFindingGroup {
  role: FlagRole;
  title: string;
  what: string;
  findings: FlagFinding[];
}

/** The findings in the two groups of the report, each in the answer's order; a group with no flag
 * is left out. */
export function flagFindingGroups(findings: readonly FlagFinding[]): FlagFindingGroup[] {
  return FLAG_GROUPS.map((group) => ({ ...group, findings: findings.filter((f) => f.role === group.role) })).filter(
    (group) => group.findings.length > 0,
  );
}

/** Each flag asked for, in the answer's order, with what else could explain it and the subjects
 * that have evidence of it. There is no number that combines two flags and none here. */
export function flagFindings(answer: CohortFlags): FlagFinding[] {
  return answer.flags.map((flag) => ({
    id: flag.id,
    role: flag.role,
    unit: flag.unit,
    description: flag.description,
    caveat: flag.caveat,
    lookNext: flag.look_next.replaceAll("`", ""),
    subjects: answer.subjects.flatMap((s) => {
      const found = s.flags[flag.id];
      if (found === undefined || found.rows === 0) return [];
      const pieces = `${formatCount(found.rows)} ${found.rows === 1 ? "piece" : "pieces"} of evidence`;
      const sessions = `${formatCount(found.sessions)} ${found.sessions === 1 ? "session" : "sessions"}`;
      return [
        {
          subject: s.subject,
          label: s.label,
          evidence: `${pieces} in ${sessions}`,
          credited: formatDuration(found.credited_s),
        },
      ];
    }),
  }));
}
