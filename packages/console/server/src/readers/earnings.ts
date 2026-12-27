import { inRange, NO_RANGE, type DateRange } from "./dateRange.js";
import fs from "node:fs";
import path from "node:path";
import {
  ADVISED_ARM_PREFIX,
  EARNINGS_STRATEGY_PREFIX,
  EXIT_ARM_PREFIX,
  FILTERED_ARM_PREFIX,
  earningsSetApartGroup,
  notEarningsSetApartClause,
} from "@console/shared";
import type {
  EarningsCloses,
  EarningsMiss,
  EarningsPayload,
  EarningsTradeRow,
  EarningsTradeTotals,
  EntryReviewRow,
  TradingMode,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { registryArms } from "./armStatus.js";
import { suiteEra, withReadOnlyDb, num, str, armColumnOf, hasColumn, type DatabaseHandle } from "./db.js";
import { pageArray, FIRST_PAGE, type PageRequest, type SortAccessors } from "./paging.js";
import { readMeasurementBreaks, readSchemaDrift } from "./integrity.js";
import { isoStamp, sessionDate } from "../services/report.js";
import { readFlaggedOrders } from "../services/verdictBridge.js";

/**
 * The era bound for earnings' multi-session surfaces.
 *
 * Earnings has no era column of its own — its boundary is the suite's `data_epoch` (the
 * 2026-08-21 advisor-era cutover, journaled in its measurement_breaks). "ALL" widens to full
 * history, the same convention MEIC's and flies' era scopes use; anything else means the current
 * era. Bounded on the ENTRY stamp: the rules in force at entry are what formed the trade, so a
 * position straddling the boundary belongs to the era that opened it.
 */
export function eraSince(config: ConsoleConfig, era: string | null): string | null {
  if (era === "ALL") return null;
  return suiteEra(config.paths.orchestratorConfig).from;
}

/** Whether an epoch/ISO stamp falls on/after `since` (null since = no bound; null stamp = keep,
 *  because "not recorded" must not silently vanish from a browse). */
function onOrAfter(stamp: unknown, since: string | null): boolean {
  if (since === null) return true;
  const session = sessionDate(stamp);
  return session === null || session >= since;
}

const STRAT_TEST = EARNINGS_STRATEGY_PREFIX;

/**
 * SQL that keeps the books the registry holds and drops history (`core.registry`, #1579): a past
 * advisor twin opened beside its book with identical legs, so summing both per strategy counted every
 * paired trade twice -- iron_fly read −$6,489 where its book alone was −$2,851 (2026-10-23). A row
 * with no arm at all predates the column and stays. Where the config cannot say which books run,
 * the books are those earnings' loop manages (`paper_loop.managed_book`: a `strat_test:` book), so a
 * lost config never pools the twins back in.
 */
function registryBooksOnly(db: DatabaseHandle, config: ConsoleConfig): string {
  const books = registryArms(config, "earnings");
  const arm = armColumnOf(db, "trades");
  if (books === null) return `(${arm} IS NULL OR substr(${arm}, 1, ${STRAT_TEST.length}) = '${STRAT_TEST}')`;
  const list = [...books].map((b) => `'${b.replace(/'/g, "''")}'`).join(", ");
  return `(${arm} IS NULL OR ${arm} IN (${list}))`;
}

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

/** A `trades` column, or NULL where the ledger lacks it (the live ledger's reduced schema). */
export function tradeCol(db: DatabaseHandle, name: string): string {
  return hasColumn(db, "trades", name) ? name : "NULL";
}

/**
 * How a closed trade left: its expired legs settled with something in the money, they expired
 * worthless, or it was traded out. A calendar whose front month settled and whose back month was
 * sold is `settled` when the front finished in the money, else `closed`.
 */
export function earningsExitKind(exitReason: string | null, settlementFees: number | null): EarningsTradeRow["exitKind"] {
  if (exitReason === null) return null;
  const itm = (settlementFees ?? 0) > 0;
  if (exitReason === "expired") return itm ? "settled" : "expired";
  if (exitReason === "front_expiry") return itm ? "settled" : "closed";
  return "closed";
}

/** The per-share net price from the ledger's quantity-scaled `entry_credit`. No quantity reads as
 *  one contract (older rows); a zero or negative one cannot be divided out and is not a price. */
export function perShare(credit: number | null, quantity: number | null): number | null {
  if (credit === null) return null;
  const qty = quantity ?? 1;
  return qty > 0 ? Math.round((credit / qty) * 10_000) / 10_000 : null;
}

/**
 * The standard's money columns for one trade. `pnl` is GROSS and the costs sit in
 * entry_cost + exit_cost, which carry the slippage charge and (exit_cost) any settlement fee;
 * each comes out once, so net stays `pnl − entry_cost − exit_cost` (core.ledgers' earnings rule).
 *
 * `entry_credit` is stored ALREADY multiplied by quantity (`strat_test_harness`: per-contract credit
 * x quantity; `pnl = (entry_credit − exit_debit) x 100`), so the whole-position entry cash is
 * x100 alone, and the per-share price divides the quantity back out. Multiplying by quantity here
 * overstated every multi-contract row and broke entry + exit = gross (packages/earnings fixed the
 * same mistake in `management.unrealized_pnl`, #426).
 */
function earningsTradeCash(
  r: Record<string, unknown>,
): Pick<EarningsTradeRow, "entryCash" | "exitCash" | "exitKind" | "exitReason" | "gross" | "fees" | "settlementFees" | "slippage" | "net"> {
  const credit = num(r["entry_credit"]);
  const gross = num(r["pnl"]);
  const closed = r["closed_at"] != null && gross !== null;
  const costs = r["entry_cost"] == null && r["exit_cost"] == null ? null : (num(r["entry_cost"]) ?? 0) + (num(r["exit_cost"]) ?? 0);
  const settlementFees = closed ? num(r["settlement_fees"]) : null;
  const slips = [num(r["entry_slippage"]), num(r["exit_slippage"])];
  const slippage = slips[0] === null && slips[1] === null ? null : round2((slips[0] ?? 0) + (slips[1] ?? 0));
  const entryCash = credit !== null ? round2(credit * 100) : null;
  const exitReason = str(r["exit_reason"]);
  return {
    entryCash,
    exitCash: closed && entryCash !== null ? round2(gross - entryCash) : null,
    exitKind: closed ? earningsExitKind(exitReason, settlementFees) : null,
    exitReason,
    gross,
    fees: costs === null ? null : round2(costs - (settlementFees ?? 0) - (slippage ?? 0)),
    settlementFees,
    slippage,
    net: gross === null || costs === null ? null : round2(gross - costs),
  };
}

/** A closed trade whose money is whole: closed, with a gross and a net. The one rule the summary's
 *  tiles and the closes list both count by. */
export function isSettledClose(t: EarningsTradeRow): t is EarningsTradeRow & { closedAt: string; gross: number; net: number } {
  return t.closedAt !== null && t.gross !== null && t.net !== null;
}

export function readTrades(dbPath: string, mode: TradingMode, since: string | null): EarningsTradeRow[] {
  return withReadOnlyDb<EarningsTradeRow[]>(dbPath, [], (db) =>
    db
      .prepare<[], Record<string, unknown>>(
        // `profile` until earnings' column moves; resolved per file, the live ledger included.
        `SELECT order_id, symbol, strategy, expiration, entry_credit, pnl, quantity, entry_cost, exit_cost,
                opened_at, closed_at, ${armColumnOf(db, "trades")} AS arm,
                ${tradeCol(db, "exit_reason")} AS exit_reason,
                ${tradeCol(db, "entry_slippage")} AS entry_slippage,
                ${tradeCol(db, "exit_slippage")} AS exit_slippage,
                ${tradeCol(db, "settlement_fees")} AS settlement_fees
           FROM trades ORDER BY opened_at DESC`,
      )
      .all()
      // In JS rather than SQL: opened_at is an epoch float and sessionDate already owns the
      // stamp-to-session conversion — a second implementation in SQL would be free to disagree.
      .filter((r: Record<string, unknown>) => onOrAfter(r["opened_at"], since))
      .map((r: Record<string, unknown>) => ({
        mode,
        orderId: String(r["order_id"] ?? ""),
        symbol: str(r["symbol"]) ?? "",
        strategy: str(r["strategy"]) ?? "",
        expiration: str(r["expiration"]),
        entryCredit: perShare(num(r["entry_credit"]), num(r["quantity"])),
        quantity: num(r["quantity"]),
        ...earningsTradeCash(r),
        // Epoch floats in this store, not strings — see isoStamp.
        openedAt: isoStamp(r["opened_at"]),
        closedAt: isoStamp(r["closed_at"]),
        arm: str(r["arm"]),
        flag: null,
      })),
  );
}

function readReviews(dbPath: string, mode: TradingMode, since: string | null): EntryReviewRow[] {
  return withReadOnlyDb<EntryReviewRow[]>(dbPath, [], (db) => {
    const has = db.prepare<[], Record<string, unknown>>("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_reviews'").get();
    if (has === undefined) return [];
    return db
      .prepare<[], Record<string, unknown>>(
        `SELECT scan_date, symbol, timing, winrate, iv_rv_ratio, expected_move,
                selected, reason
           FROM entry_reviews ORDER BY id DESC`,
      )
      .all()
      .filter((r: Record<string, unknown>) => since === null || (str(r["scan_date"]) ?? "") >= since)
      .map((r: Record<string, unknown>) => ({
        mode,
        scanDate: str(r["scan_date"]) ?? "",
        symbol: str(r["symbol"]) ?? "",
        timing: str(r["timing"]),
        winrate: num(r["winrate"]),
        ivRvRatio: num(r["iv_rv_ratio"]),
        expectedMove: num(r["expected_move"]),
        selected: r["selected"] === 1,
        reason: str(r["reason"]),
      }));
  });
}

const MISS_KINDS: ReadonlyArray<EarningsMiss["kind"]> = ["fail", "may_clear", "near", "missing"];

export interface UpcomingEarningsRow {
  symbol: string;
  earningsDate: string;
  timing: string | null;
  price: number | null;
  expectedMovePct: number | null;
  ivRvRatio: number | null;
  termStructure: number | null;
  winrate: number | null;
  ivRank: number | null;
  tier: string;
  tierReasons: string[];
  /** Empty for a reading saved before the scan kept them. */
  tierMisses: EarningsMiss[];
}

export interface SymbolWatchPayload {
  passStartedAt: number | null;
  passCompletedAt: number | null;
  done: number;
  total: number;
  rows: UpcomingEarningsRow[];
}

/**
 * The earnings module's forward-preview scan (symbol_watch.json), written by
 * its paper loop's morning forward-scan phase — read with a plain JSON parse, never written. A
 * missing/mid-pass file degrades to an empty result with the pass status.
 */
export function readSymbolWatch(config: ConsoleConfig): SymbolWatchPayload {
  const empty: SymbolWatchPayload = { passStartedAt: null, passCompletedAt: null, done: 0, total: 0, rows: [] };
  let raw: Record<string, unknown>;
  try {
    raw = JSON.parse(fs.readFileSync(path.join(config.paths.earningsDir, "symbol_watch.json"), "utf-8")) as Record<string, unknown>;
  } catch {
    return empty;
  }
  const symbols = raw["symbols"];
  const rows: UpcomingEarningsRow[] = [];
  if (typeof symbols === "object" && symbols !== null) {
    for (const entry of Object.values(symbols as Record<string, Record<string, unknown>>)) {
      const sym = str(entry["symbol"]);
      const date = str(entry["earnings_date"]);
      if (sym === null || date === null) continue;
      rows.push({
        symbol: sym,
        earningsDate: date,
        timing: str(entry["earnings_timing"]),
        price: num(entry["price"]),
        expectedMovePct: num(entry["expected_move_pct"]),
        ivRvRatio: num(entry["iv_rv_ratio"]),
        termStructure: num(entry["term_structure"]),
        winrate: num(entry["winrate"]),
        ivRank: num(entry["iv_rank"]),
        tier: str(entry["tier"]) ?? "unknown",
        tierReasons: Array.isArray(entry["tier_reasons"]) ? entry["tier_reasons"].map(String) : [],
        tierMisses: (Array.isArray(entry["tier_misses"]) ? (entry["tier_misses"] as Array<Record<string, unknown>>) : []).flatMap((m) =>
          MISS_KINDS.includes(m["kind"] as EarningsMiss["kind"])
            ? {
                criterion: String(m["criterion"]),
                kind: m["kind"] as EarningsMiss["kind"],
                measured: num(m["measured"]),
                needs: num(m["needs"]),
              }
            : [],
        ),
      });
    }
  }
  rows.sort((a, b) =>
    a.earningsDate === b.earningsDate ? a.symbol.localeCompare(b.symbol) : a.earningsDate.localeCompare(b.earningsDate),
  );
  return {
    passStartedAt: num(raw["pass_started_at"]),
    passCompletedAt: num(raw["pass_completed_at"]),
    done: num(raw["done"]) ?? 0,
    total: num(raw["total"]) ?? 0,
    rows,
  };
}

/** The strategy dashboard's significance target — the sample a strategy needs to mean something. */
const SIGNIFICANT_TARGET = 30;
const DIRECTIONAL_TARGET = 10;

export interface EarningsDetail {
  mode: TradingMode;
  /** Closed-trade equity by settlement date, for cumulative and rolling windows. */
  equity: Array<{ date: string; net: number; cumulative: number }>;
  perStrategy: Array<{
    strategy: string;
    trades: number;
    winRatePct: number | null;
    profitFactor: number | null;
    expectancy: number | null;
    net: number;
    sharpe: number | null;
    maxDrawdown: number;
    maxDrawdownPct: number | null;
    avgIvCrushPts: number | null;
    ivSample: number;
    sampleProgress: number;
    significant: boolean;
    directional: boolean;
    curve: Array<{ i: number; equity: number; drawdown: number }>;
  }>;
  /** IV/RV × dispersion buckets — where the sample actually lives. */
  regimeHeat: {
    ivRvBuckets: string[];
    dispersionBuckets: string[];
    cells: Array<{ strategy: string; ivRv: string; dispersion: string; trades: number }>;
  };
  capitalAtRisk: number;
  openCount: number;
}

function bucketIvRv(v: number | null): string {
  if (v === null) return "unknown";
  if (v < 1.0) return "<1.0";
  if (v < 1.2) return "1.0–1.2";
  if (v < 1.5) return "1.2–1.5";
  return "≥1.5";
}

function bucketDispersion(v: number | null): string {
  if (v === null) return "unknown";
  if (v < 0.02) return "<2%";
  if (v < 0.04) return "2–4%";
  if (v < 0.07) return "4–7%";
  return "≥7%";
}

export function readEarningsDetail(config: ConsoleConfig, mode: TradingMode, era: string | null = null): EarningsDetail {
  const since = eraSince(config, era);
  const file = mode === "live" ? "earnings_trades.db" : "paper_trades.db";
  const dbPath = path.join(config.paths.earningsDir, file);
  const empty: EarningsDetail = {
    mode,
    equity: [],
    perStrategy: [],
    regimeHeat: { ivRvBuckets: [], dispersionBuckets: [], cells: [] },
    capitalAtRisk: 0,
    openCount: 0,
  };
  return withReadOnlyDb<EarningsDetail>(dbPath, empty, (db) => {
    // The strategy arms' alone: the registry also holds the filtered and exit arms, which trade the
    // same events again, so they are set apart here as on every other earnings figure.
    const [pooledClause, pooledParams] = notEarningsSetApartClause(`COALESCE(${armColumnOf(db, "trades")}, '')`);
    const closed = db
      .prepare<string[], Record<string, unknown>>(
        `SELECT strategy, symbol, opened_at, closed_at, entry_iv, exit_iv, entry_context, capital_at_risk,
                pnl - COALESCE(entry_cost, 0) - COALESCE(exit_cost, 0) AS net
           FROM trades WHERE closed_at IS NOT NULL AND pnl IS NOT NULL AND ${registryBooksOnly(db, config)} AND ${pooledClause}
          ORDER BY closed_at`,
      )
      .all(...pooledParams)
      .filter((r) => onOrAfter(r["opened_at"], since));

    // --- daily equity ---
    const byDate = new Map<string, number>();
    for (const r of closed) {
      const d = sessionDate(r["closed_at"]);
      if (d === null) continue;
      byDate.set(d, (byDate.get(d) ?? 0) + Number(r["net"]));
    }
    let cum = 0;
    const equity = [...byDate.entries()]
      .sort((a, b) => a[0].localeCompare(b[0]))
      .map(([date, net]) => {
        cum += net;
        return { date, net, cumulative: cum };
      });

    // --- per strategy ---
    const groups = new Map<string, Array<Record<string, unknown>>>();
    for (const r of closed) {
      const k = String(r["strategy"] ?? "?");
      let list = groups.get(k);
      if (list === undefined) {
        list = [];
        groups.set(k, list);
      }
      list.push(r);
    }
    const perStrategy = [...groups.entries()]
      .map(([strategy, rs]) => {
        const nets = rs.map((r) => Number(r["net"]));
        const wins = nets.filter((n) => n > 0);
        const losses = nets.filter((n) => n < 0);
        const gw = wins.reduce((s, n) => s + n, 0);
        const gl = Math.abs(losses.reduce((s, n) => s + n, 0));
        const net = nets.reduce((s, n) => s + n, 0);
        // Trade-level Sharpe: mean/sd of per-trade nets (not annualized — an
        // earnings trade is an event, not a period).
        const mean = nets.length > 0 ? net / nets.length : 0;
        const sd = nets.length >= 2 ? Math.sqrt(nets.reduce((s, n) => s + (n - mean) ** 2, 0) / (nets.length - 1)) : null;
        let running = 0;
        let peak = 0;
        let maxdd = 0;
        const curve = nets.map((n, i) => {
          running += n;
          peak = Math.max(peak, running);
          maxdd = Math.max(maxdd, peak - running);
          return { i, equity: running, drawdown: peak - running };
        });
        const ivPairs = rs
          .map((r) => {
            const a = num(r["entry_iv"]);
            const b = num(r["exit_iv"]);
            return a !== null && b !== null ? (a - b) * 100 : null;
          })
          .filter((v): v is number => v !== null);
        const capital = rs.reduce((s, r) => s + (num(r["capital_at_risk"]) ?? 0), 0);
        return {
          strategy,
          trades: rs.length,
          winRatePct: wins.length + losses.length > 0 ? (wins.length / (wins.length + losses.length)) * 100 : null,
          profitFactor: gl > 0 ? gw / gl : null,
          expectancy: nets.length > 0 ? net / nets.length : null,
          net,
          sharpe: sd !== null && sd !== 0 ? Math.round((mean / sd) * 1000) / 1000 : null,
          maxDrawdown: maxdd,
          maxDrawdownPct: capital > 0 ? (maxdd / capital) * 100 : null,
          avgIvCrushPts: ivPairs.length > 0 ? ivPairs.reduce((s, v) => s + v, 0) / ivPairs.length : null,
          ivSample: ivPairs.length,
          sampleProgress: Math.min(1, rs.length / SIGNIFICANT_TARGET),
          significant: rs.length >= SIGNIFICANT_TARGET,
          directional: rs.length >= DIRECTIONAL_TARGET,
          curve,
        };
      })
      .sort((a, b) => b.net - a.net);

    // --- regime heat: where the sample lives ---
    const cellMap = new Map<string, number>();
    const ivRvSet = new Set<string>();
    const dispSet = new Set<string>();
    for (const r of closed) {
      let ctx: Record<string, unknown> = {};
      try {
        ctx = JSON.parse(String(r["entry_context"] ?? "{}")) as Record<string, unknown>;
      } catch {
        /* untagged */
      }
      const iv = bucketIvRv(num(ctx["iv_rv_ratio"]));
      const dp = bucketDispersion(num(ctx["dispersion"]));
      ivRvSet.add(iv);
      dispSet.add(dp);
      const key = `${String(r["strategy"])}|${iv}|${dp}`;
      cellMap.set(key, (cellMap.get(key) ?? 0) + 1);
    }
    const cells = [...cellMap.entries()].map(([k, trades]) => {
      const [strategy, ivRv, dispersion] = k.split("|");
      return { strategy: strategy!, ivRv: ivRv!, dispersion: dispersion!, trades };
    });

    // The rejection histogram used to be built here, straight off scan_log. It disagreed with
    // screen_report about which gate to move -- it pooled four incompatible reason vocabularies and
    // had no sole-blocker column, so it ranked gates that fire constantly but never alone. The
    // classified version now comes from the module itself, via /api/earnings/screen.
    // The desk's exposure row: the strategy arms' open positions, the twins set apart (#2152).
    const openRow =
      db
        .prepare<string[], Record<string, unknown>>(
          `SELECT COALESCE(SUM(capital_at_risk), 0) AS c, COUNT(*) AS n FROM trades WHERE closed_at IS NULL AND ${pooledClause}`,
        )
        .get(...pooledParams) ?? {};
    const capitalAtRisk = num(openRow["c"]) ?? 0;
    const openCount = Math.round(num(openRow["n"]) ?? 0);

    return {
      mode,
      equity,
      perStrategy,
      regimeHeat: {
        ivRvBuckets: [...ivRvSet].sort(),
        dispersionBuckets: [...dispSet].sort(),
        cells,
      },
      capitalAtRisk,
      openCount,
    };
  });
}

export interface EarningsAnalytics {
  mode: TradingMode;
  /** Strategy-dashboard KPIs: net = pnl − entry_cost − exit_cost on closed trades. */
  /** `sessions`: the sessions with a close, as core.metrics counts them. `held`: the strategy arms'
   *  positions open now (a twin's is not in it). `arms`: the registry's arm count, which names the scope. */
  kpis: {
    totalNet: number;
    closedTrades: number;
    expectancy: number | null;
    strategiesActive: number;
    sessions: number;
    held: number;
    arms: number;
  };
  /** Every open position, the twins' included: the positions tab lists the book whole. */
  openPositions: Array<{
    strategy: string;
    symbol: string;
    quantity: number | null;
    /** Net entry price per share, signed (credit +, debit −). */
    price: number | null;
    /** Whole-position entry cash, signed: price x 100 x quantity. */
    credit: number | null;
    netOfCost: number | null;
    maxLoss: number | null;
    entryCost: number | null;
    expiration: string | null;
  }>;
  weekly: Array<{ week: string; net: number }>;
  /** The advised twins, set apart from every figure above (`earningsSetApartGroup`): how many arms
   *  closed a trade in the era, their trades and their net together, on a line of its own. */
  setApart: { arms: number; trades: number; net: number };
  /** The filtered arm (#2110), set apart in the same way: its arms, trades and net together. */
  filtered: { arms: number; trades: number; net: number };
  /** The exit arms (protect-breakeven on the condor, hold-3 on the expected move butterfly), set apart in the same way. */
  exitArm: { arms: number; trades: number; net: number };
}

export function readEarningsAnalytics(config: ConsoleConfig, mode: TradingMode, era: string | null = null): EarningsAnalytics {
  const since = eraSince(config, era);
  const file = mode === "live" ? "earnings_trades.db" : "paper_trades.db";
  const dbPath = path.join(config.paths.earningsDir, file);
  const empty: EarningsAnalytics = {
    mode,
    kpis: { totalNet: 0, closedTrades: 0, expectancy: null, strategiesActive: 0, sessions: 0, held: 0, arms: 0 },
    openPositions: [],
    weekly: [],
    setApart: { arms: 0, trades: 0, net: 0 },
    filtered: { arms: 0, trades: 0, net: 0 },
    exitArm: { arms: 0, trades: 0, net: 0 },
  };
  return withReadOnlyDb<EarningsAnalytics>(dbPath, empty, (db) => {
    const arm = `COALESCE(${armColumnOf(db, "trades")}, '')`;
    // The set-apart split, applied once here: the console gets the strategy arms and the twins apart.
    const [pooledClause, pooledParams] = notEarningsSetApartClause(arm);
    // Era-bounded on the ENTRY stamp; open positions below stay unbounded because "open" is
    // current by definition.
    const closedRows = (where: string, params: string[]) =>
      db
        .prepare<string[], Record<string, unknown>>(
          `SELECT opened_at, closed_at, strategy, ${arm} AS arm,
                  pnl - COALESCE(entry_cost, 0) - COALESCE(exit_cost, 0) AS net
             FROM trades WHERE closed_at IS NOT NULL AND pnl IS NOT NULL AND ${where}`,
        )
        .all(...params)
        .filter((r) => onOrAfter(r["opened_at"], since));
    // The pooled figures are the strategy arms' alone (owner's call, 2026-12-06): an advised twin is
    // left out even where the registry still holds it.
    const closed = closedRows(`${registryBooksOnly(db, config)} AND ${pooledClause}`, pooledParams);
    const twins = closedRows(`${arm} GLOB ?`, [`${ADVISED_ARM_PREFIX}*`]);
    const filtered = closedRows(`${arm} GLOB ?`, [`${FILTERED_ARM_PREFIX}*`]);
    const exitRows = closedRows(`${arm} GLOB ?`, [`${EXIT_ARM_PREFIX}*`]);
    const totalNet = closed.reduce((s, r) => s + Number(r["net"]), 0);
    const strategies = new Set(closed.map((r) => String(r["strategy"])));

    const weeklyMap = new Map<string, number>();
    for (const r of closed) {
      const session = sessionDate(r["closed_at"]);
      if (session === null) continue;
      const d = new Date(session + "T00:00:00Z");
      if (Number.isNaN(d.getTime())) continue;
      // ISO week key YYYY-Www.
      const day = (d.getUTCDay() + 6) % 7;
      const thursday = new Date(d);
      thursday.setUTCDate(d.getUTCDate() - day + 3);
      const jan1 = new Date(Date.UTC(thursday.getUTCFullYear(), 0, 1));
      const week = Math.ceil(((thursday.getTime() - jan1.getTime()) / 86_400_000 + 1) / 7);
      const key = `${thursday.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
      weeklyMap.set(key, (weeklyMap.get(key) ?? 0) + Number(r["net"]));
    }

    const openRows = db
      .prepare<[], Record<string, unknown>>(
        `SELECT strategy, symbol, quantity, entry_credit, capital_at_risk, entry_cost, expiration, ${arm} AS arm
           FROM trades WHERE closed_at IS NULL ORDER BY expiration`,
      )
      .all();
    // The strategy arms' held: the books the registry holds, as `closed` is, and no twin.
    const held = Number(
      db
        .prepare<string[], Record<string, unknown>>(
          `SELECT COUNT(*) AS n FROM trades WHERE closed_at IS NULL AND ${registryBooksOnly(db, config)} AND ${pooledClause}`,
        )
        .get(...pooledParams)?.["n"] ?? 0,
    );
    const openPositions = openRows.map((r) => {
      const credit = num(r["entry_credit"]);
      const entryCost = num(r["entry_cost"]);
      return {
        strategy: str(r["strategy"]) ?? "?",
        symbol: str(r["symbol"]) ?? "?",
        quantity: num(r["quantity"]),
        // Per share, signed (credit +, debit −): the standard's one per-share column. The ledger's
        // entry_credit is already x contracts, so the quantity comes back out here.
        price: perShare(credit, num(r["quantity"])),
        // Whole-position entry cash: x100 alone, because entry_credit already carries every
        // contract. A 2026-09-25 change multiplied by quantity again, doubling a 2-lot.
        credit: credit !== null ? round2(credit * 100) : null,
        netOfCost: credit !== null ? round2(credit * 100 - (entryCost ?? 0)) : null,
        maxLoss: num(r["capital_at_risk"]),
        entryCost,
        expiration: str(r["expiration"]),
      };
    });

    return {
      mode,
      kpis: {
        totalNet,
        closedTrades: closed.length,
        expectancy: closed.length > 0 ? totalNet / closed.length : null,
        strategiesActive: strategies.size,
        sessions: new Set(closed.map((r) => sessionDate(r["closed_at"])).filter((d) => d !== null)).size,
        held,
        // The strategy arms the registry runs (no twin, and not the filtered arm it also holds); where
        // it cannot say, the arms that closed.
        arms: (() => {
          const reg = registryArms(config, "earnings");
          return reg === null ? strategies.size : [...reg].filter((a) => earningsSetApartGroup(a) === null).length;
        })(),
      },
      openPositions,
      setApart: {
        arms: new Set(twins.map((r) => String(r["arm"]))).size,
        trades: twins.length,
        net: round2(twins.reduce((s, r) => s + Number(r["net"]), 0)),
      },
      filtered: {
        arms: new Set(filtered.map((r) => String(r["arm"]))).size,
        trades: filtered.length,
        net: round2(filtered.reduce((s, r) => s + Number(r["net"]), 0)),
      },
      exitArm: {
        arms: new Set(exitRows.map((r) => String(r["arm"]))).size,
        trades: exitRows.length,
        net: round2(exitRows.reduce((s, r) => s + Number(r["net"]), 0)),
      },
      weekly: [...weeklyMap.entries()].sort((a, b) => a[0].localeCompare(b[0])).map(([week, net]) => ({ week, net })),
    };
  });
}

export interface EarningsPageRequest {
  trades: PageRequest;
  reviews: PageRequest;
}

export const EARNINGS_FIRST_PAGE: EarningsPageRequest = { trades: FIRST_PAGE, reviews: FIRST_PAGE };

/** The columns `/api/earnings` orders the whole closed list by. The date keys read the whole stamp, which
 *  orders the same days and keeps a day's trades in their clock order. */
export const EARNINGS_HISTORY_SORTS: SortAccessors<EarningsTradeRow> = {
  opened: (r) => r.openedAt,
  closed: (r) => r.closedAt,
  sym: (r) => r.symbol,
  strategy: (r) => r.strategy,
  qty: (r) => r.quantity,
  price: (r) => r.entryCredit,
  entry: (r) => r.entryCash,
  exit: (r) => r.exitCash,
  gross: (r) => r.gross,
  fees: (r) => r.fees,
  settle: (r) => r.settlementFees,
  slip: (r) => r.slippage,
  net: (r) => r.net,
};

/**
 * Earnings browses both books at once — every row carries the mode of its
 * source DB. Because the list spans two stores, neither can page it: a LIMIT in
 * either one would cut rows the merged ordering has not placed yet. So both are
 * read whole, merged, ordered, and paged in memory. The cost is proportional to
 * the module's total trade count, which is small and grows by a handful a week;
 * the alternative — a per-store LIMIT — silently drops rows, which is what this
 * is here to stop.
 */
export async function readEarnings(
  config: ConsoleConfig,
  page: EarningsPageRequest = EARNINGS_FIRST_PAGE,
  era: string | null = null,
  range: DateRange = NO_RANGE,
  strategy: string | null = null,
): Promise<EarningsPayload> {
  const since = eraSince(config, era);
  const liveDb = path.join(config.paths.earningsDir, "earnings_trades.db");
  const paperDb = path.join(config.paths.earningsDir, "paper_trades.db");
  // The flag comes from the verdict's own rule list (the module's derivation), never re-derived here.
  const flags = await readFlaggedOrders();
  const trades = [
    ...readTrades(liveDb, "live", since),
    ...readTrades(paperDb, "paper", since).map((t) => ({ ...t, flag: flags.get(t.orderId) ?? null })),
  ].sort((a, b) => (b.openedAt ?? "").localeCompare(a.openedAt ?? ""));
  const reviews = [...readReviews(liveDb, "live", since), ...readReviews(paperDb, "paper", since)].sort((a, b) =>
    b.scanDate.localeCompare(a.scanDate),
  );
  // The methodology journal lives in the PAPER ledger -- the live one has no such table -- and the
  // breaks describe the module's rules, which govern both books. Five are on file, including the
  // 2026-08-12 lifecycle cutover that changed when a position is entered and closed.
  const integrity = withReadOnlyDb<EarningsPayload["integrity"]>(
    paperDb,
    { measurementBreaks: [], schemaDrift: [], books: { live: 0, paper: 0 }, breakDetail: [] },
    (db) => ({
      measurementBreaks: readMeasurementBreaks(db),
      schemaDrift: readSchemaDrift(db, EARNINGS_KNOWN_COLUMNS),
      books: {
        live: trades.filter((t) => t.mode === "live").length,
        paper: trades.filter((t) => t.mode === "paper").length,
      },
      breakDetail: db
        .prepare<[], Record<string, unknown>>("SELECT key, old_value, new_value FROM measurement_breaks ORDER BY break_date DESC, id DESC")
        .all()
        .map((r) => ({
          key: String(r["key"] ?? ""),
          from: typeof r["old_value"] === "string" ? r["old_value"] : null,
          to: typeof r["new_value"] === "string" ? r["new_value"] : null,
        })),
    }),
  );

  // The history table is the CLOSED trades; open positions have their own page. Totals over every
  // closed trade in scope, through the same arithmetic as each row. The date range bounds the close:
  // a result belongs to the day it was realised.
  // `strategies` lists every strategy with a close in scope, before the filter, so the picker keeps its choices.
  const inScope = trades.filter((t) => t.closedAt !== null && t.gross !== null && inRange(t.closedAt, range));
  const strategies = [...new Set(inScope.map((t) => t.strategy).filter((s) => s !== ""))].sort();
  const closed = strategy === null ? inScope : inScope.filter((t) => t.strategy === strategy);
  const totals = closed.reduce<EarningsTradeTotals>(
    (t, r) => ({
      trades: t.trades + 1,
      gross: round2(t.gross + (r.gross ?? 0)),
      fees: round2(t.fees + (r.fees ?? 0)),
      settlementFees: round2(t.settlementFees + (r.settlementFees ?? 0)),
      slippage: round2(t.slippage + (r.slippage ?? 0)),
      net: round2(t.net + (r.net ?? 0)),
    }),
    { trades: 0, gross: 0, fees: 0, settlementFees: 0, slippage: 0, net: 0 },
  );
  return {
    trades: pageArray(closed, page.trades, EARNINGS_HISTORY_SORTS),
    totals,
    strategies,
    reviews: pageArray(reviews, page.reviews),
    integrity,
  };
}

/**
 * The strategy arms' paper closes in a date range, newest first, for the summary's window (#1744):
 * the first `limit`, and how many there are. A twin's close is set apart here, once, so the page
 * lists what it gets. Bounded by the close, as the history is: a result belongs to the day it was
 * realised.
 */
export function readEarningsCloses(config: ConsoleConfig, range: DateRange, limit: number, mode: TradingMode = "paper"): EarningsCloses {
  const file = mode === "live" ? "earnings_trades.db" : "paper_trades.db";
  // The summary's scope: the suite era (`readEarnings` with no era), and the rows it tiles.
  const closed = readTrades(path.join(config.paths.earningsDir, file), mode, eraSince(config, null))
    .filter((t) => isSettledClose(t) && inRange(t.closedAt, range) && earningsSetApartGroup(t.arm ?? "") === null)
    .sort((a, b) => (b.closedAt ?? "").localeCompare(a.closedAt ?? ""));
  return { rows: closed.slice(0, limit), total: closed.length };
}

const EARNINGS_KNOWN_COLUMNS: Record<string, string[]> = {
  measurement_breaks: ["id", "break_date", "key", "old_value", "new_value", "note", "recorded_at"],
};
