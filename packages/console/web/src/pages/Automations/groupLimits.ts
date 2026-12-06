import type { AutomationsGroupUnit, BuilderChoiceWords, GroupBudget, GroupSpec } from "@console/shared";

/** A group's limits (#1732) on the Groups page, worded by the module (`words.GROUP_LIMITS`, the Builder
 *  schema's `group_limits`): the most entries it makes in a session, the most it holds at once, and one
 *  bet per symbol and side. They are dated with the budget, so they change together from the next session. */

export const LIMIT_KEYS = ["per_day", "max_open", "exclude"] as const;
export type LimitKey = (typeof LIMIT_KEYS)[number];
export type LimitWords = Record<string, BuilderChoiceWords> | undefined;
type Refused = AutomationsGroupUnit["refused"];

function money(v: number): string {
  return `$${v.toLocaleString("en-US")}`;
}

/** A limit's label in lower case, as a sentence or the change list reads it. */
export function limitLabel(k: LimitKey, w: LimitWords): string {
  return (w?.[k]?.label ?? k).toLowerCase();
}

/** A limit's value as the change list shows it: blank reads "any", no same-bet rule its "allowed". */
export function limitValue(k: LimitKey, v: number | string | undefined, w: LimitWords): string {
  if (k === "exclude") return w?.exclude?.choices?.[String(v ?? "")] ?? (v === undefined ? "allowed" : String(v));
  return v === undefined ? "any" : String(v);
}

function sentence(k: LimitKey, v: number | string, w: LimitWords): string {
  const words = w?.[k];
  if (k === "exclude") return words?.values?.exclude?.[String(v)] ?? String(v);
  return words === undefined ? `${k} ${String(v)}` : words.sentence.replace(`{${k}}`, String(v));
}

/** Each limit `b` sets, as its sentence; none set reads as nothing. */
export function limitSentences(b: Partial<GroupBudget> | undefined, w: LimitWords): string[] {
  return LIMIT_KEYS.filter((k) => b?.[k] !== undefined).map((k) => sentence(k, b![k]!, w));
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
    parts.push(pending.allocation === undefined ? "no allocation" : `allocation ${money(pending.allocation)}`);
  if (was.max_risk !== pending.max_risk) parts.push(pending.max_risk === undefined ? "no max risk" : `max risk ${money(pending.max_risk)}`);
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

function ruleName(by: string, words: Record<string, string> | undefined): string {
  return words?.[by]?.split(":")[0] ?? by;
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
