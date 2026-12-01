import type { components } from "./api/schema";

export type FlagRole = components["schemas"]["FlagResult"]["role"];

/** The two groups of flags, in the order a reviewer reads them: the same titles and sentences as
 * the report's (`report/prose.py` `GROUPS`; a test holds the two together). */
export const FLAG_GROUPS: readonly { role: FlagRole; title: string; what: string }[] = [
  {
    role: "evidence",
    title: "Signs that nobody was attending",
    what:
      "Patterns that work with no one at the keyboard can leave in heartbeats. Each has its innocent " +
      "explanations beside it, and none shows by itself that nobody was there.",
  },
  {
    role: "context",
    title: "What produced these heartbeats",
    what:
      "Which tool sent the heartbeats. A person using the same tool shows the same, so none of these is " +
      "a sign of anything alone.",
  },
];
