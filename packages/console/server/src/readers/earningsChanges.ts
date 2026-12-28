import fs from "node:fs";
import path from "node:path";
import {
  EARNINGS_PAIRS_SHOWN,
  earningsArmName,
  earningsSetApartGroup,
  type EarningsChange,
  type EarningsChanges,
  type EarningsPair,
  type EarningsPairSide,
  type EarningsPairs,
  type EarningsTrial,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { AsyncMemo, keepGood } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";
import { num } from "./db.js";
import { isSettledClose, readTrades } from "./earnings.js";
import {
  CREDIT,
  EARNINGS_RULES,
  closesFirstMorning,
  r2,
  readSettings,
  sessionCap,
  strategySettings,
  sum,
  type Json,
} from "./earningsCommon.js";
import { sessionDate } from "../services/report.js";

/**
 * Earnings' changes tab, over the paper ledger. The arms under test, their pairs, ranges and verdicts are
 * the module's own (`python -m cherrypick.earnings.changes`): this names the fields and adds the ended
 * trials, which have no paired read, each with its own net.
 */

const UNAVAILABLE = "earnings' changes could not be read — cherrypick-earnings must be installed (pip install -e packages/earnings)";
// Every arm's reports are resampled; the answer moves when a trade closes.
const TTL_MS = 60_000;

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (argv) => spawnModuleCliAsync(["-m", "cherrypick.earnings.changes", ...argv], UNAVAILABLE, [0], 60_000);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setEarningsChangesCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

interface PrintedSide {
  order_id: string;
  net: number;
  exit_reason: string | null;
  closed: string | null;
}
interface Printed {
  arm: string;
  kind: EarningsChange["kind"];
  rule: string;
  strategy: string;
  start: string;
  changed: EarningsPairs;
  same: EarningsPairs;
  difference: number | null;
  interval: [number, number] | null;
  no_copy: number;
  open_pairs: number;
  ror_pct: { control: number | null; arm: number | null };
  tests: EarningsChange["tests"];
  events: number;
  status: EarningsChange["status"];
  pairs: Array<{ symbol: string; session: string; changed: boolean; control: PrintedSide; arm: PrintedSide | null; difference: number }>;
}

const sideOf = (s: PrintedSide): EarningsPairSide => ({ orderId: s.order_id, net: s.net, reason: s.exit_reason, closedOn: s.closed });

/** A strategy's exits from the settings file; the one it does not give is null, not a guess. */
export function rulesOf(strategy: string, settings: Json): EarningsChange["rules"] {
  const own = strategySettings(strategy, settings);
  const share = (v: number | null) => (v === null ? null : Math.round(v * 1000) / 10);
  const credit = CREDIT.has(strategy);
  const multiple = num(own["stop_loss_credit_multiple"]);
  return {
    targetPct: credit ? share(num(own["profit_target_pct"])) : null,
    stopPct: credit && multiple !== null ? share(multiple - 1) : null,
    widthPct: credit ? null : share(num(own["take_profit_width_frac"])),
    sessions: sessionCap(strategy, settings),
    firstMorning: closesFirstMorning(strategy, settings),
  };
}

function changeOf(c: Printed, settings: Json): EarningsChange {
  const pairs: EarningsPair[] = c.pairs.map((p) => ({
    symbol: p.symbol,
    session: p.session,
    changed: p.changed,
    original: sideOf(p.control),
    copy: p.arm === null ? null : sideOf(p.arm),
    difference: p.difference,
  }));
  const changed = pairs.filter((p) => p.changed);
  const original = sum(pairs, (p) => p.original.net);
  const rest = changed.slice(EARNINGS_PAIRS_SHOWN);
  return {
    arm: c.arm,
    kind: c.kind,
    rule: c.rule,
    strategy: c.strategy,
    start: c.start,
    changed: c.changed,
    same: c.same,
    difference: c.difference,
    // The copy's from the difference, so the three rows add up to the cent.
    nets: c.difference === null ? null : { original, copy: r2(original + c.difference) },
    interval: c.interval,
    originals: changed.length === 0 ? null : sum(changed, (p) => p.original.net),
    rest: { pairs: rest.length, difference: sum(rest, (p) => p.difference) },
    noCopy: c.no_copy,
    openPairs: c.open_pairs,
    perHundred: { original: c.ror_pct.control, copy: c.ror_pct.arm },
    tests: c.tests,
    reports: c.events,
    status: c.status,
    pairs,
    rules: rulesOf(c.strategy, settings),
  };
}

/** The ended trials over the whole record, the last to end first. */
function readTrials(dbPath: string): EarningsTrial[] {
  const byArm = new Map<string, EarningsTrial>();
  for (const t of readTrades(dbPath, "paper", null)) {
    if (t.arm === null || earningsSetApartGroup(t.arm) !== "advised" || !isSettledClose(t)) continue;
    const opened = sessionDate(t.openedAt) ?? sessionDate(t.closedAt)!;
    const closed = sessionDate(t.closedAt)!;
    const strategy = earningsArmName(t.arm).twinOf ?? t.strategy;
    const was = byArm.get(t.arm);
    byArm.set(t.arm, {
      arm: t.arm,
      strategy,
      retired: (EARNINGS_RULES.retired as readonly string[]).includes(strategy),
      first: was === undefined || opened < was.first ? opened : was.first,
      last: was === undefined || closed > was.last ? closed : was.last,
      trades: (was?.trades ?? 0) + 1,
      net: r2((was?.net ?? 0) + t.net!),
    });
  }
  return [...byArm.values()].sort((a, b) => b.last.localeCompare(a.last) || a.arm.localeCompare(b.arm));
}

export async function readEarningsChanges(config: ConsoleConfig, now: number = Date.now()): Promise<EarningsChanges> {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  if (!fs.existsSync(dbPath)) return { error: "no paper ledger yet", needed: 0, changes: [], trials: [] };
  const res = await keepGood(memo, dbPath, TTL_MS, now, () => caller(["--db", dbPath]));
  const j = res.json ?? {};
  const failed = !res.ok || j["ok"] !== true || !Array.isArray(j["changes"]);
  const settings = readSettings(config);
  return {
    error: failed ? (res.error ?? "the changes read gave nothing") : null,
    needed: num(j["needed"]) ?? 0,
    changes: failed ? [] : (j["changes"] as Printed[]).map((c) => changeOf(c, settings)),
    trials: readTrials(dbPath),
  };
}
