/**
 * One earnings arm's own page (`GET /api/earnings/arm/:name`). Its record, share and flagged trades are the
 * performance tab's (`earningsRecord.ts`), and what it holds is the positions tab's (`earningsPositions.ts`);
 * this adds what no tab shows: how far each trade went before it closed, and the module's own split of its
 * trades by what was known at entry.
 */
import path from "node:path";
import {
  EARNINGS_WORST_SHOWN,
  earningsArmName,
  earningsSetApartGroup,
  type EarningsArm,
  type EarningsReading,
  type EarningsReadingKey,
  type EarningsSwing,
  type VerdictArm,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { sessionDate } from "../services/report.js";
import { readVerdict } from "../services/verdictBridge.js";
import { num, withReadOnlyDb } from "./db.js";
import { eraSince, tradeCol } from "./earnings.js";
import { rulesOf } from "./earningsChanges.js";
import { EARNINGS_RULES, poolOf, r2, readSettings, whole, type Calendar } from "./earningsCommon.js";
import { readEarningsPositions } from "./earningsPositions.js";
import { armOf, closedTrades, readEarningsRecord, type Closed } from "./earningsRecord.js";

/** The module's stop exits (`verdict.STOP_REASONS`). */
const STOPS = new Set(["stop_loss", "leg_stop_delta"]);
/** The order the page asks them in. */
const READINGS: readonly EarningsReadingKey[] = ["expected_move_pct", "implied_vs_avg_actual", "iv_rv_ratio", "term_structure", "winrate"];

const middle = (vs: readonly number[]): number | null => {
  if (vs.length === 0) return null;
  const s = [...vs].sort((a, b) => a - b);
  return r2((s[(s.length - 1) >> 1]! + s[s.length >> 1]!) / 2);
};

/** Each trade with the best and the worst the loop priced it at. The ledger keeps both before any cost; taking
 *  the entry's off puts them on the scale an open trade's best and worst are read on. */
export function swingsOf(dbPath: string, rows: readonly Closed[]): EarningsSwing[] {
  const marks = withReadOnlyDb<Map<string, { best: number | null; worst: number | null }>>(
    dbPath,
    new Map(),
    (db) =>
      new Map(
        db
          .prepare<[], Record<string, unknown>>(
            `SELECT order_id, entry_cost, ${tradeCol(db, "max_unrealized_pnl")} AS best, ${tradeCol(db, "min_unrealized_pnl")} AS worst FROM trades`,
          )
          .all()
          .map((r) => {
            const cost = num(r["entry_cost"]);
            const after = (v: number | null) => (v === null || cost === null ? null : r2(v - cost));
            return [String(r["order_id"]), { best: after(num(r["best"])), worst: after(num(r["worst"])) }];
          }),
      ),
  );
  return rows.map((t) => ({
    orderId: t.orderId,
    symbol: t.symbol,
    entered: sessionDate(t.openedAt),
    reason: t.exitReason,
    net: t.net,
    ...(marks.get(t.orderId) ?? { best: null, worst: null }),
  }));
}

export function countSwings(trades: EarningsSwing[]): EarningsArm["swings"] {
  const priced = trades.filter((t) => t.best !== null && t.worst !== null);
  const lost = priced.filter((t) => t.net < 0);
  const won = priced.filter((t) => t.net > 0);
  return {
    trades,
    unpriced: trades.length - priced.length,
    lost: lost.length,
    lostUpFirst: lost.filter((t) => t.best! > 0).length,
    won: won.length,
    wonMiddleFall: middle(won.map((t) => Math.min(0, t.worst!))),
  };
}

/** The module's thirds, named. It sorts by the number, and near options dearer than later ones read below zero
 *  (`(back - front) / back`), so that one is turned round: least dear first. */
export function readingsOf(v: VerdictArm | undefined): EarningsReading[] {
  if (v === undefined) return [];
  return READINGS.map((key) => {
    const c = v.covariates[key] ?? { n: 0, buckets: [] };
    const thirds = c.buckets.map((b) => ({ lo: b.lo, hi: b.hi, trades: b.n, net: b.net, share: b.ror_pct }));
    return { key, trades: c.n, thirds: key === "term_structure" ? thirds.reverse() : thirds };
  });
}

export async function readEarningsArm(
  config: ConsoleConfig,
  arm: string,
  q: { era: string | null; flagged: boolean },
  cal: Calendar,
  nowMs: number = Date.now(),
): Promise<EarningsArm> {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const since = eraSince(config, q.era);
  const group = earningsSetApartGroup(arm);
  const named = earningsArmName(arm);
  const strategy = named.twinOf ?? named.name;
  const x = await readEarningsRecord(config, q);
  const v = (await readVerdict(since, q.flagged)).verdict;
  const record = x.arms.find((a) => a.arm === arm) ?? null;
  const copied = group === null ? undefined : x.arms.find((a) => a.arm === `strat_test:${strategy}`);
  const own = closedTrades(config, since).filter((t) => armOf(t) === arm);
  const flags = new Set((v?.flagged ?? []).map((f) => f.order_id));
  const swings = swingsOf(dbPath, own);
  const lost = swings.filter((t) => t.net < 0 && (q.flagged || !flags.has(t.orderId))).sort((a, b) => a.net - b.net);

  // A hold rule's own limit is the shorter one.
  const rule = /^exit:hold-(\d+):/.exec(arm);
  const heldAtMost = rule === null ? null : Number(rule[1]);
  const positions = readEarningsPositions(config, { symbol: null, strategy }, cal, nowMs);
  const held: EarningsArm["held"]["trades"] =
    group === null
      ? positions.events
          .flatMap((e) => e.trades)
          .map((t) => ({
            orderId: t.orderId,
            symbol: t.symbol,
            entered: t.entered,
            sessionsHeld: t.sessionsHeld,
            sessionCap: t.sessionCap,
            loop: t.loop,
            net: t.net,
          }))
      : positions.copies
          .filter((c) => c.arm === arm)
          .map((c) => ({
            orderId: c.orderId,
            symbol: c.symbol,
            entered: c.entered,
            sessionsHeld: c.sessionsHeld,
            sessionCap: heldAtMost ?? c.sessionCap,
            loop: c.loop,
            net: c.net,
          }));
  const marks = (group === null ? positions.held.trades : positions.copies.filter((c) => c.arm === arm))
    .map((t) => t.markedAt)
    .filter((m): m is string => m !== null)
    .sort();
  return {
    arm,
    strategy,
    group,
    known:
      record !== null ||
      (group === null ? arm === `strat_test:${strategy}` && (held.length > 0 || poolOf(config).pooled(arm)) : held.length > 0),
    retired: record?.retired ?? (group === null && (EARNINGS_RULES.retired as readonly string[]).includes(strategy)),
    since,
    error: x.error,
    record,
    share: x.shares.find((s) => s.arm === arm) ?? null,
    flagged: { counted: q.flagged, rules: x.flagged?.rules ?? [] },
    changes: x.changes,
    original: copied === undefined ? null : { trades: copied.money.trades, net: copied.money.net },
    worst: { trades: lost.slice(0, EARNINGS_WORST_SHOWN), lost: lost.length },
    swings: countSwings(swings),
    stops: own.filter((t) => t.exitReason !== null && STOPS.has(t.exitReason)).length,
    readings: readingsOf(v?.arms.find((a) => a.arm === arm)),
    held: { trades: held, net: held.length === 0 ? null : whole(held, (t) => t.net), oldestMark: marks[0] ?? null },
    rules: rulesOf(strategy, readSettings(config)),
    arms: x.arms.map((a) => a.arm),
  };
}
