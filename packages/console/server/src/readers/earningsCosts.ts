/**
 * Earnings' costs tab (`GET /api/earnings/costs`): what fees, settlement fees and slippage took from the
 * closed trades, by strategy, by side, by size of premium, by exit and over time. Gross less the three is
 * the net on every line. A trade that never recorded its slippage apart keeps its costs on a line of its own.
 */
import path from "node:path";
import {
  earningsSetApartGroup,
  type EarningsCostScope,
  type EarningsCostShares,
  type EarningsCostState,
  type EarningsCostSum,
  type EarningsCosts,
  type EarningsCostWay,
  type EarningsTradeRow,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { sessionDate } from "../services/report.js";
import { num, withReadOnlyDb } from "./db.js";
import { eraSince, isSettledClose, readTrades, tradeCol } from "./earnings.js";
import { EARNINGS_RULES, plusDays, poolOf, r2, sum, whole, type Json } from "./earningsCommon.js";

/** Where one size of premium ends and the next starts, in dollars. */
const SIZES = [0, 100, 200, 400];

interface Costed {
  strategy: string;
  arm: string | null;
  entered: string;
  premium: number | null;
  entry: number | null;
  exit: number | null;
  gross: number;
  net: number;
  reason: string;
  /** Whether fees and slippage were recorded apart. */
  split: boolean;
  /** Everything but settlement, each way. */
  fees: EarningsCostWay;
  slippage: EarningsCostWay;
  notSplit: EarningsCostWay;
  settlement: number;
  /** Whether its settlement fee was recorded. */
  settled: boolean;
}

const way = (a: number, b: number): EarningsCostWay => ({ in: r2(a), out: r2(b), both: r2(a + b) });
const NONE = way(0, 0);

/** A trade's costs by kind and side. `exit_cost` holds the settlement fee, and each side holds its slippage. */
function costed(t: EarningsTradeRow & { closedAt: string; gross: number; net: number }, c: Json): Costed {
  const [inCost, outCost, slipIn, slipOut] = ["entry_cost", "exit_cost", "entry_slippage", "exit_slippage"].map((k) => num(c[k]));
  const settlement = t.settlementFees ?? 0;
  const split = slipIn != null && slipOut != null && t.settlementFees !== null && inCost != null && outCost != null;
  const [a, b] = [inCost ?? 0, (outCost ?? 0) - settlement];
  return {
    strategy: t.strategy,
    arm: t.arm,
    entered: sessionDate(t.openedAt ?? t.closedAt)!,
    premium: t.entryCash === null ? null : Math.abs(t.entryCash),
    entry: t.entryCash,
    exit: t.exitCash,
    gross: t.gross,
    net: t.net,
    reason: t.exitReason ?? "none",
    split,
    fees: split ? way(a - slipIn, b - slipOut) : NONE,
    slippage: split ? way(slipIn, slipOut) : NONE,
    notSplit: split ? NONE : way(a, b),
    settlement,
    settled: t.settlementFees !== null,
  };
}

function sumOf(rows: readonly Costed[]): EarningsCostSum {
  const n = rows.length;
  // Never recorded is not zero.
  const kept = (known: (t: Costed) => boolean, f: (t: Costed) => number) => (rows.some(known) ? sum(rows, f) : null);
  const premium = whole(rows, (t) => t.premium);
  const gross = sum(rows, (t) => t.gross);
  const net = sum(rows, (t) => t.net);
  const cost = r2(gross - net);
  return {
    trades: n,
    premium,
    entry: whole(rows, (t) => t.entry),
    exit: whole(rows, (t) => t.exit),
    gross,
    fees: kept(
      (t) => t.split,
      (t) => t.fees.both,
    ),
    settlement: kept(
      (t) => t.settled,
      (t) => t.settlement,
    ),
    slippage: kept(
      (t) => t.split,
      (t) => t.slippage.both,
    ),
    notSplit: sum(rows, (t) => t.notSplit.both),
    notSplitTrades: rows.filter((t) => !t.split).length,
    cost,
    net,
    costEach: r2(cost / n),
    premiumEach: premium === null ? null : r2(premium / n),
    ofPremium: premium === null || premium === 0 ? null : (cost / premium) * 100,
  };
}

/** Each cost over the gross, in tenths of a percent handed out so that the parts add up to the whole. */
export function sharesOf(
  s: Pick<EarningsCostSum, "gross" | "cost" | "fees" | "settlement" | "slippage" | "notSplit">,
): EarningsCostShares | null {
  if (s.gross <= 0) return null;
  const keys = ["fees", "settlement", "slippage", "notSplit"] as const;
  const exact = keys.map((k) => ((s[k] ?? 0) / s.gross) * 1000);
  const all = Math.round((s.cost / s.gross) * 1000);
  const tenths = exact.map(Math.floor);
  const left = all - tenths.reduce((a, b) => a + b, 0);
  const next = keys.map((_, i) => i).sort((a, b) => exact[b]! - tenths[b]! - (exact[a]! - tenths[a]!));
  for (const i of next.slice(0, Math.max(0, left))) tenths[i]! += 1;
  const at = (i: number) => tenths[i]! / 10;
  return { fees: at(0), settlement: at(1), slippage: at(2), notSplit: at(3), all: all / 10 };
}

const waysOf = (rows: readonly Costed[], f: (t: Costed) => EarningsCostWay): EarningsCostWay => {
  const [a, b] = [sum(rows, (t) => f(t).in), sum(rows, (t) => f(t).out)];
  return { in: a, out: b, both: r2(a + b) };
};
const isLater = (t: Costed) => t.entered >= EARNINGS_RULES.midFrom;
const sideOf = (t: Costed): EarningsCostWay => ({
  in: t.fees.in + t.slippage.in + t.notSplit.in,
  out: t.fees.out + t.slippage.out + t.notSplit.out + t.settlement,
  both: 0,
});

const monday = (day: string) => plusDays(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7));

function scopeOf(strategy: string | null, rows: readonly Costed[]): EarningsCostScope {
  const s = sumOf(rows);
  const split = rows.filter((t) => t.split);
  const [later, older] = [split.filter(isLater), split.filter((t) => !isLater(t))];
  const laterAll = waysOf(later, sideOf);
  const pick = (f: (t: Costed) => boolean) => rows.filter(f);
  const each = (part: readonly Costed[]) => (part.length === 0 ? null : { trades: part.length, costEach: sumOf(part).costEach });
  const reasons = [...new Set(rows.map((t) => t.reason))];
  const weeks: EarningsCostScope["weeks"] = [];
  const days = rows.map((t) => t.entered).sort();
  for (let from = monday(days[0]!); from <= days.at(-1)!; from = plusDays(from, 7)) {
    const own = pick((t) => monday(t.entered) === from);
    const a = (f: (w: EarningsCostSum) => number) => (own.length === 0 ? 0 : r2(f(sumOf(own)) / own.length));
    weeks.push({
      from,
      trades: own.length,
      cost: a((w) => w.cost),
      fees: a((w) => w.fees ?? 0),
      settlement: a((w) => w.settlement ?? 0),
      slippage: a((w) => w.slippage ?? 0),
      notSplit: a((w) => w.notSplit),
    });
  }
  return {
    strategy,
    sum: s,
    shares: sharesOf(s),
    twice: s.slippage === null || s.notSplitTrades > 0 ? null : r2(s.net - s.slippage),
    ways: {
      fees: waysOf(rows, (t) => t.fees),
      settlement: way(0, s.settlement ?? 0),
      later: {
        ...waysOf(later, (t) => t.slippage),
        trades: later.length,
        inEach: later.length === 0 ? 0 : r2(laterAll.in / later.length),
        outEach: later.length === 0 ? 0 : r2(laterAll.out / later.length),
      },
      older: { ...waysOf(older, (t) => t.slippage), trades: older.length },
      notSplit: waysOf(rows, (t) => t.notSplit),
      all: waysOf(rows, sideOf),
    },
    premiums: SIZES.map((from, i) => ({ from, to: SIZES[i + 1] ?? null }))
      .map((b) => ({ ...b, own: pick((t) => t.premium !== null && t.premium >= b.from && (b.to === null || t.premium < b.to)) }))
      .filter((b) => b.own.length > 0)
      .map(({ own, ...b }) => ({ ...b, sum: sumOf(own) })),
    exits: reasons
      .map((reason) => ({ reason, sum: sumOf(pick((t) => t.reason === reason)) }))
      .sort((a, b) => b.sum.trades - a.sum.trades || a.reason.localeCompare(b.reason)),
    weeks,
    months: [...new Set(days.map((d) => d.slice(0, 7)))].map((month) => ({ month, sum: sumOf(pick((t) => t.entered.startsWith(month))) })),
    before: each(pick((t) => !isLater(t))),
    since: each(pick(isLater)),
  };
}

const stateOf = (s: EarningsCostSum): EarningsCostState => (s.net > 0 ? "ahead" : s.gross > 0 ? "took" : "lost");

export function readEarningsCosts(config: ConsoleConfig, era: string | null): EarningsCosts {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const since = eraSince(config, era);
  const { pooled, isApart } = poolOf(config);
  // The trades first: one that closes between the two reads is then in neither.
  const closed = readTrades(dbPath, "paper", since).filter(isSettledClose);
  const parts = withReadOnlyDb<Map<string, Json>>(dbPath, new Map(), (db) => {
    const cols = ["entry_cost", "exit_cost", "entry_slippage", "exit_slippage"].map((c) => `${tradeCol(db, c)} AS ${c}`).join(", ");
    return new Map(
      db
        .prepare<[], Json>(`SELECT order_id, ${cols} FROM trades`)
        .all()
        .map((r) => [String(r["order_id"]), r]),
    );
  });
  const rows = closed.map((t) => costed(t, parts.get(t.orderId) ?? {}));
  const own = rows.filter((t) => pooled(t.arm));
  const apart = rows.filter((t) => isApart(t.arm));
  const retired = (s: string) => (EARNINGS_RULES.retired as readonly string[]).includes(s);
  const by = [...new Set(own.map((t) => t.strategy))]
    .map((s) =>
      scopeOf(
        s,
        own.filter((t) => t.strategy === s),
      ),
    )
    .sort(
      (a, b) =>
        Number(retired(a.strategy!)) - Number(retired(b.strategy!)) ||
        b.sum.trades - a.sum.trades ||
        a.strategy!.localeCompare(b.strategy!),
    );
  const group = (key: "filtered" | "exit" | "advised") => apart.filter((t) => earningsSetApartGroup(t.arm!) === key);
  const line = (key: "filtered" | "exit" | "advised", part: Costed[]) => {
    const arms = [...new Set(part.map((t) => t.arm!))];
    return { key, arm: arms.length === 1 ? arms[0]! : null, arms: arms.length, sum: sumOf(part) };
  };
  const together = (key: "filtered" | "advised") => (group(key).length === 0 ? [] : [line(key, group(key))]);
  const exits = [...new Set(group("exit").map((t) => t.arm!))].sort().reverse();
  return {
    since,
    midFrom: EARNINGS_RULES.midFrom,
    scopes: own.length === 0 ? [] : [scopeOf(null, own), ...by],
    states: by.map((s) => ({ strategy: s.strategy!, retired: retired(s.strategy!), state: stateOf(s.sum) })),
    apart: [
      ...together("filtered"),
      ...exits.map((arm) =>
        line(
          "exit",
          apart.filter((t) => t.arm === arm),
        ),
      ),
      ...together("advised"),
    ],
  };
}
