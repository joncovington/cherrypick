import type { AutomationsGroupUnit, BuilderChoiceWords, GroupBudget, GroupSpec } from "@console/shared";
import { useBuilderSchema } from "../../lib/api";

/** A group's limits (#1732) on the Groups page, worded by the module (`words.GROUP_LIMITS`, the Builder
 *  schema's `group_limits`): the most entries it makes in a session, the most it holds at once, and one
 *  bet per symbol and side. They are dated with the budget, so they change together from the next session. */

export const LIMIT_KEYS = ["per_day", "max_open", "exclude"] as const;
export type LimitKey = (typeof LIMIT_KEYS)[number];
export type LimitWords = Record<string, BuilderChoiceWords> | undefined;
type Refused = AutomationsGroupUnit["refused"];

/** The module's words for a group's limits and refusals (`words.GROUP_LIMITS`, `words.GROUP_REFUSED`),
 *  from the Builder schema; undefined until it loads, or from an older module. */
export function useGroupWords(): { limits: LimitWords; refused: Record<string, string> | undefined } {
  const w = useBuilderSchema().data?.schema?.words;
  return { limits: w?.group_limits, refused: w?.group_refused };
}

/** A budget figure in whole dollars; none set reads "none". */
export function money(v: number | undefined): string {
  return v === undefined ? "none" : `$${v.toLocaleString("en-US")}`;
}

/** A count limit typed as text: blank is none (undefined), a whole number above 0 is the limit, anything
 *  else is not one (null), as `config` refuses it. */
export function limitCount(text: string): number | undefined | null {
  const t = text.trim();
  if (t === "") return undefined;
  const n = Number(t);
  return Number.isInteger(n) && n > 0 ? n : null;
}

/** The limits' names, and the same-bet rule's choices, until the module's words (`words.GROUP_LIMITS`) load:
 *  the same words, so a raw key is never shown. */
const LIMIT_NAMES: Record<LimitKey, string> = { per_day: "Entries a day", max_open: "Most open", exclude: "Same bet" };
const SAME_BET: Record<string, string> = {
  "": "allowed",
  same_side: "one per symbol and side",
  same_side_expiry: "one per symbol, side and expiry",
};

/** A limit's label, as its row reads it. */
export function limitName(k: LimitKey, w: LimitWords): string {
  return w?.[k]?.label ?? LIMIT_NAMES[k];
}

/** A limit's label in lower case, as a sentence or the change list reads it. */
export function limitLabel(k: LimitKey, w: LimitWords): string {
  return limitName(k, w).toLowerCase();
}

/** A limit's value as the change list shows it: blank reads "any", no same-bet rule its "allowed". */
export function limitValue(k: LimitKey, v: number | string | undefined, w: LimitWords): string {
  if (k === "exclude") return w?.exclude?.choices?.[String(v ?? "")] ?? SAME_BET[String(v ?? "")] ?? String(v);
  return v === undefined ? "any" : String(v);
}

/** A limit set to `v`, as its sentence: the module's words for that value where it has them (the same-bet
 *  rule), else its sentence with the value put in. */
function sentence(k: LimitKey, v: number | string, w: LimitWords): string {
  const words = w?.[k];
  return words?.values?.[k]?.[String(v)] ?? words?.sentence.replace(`{${k}}`, String(v)) ?? `${limitLabel(k, w)} ${limitValue(k, v, w)}`;
}

/** Whether any limit differs between `a` and `b`. */
export function limitsMoved(a: Partial<GroupSpec>, b: Partial<GroupSpec>): boolean {
  return LIMIT_KEYS.some((k) => a[k] !== b[k]);
}

/** What a change waiting on a date changes, in words: each budget figure or limit that differs from
 *  today's, a limit set by its sentence and one taken away as "any" (or the same bet "allowed"). */
export function pendingWords(today: GroupBudget | undefined, pending: GroupBudget, w: LimitWords): string {
  const was = today ?? {};
  const parts: string[] = [];
  if (was.allocation !== pending.allocation)
    parts.push(pending.allocation === undefined ? "no money set" : `money ${money(pending.allocation)}`);
  if (was.max_risk !== pending.max_risk) parts.push(pending.max_risk === undefined ? "no risk cap" : `risk cap ${money(pending.max_risk)}`);
  if (JSON.stringify(was.shares ?? {}) !== JSON.stringify(pending.shares ?? {})) {
    const n = Object.keys(pending.shares ?? {}).length;
    parts.push(n === 0 ? "no shares" : `${String(n)} share${n === 1 ? "" : "s"}`);
  }
  for (const k of LIMIT_KEYS)
    if (was[k] !== pending[k])
      parts.push(pending[k] === undefined ? `${limitLabel(k, w)} ${limitValue(k, undefined, w)}` : sentence(k, pending[k]!, w));
  return parts.join(" · ");
}

const REFUSED_ORDER = ["cap", "share", "unknown", "per_day", "max_open", "same_side"] as const;

/** Every entry the group's rules refused, whichever bound; an older module counts the cap and shares only. */
export function refusedTotal(r: Refused): number {
  return REFUSED_ORDER.reduce((n, k) => n + (r[k] ?? 0), 0);
}

/** The rules' names until the module's words (`words.GROUP_REFUSED`) load: the same words. */
const RULE_NAMES: Record<string, string> = {
  cap: "the group's cap",
  share: "its share",
  unknown: "the group's risk (which cap was not recorded)",
  per_day: "the group's entries a day",
  max_open: "the group's most open",
  same_side: "the same bet",
};

function ruleName(by: string, words: Record<string, string> | undefined): string {
  return words?.[by] ?? RULE_NAMES[by] ?? by;
}

/** The rules that refused anything, each with its count, in the module's words (`words.GROUP_REFUSED`). */
export function refusedFoot(r: Refused, words: Record<string, string> | undefined): string {
  const parts = REFUSED_ORDER.filter((k) => (r[k] ?? 0) > 0).map((k) => `${String(r[k])} by ${ruleName(k, words)}`);
  return parts.length === 0 ? "none" : parts.join(" · ");
}

/** One refusal: what bound, as the module said it, else the rule's name alone. */
export function refusedRow(row: Refused["latest"][number], words: Record<string, string> | undefined): string {
  return row.words ?? ruleName(row.by, words);
}
