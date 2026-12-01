import type { components } from "../api/schema";
import { FLAG_GROUPS, type FlagRole } from "../flagGroups";
import { formatCount, formatDuration, formatInstant } from "../format";

type SessionMetrics = components["schemas"]["SessionMetrics"];
type EngineUsed = components["schemas"]["EngineUsed"];
type Share = components["schemas"]["Share"];
type FeatureValue = components["schemas"]["FeatureValue"];
type Flags = components["schemas"]["Flags"];

/** Evidence rows asked for per flag: a session's own, so a few dozen is a long list already. */
export const EVIDENCE_LIMIT = 20;

/** Most values of a project or language mix that are written out. */
const MIX_SHOWN = 5;

const percent = (share: number) => `${Math.round(share * 100)}%`;
const plural = (n: number, noun: string) => `${formatCount(n)} ${noun}${n === 1 ? "" : "s"}`;

/** A number as a reviewer reads it: a whole number with its thousands separated, anything else to
 * four significant figures, and "undefined" for a feature the session has no value for. */
export function formatNumber(value: number | null): string {
  if (value === null) return "undefined";
  if (Number.isInteger(value)) return formatCount(value);
  return String(Number(value.toPrecision(4)));
}

/** `demo 75%, (none) 25%`: the values of a mix, most heartbeats first as the API sends them, cut
 * after five with how many more there are. */
export function mixText(shares: readonly Share[]): string {
  if (shares.length === 0) return "none";
  const shown = shares.slice(0, MIX_SHOWN).map((s) => `${s.value ?? "(none)"} ${percent(s.share)}`);
  const more = shares.length - MIX_SHOWN;
  return more > 0 ? `${shown.join(", ")} and ${plural(more, "more value")}` : shown.join(", ");
}

export interface Fact {
  label: string;
  value: string;
}

/** What a session's metrics say, as labelled lines: its span in `tz`, wall time, heartbeats, the
 * share of writes among those that say, what each engine credits for the gaps inside it and its
 * project and language mix. The engines come in the answer's order. */
export function sessionFacts(
  session: SessionMetrics,
  engines: readonly EngineUsed[],
  tz: string,
): Fact[] {
  const writes =
    session.write_ratio === null
      ? "none of its heartbeats say"
      : `${percent(session.write_ratio)} of the ${plural(session.known_writes, "heartbeat")} that say`;
  const credits = engines
    .filter((e) => e.name in session.credited_s)
    .map((e) => {
      const ratio = session.credit_ratio[e.name];
      const of = ratio == null ? "" : ` (${percent(ratio)} of the wall time)`;
      return {
        label: `${e.name} credit`,
        value: `${formatDuration(session.credited_s[e.name] ?? 0)}${of}`,
      };
    });
  return [
    {
      label: "Span",
      value: `${formatInstant(session.start, tz)} to ${formatInstant(session.end, tz)}`,
    },
    { label: "Wall time", value: formatDuration(session.wall_s) },
    { label: "Heartbeats", value: formatCount(session.heartbeats) },
    { label: "Writes", value: writes },
    ...credits,
    { label: "Projects", value: mixText(session.projects) },
    { label: "Languages", value: mixText(session.languages) },
  ];
}

export interface FeatureRow {
  name: string;
  value: string;
  definition: string;
}

/** The features of a session as table rows, in the order the API lists them. */
export function featureRows(features: readonly FeatureValue[]): FeatureRow[] {
  return features.map((f) => ({
    name: f.name,
    value: formatNumber(f.value),
    definition: f.definition,
  }));
}

export interface EvidenceRow {
  time: string;
  value: string;
  detail: string;
}

export interface FlagSection {
  id: string;
  role: FlagRole;
  /** What one piece of evidence is a piece of: a heartbeat, a session, a Claude session or a day. */
  unit: string;
  description: string;
  /** What else could explain the evidence: shown beside it, always. */
  caveat: string;
  /** Where to look next: a column or a view, empty for an answer that predates the sentence. */
  lookNext: string;
  /** How much evidence this session has, in words. */
  summary: string;
  evidenceCount: number;
  rows: EvidenceRow[];
  /** What the limit left out, null when nothing. */
  hidden: string | null;
}

export interface FlagGroup {
  role: FlagRole;
  title: string;
  what: string;
  /** How many of the group's flags have evidence in this session. */
  withEvidence: number;
  flags: FlagSection[];
}

/** The flags of the answer in the two groups, each keeping the answer's order; a group with no flag
 * is left out, so an answer from a server that has no roles (all `evidence`) shows one group. */
export function flagGroups(flags: Flags, tz: string): FlagGroup[] {
  const sections = flagSections(flags, tz);
  return FLAG_GROUPS.map((group) => {
    const inGroup = sections.filter((s) => s.role === group.role);
    return { ...group, withEvidence: inGroup.filter((s) => s.evidenceCount > 0).length, flags: inGroup };
  }).filter((group) => group.flags.length > 0);
}

/** Each flag the answer lists, with or without evidence: "checked and found nothing" is part of
 * what a reviewer needs to know. */
export function flagSections(flags: Flags, tz: string): FlagSection[] {
  return flags.flags.map((flag) => {
    const hidden = flag.evidence_count - flag.evidence.length;
    return {
      id: flag.id,
      role: flag.role,
      unit: flag.unit,
      description: flag.description,
      caveat: flag.caveat,
      // the registry writes a column between backticks for the docs; the page shows plain text
      lookNext: flag.look_next.replaceAll("`", ""),
      summary:
        flag.evidence_count === 0
          ? "No evidence in this session"
          : plural(flag.evidence_count, "evidence row"),
      evidenceCount: flag.evidence_count,
      rows: flag.evidence.map((row) => ({
        time: formatInstant(row.start_time, tz),
        value: formatNumber(row.value),
        detail: row.detail,
      })),
      hidden: hidden > 0 ? `${plural(hidden, "more row")} not shown` : null,
    };
  });
}
