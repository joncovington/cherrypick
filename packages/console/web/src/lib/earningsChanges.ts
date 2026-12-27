/** Words for earnings' changes tab. Every dollar and verdict arrives computed; nothing here makes one. */
import { earningsArmName, type EarningsChange, type EarningsChanges, type EarningsTrial } from "@console/shared";
import type { Tone } from "./meicChanges";
import { roundAxis } from "./meicRecord";
import { strategyWords } from "./earningsToday";

/** Reports before which a change reads "too early" rather than "collecting". */
const EARLY = 10;

const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
export const strategyOf = (c: Pick<EarningsChange, "strategy">) => lower(strategyWords(c.strategy));

/** The sessions a hold rule closes after: "hold-3" → 3; null for any other rule. */
export const holdOf = (rule: string): number | null => {
  const m = /^hold-(\d+)$/.exec(rule);
  return m === null ? null : Number(m[1]);
};

/** The rule in a line. */
export function saysOf(c: Pick<EarningsChange, "kind" | "rule">): string {
  if (c.kind === "filter") return "leaves out some names before entry";
  const held = holdOf(c.rule);
  if (held !== null) return `closes once ${held} sessions have passed`;
  return c.rule === "protect-breakeven" ? "closes early if it falls back to breakeven" : c.rule.replace(/-/g, " ");
}

/** The rule as a heading names it. */
export function ruleName(c: Pick<EarningsChange, "kind" | "rule">): string {
  if (c.kind === "filter") return "the filter";
  const held = holdOf(c.rule);
  return held !== null ? `the ${held}-session rule` : c.rule === "protect-breakeven" ? "the breakeven rule" : "the extra rule";
}

/** What the arm did to the trades it changed. */
export const didWords = (c: Pick<EarningsChange, "kind" | "rule">) =>
  c.kind === "filter" ? "left out" : c.rule === "protect-breakeven" ? "closed early" : "closed by its rule";
export const sameWords = (c: Pick<EarningsChange, "kind">) => (c.kind === "filter" ? "both took" : "its rule did not act on");

export const judged = (c: Pick<EarningsChange, "status">) => c.status !== "pending";

export function stateOf(c: Pick<EarningsChange, "status" | "reports">): { word: string; tone: Tone } {
  if (c.status === "pass") return { word: "passed", tone: "ok" };
  if (c.status === "fail") return { word: "did not pass", tone: "bad" };
  return { word: c.reports === 0 ? "no report yet" : c.reports < EARLY ? "too early" : "collecting", tone: "" };
}

/** Under the count of changes ready to judge. */
export function leadWords(x: Pick<EarningsChanges, "changes" | "needed">): string {
  const done = x.changes.filter(judged);
  if (done.length > 0) {
    const passed = done.filter((c) => c.status === "pass").length;
    return `${passed} passed, ${done.length - passed} did not. A pass only proposes the change.`;
  }
  const most = Math.max(0, ...x.changes.map((c) => c.reports));
  return `Each is judged from ${x.needed} reports on. ${most === 0 ? "None has seen one yet." : `The furthest has ${most}.`}`;
}

/** Judged ones first, then the module's order. */
export const inOrder = (changes: readonly EarningsChange[]) => [...changes].sort((a, b) => Number(judged(b)) - Number(judged(a)));

export const axisFor = (changes: readonly EarningsChange[]) =>
  roundAxis(changes.flatMap((c) => (c.interval === null ? [] : [...c.interval, c.difference ?? 0])));

export interface RuleRow {
  label: string;
  /** Null where the settings do not say. */
  original: string | null;
  copy: string | null;
  differs: boolean;
}

/** Each rule beside the copy's. The copy's exits are the original's, but for the one it adds. */
export function ruleRows(c: Pick<EarningsChange, "kind" | "rule" | "strategy" | "rules">): RuleRow[] {
  const s = strategyOf(c);
  const same = (label: string, original: string | null): RuleRow => ({ label, original, copy: "the same", differs: false });
  const enters = `every ${s} the screen passes`;
  const held = holdOf(c.rule);
  const butterfly = c.strategy === "expected_move_butterfly";
  const pct = (v: number | null, of: string) => (v === null ? null : `${v}% of ${of}`);
  const hold = c.rules.sessions === null ? "to its expiration day" : `${c.rules.sessions} sessions`;
  return [
    c.kind === "filter"
      ? {
          label: "Who is entered",
          original: enters,
          copy: c.strategy === "iron_condor" ? "not a name with uneven past moves, or cheap options" : "not a name with uneven past moves",
          differs: true,
        }
      : { label: "Who is entered", original: enters, copy: "the same ones", differs: false },
    same("Takes profit at", butterfly ? pct(c.rules.widthPct, "its width") : pct(c.rules.targetPct, "the credit")),
    same("Stops at", butterfly ? "no stop" : pct(c.rules.stopPct, "the credit lost")),
    ...(c.rules.firstMorning ? [same("Losing on the first morning", "closes")] : []),
    ...(c.rule === "protect-breakeven"
      ? [{ label: "Falls back to breakeven", original: "stays open", copy: "closes, once it has been halfway to target", differs: true }]
      : []),
    held === null ? same("Held at most", hold) : { label: "Held at most", original: hold, copy: `${held} sessions`, differs: true },
  ];
}

const TRIALS: Record<string, string> = {
  "pead-gate-off": "No first-morning loss exit",
  "condor-take-earlier": "Takes profit earlier",
  "ironfly-take-earlier-than-condor": "Takes profit earlier",
  "dc-stop-at-75pct-debit": "Stops at 75% of the debit",
};
export function trialWords(t: Pick<EarningsTrial, "arm" | "strategy">): string {
  const { name } = earningsArmName(t.arm);
  const said = TRIALS[name] ?? strategyWords(name);
  return `${said}, ${lower(strategyWords(t.strategy))}`;
}
