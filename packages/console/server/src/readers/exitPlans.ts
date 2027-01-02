/**
 * The exit plans manage makes for a day's income lists (`manage/exit-plans-<session>.json`): this renames
 * them and works out nothing. A plan made from another build of the list is not shown beside this one.
 */
import path from "node:path";
import type { ExitPlan, ExitPlanPrice, PlanAccount } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { accountName } from "./accountName.js";
import { num, obj as rec, readJsonObject as readJson, str } from "./db.js";
import { readEvalDoc } from "./evalDoc.js";

/** A list's trade by its options, as the list spells and orders them. */
export type PlanLookup = (list: string, options: Array<string | null>) => ExitPlan | null;

function priceOf(v: unknown): ExitPlanPrice | null {
  const r = rec(v);
  const [price, dollars, side, rule] = [num(r["price"]), num(r["dollars"]), str(r["side"]), str(r["rule"])];
  if (price === null || dollars === null || rule === null || (side !== "buy" && side !== "sell")) return null;
  return { price, side, dollars, share: num(r["share"]), rule, evidence: str(r["evidence"]) };
}

export function planOf(v: unknown): ExitPlan | null {
  const r = rec(v);
  const [kind, shape] = [str(r["kind"]), str(r["shape"])];
  const gain = priceOf(r["take_profit"]);
  const stop = priceOf(r["stop"]);
  // Half a plan would read as the whole one: a stop that is there but unreadable is no plan.
  if (kind === null || shape === null || gain === null || (stop === null && r["stop"] != null)) return null;
  const t = rec(r["time_exit"]);
  const [date, days, rule] = [str(t["date"]), num(t["days"]), str(t["rule"])];
  if (r["time_exit"] != null && (date === null || days === null || rule === null)) return null;
  return {
    kind,
    shape,
    riskCap: num(r["risk_cap"]),
    takeProfit: { ...gain, capped: rec(r["take_profit"])["capped"] === true },
    stop: stop === null ? null : { ...stop, basis: str(rec(r["stop"])["basis"]) ?? "" },
    timeExit:
      date === null || days === null || rule === null
        ? null
        : { date, days, rule, count: num(t["count"]), fallsOn: str(t["falls_on"]), evidence: str(t["evidence"]) },
    earnings: str(r["earnings"]),
  };
}

export function readExitPlans(config: ConsoleConfig, day: string, builtAt: string | null): PlanLookup {
  const dir = config.paths.manageDir;
  const doc = dir ? readJson(path.join(dir, `exit-plans-${day}.json`)) : null;
  if (doc === null || builtAt === null || str(doc["lists_built_at"]) !== builtAt) return () => null;
  const plans = rec(doc["plans"]);
  return (list, options) => (options.some((o) => o === null) ? null : planOf(plans[[list, ...options].join("|")]));
}

/** The designated account of that day's evaluation, else its first; null when its value was not read. */
export function planAccount(config: ConsoleConfig, day: string): PlanAccount | null {
  const dir = config.paths.manageDir;
  const doc = dir ? readEvalDoc(dir, day) : null;
  const all = (Array.isArray(doc?.["accounts"]) ? (doc!["accounts"] as unknown[]) : []).map(rec);
  const acct = all.find((a) => a["designated"] === true) ?? all[0];
  const netLiq = num(acct?.["net_liq"]);
  return acct === undefined || netLiq === null || netLiq <= 0 ? null : { name: accountName(acct), netLiq };
}
