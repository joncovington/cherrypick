/**
 * MEIC's performance tab: every arm's net per condor and how sure it is, and what the arm picked went through.
 *
 * One set of rows per ledger, symbol and era is read, and the arm is picked out of it here, so no figure can
 * miss a filter another one obeys. The arm rows alone ignore the arm picked: they are where it is picked.
 * Prices from entry to close and the market's trend come from core (`readMeicRecordMarket`), joined to the
 * same rows by order id and session.
 */
import path from "node:path";
import type { Database as DatabaseHandle } from "better-sqlite3";
import {
  MEIC_CONTROL_ARM,
  PERFORMANCE_MODULE_SCHEMA,
  meicSetApartGroup,
  type MeicCut,
  type MeicEnding,
  type MeicEntryTime,
  type MeicQuartiles,
  type MeicRecord,
  type MeicRecordArm,
  type MeicRecordMarket,
  type MeicSign,
  type MeicTrend,
  type TradingMode,
} from "@console/shared";
import { EMPTY_RISK, equityCurve, riskSummary } from "../analytics/riskMetrics.js";
import type { ConsoleConfig } from "../config.js";
import { readExcursions } from "../services/excursionsBridge.js";
import { readModuleMetricsAsync } from "../services/metricsBridge.js";
import { retiredSince, standingsFor } from "./armStatus.js";
import { hasColumn, icArmOrNull, memoReadOnlyDb, num, str, suiteEra } from "./db.js";
import { readMeasurementBreaks } from "./integrity.js";
import { REGIME_DIMENSIONS, RESOLVED, closedEntryCash, endingSql, meicCol, scopeSql, type MeicScopeFilter } from "./meic.js";
import "./meicFeeFill.js";

const round2 = (v: number) => Math.round(v * 100) / 100;
const sum = (vs: readonly number[]) => vs.reduce((t, v) => t + v, 0);

/** Fewer sessions than this give no range, as `core.changes` reads no comparison under it. */
export const MIN_SESSIONS = 10;

/** Student's t for a two-sided 90% interval, by degrees of freedom. */
const T90 = [
  6.314, 2.92, 2.353, 2.132, 2.015, 1.943, 1.895, 1.86, 1.833, 1.812, 1.796, 1.782, 1.771, 1.761, 1.753, 1.746, 1.74, 1.734, 1.729, 1.725,
  1.721, 1.717, 1.714, 1.711, 1.708, 1.706, 1.703, 1.701, 1.699,
];
/** Past the table, the normal's 1.645 with its first correction for the sample. */
export const t90 = (df: number): number => T90[df - 1] ?? 1.645 + 1.524 / df;

export interface CondorRow {
  id: string;
  arm: string;
  symbol: string;
  day: string;
  /** As the ledger holds it, Eastern. */
  entryTime: string | null;
  gross: number;
  fees: number | null;
  net: number | null;
  credit: number | null;
  /** The credit as the closed trades' entry column shows it, unrounded. */
  entry: number | null;
  /** Null where the split was never recorded: it is inside `fees`. */
  settlement: number | null;
  /** Already inside `gross`. Null where none was modeled or measured. */
  slippage: number | null;
  lots: number;
  hour: number | null;
  /** The market readings it was entered without. */
  unread: string[];
  /** What it was entered into, as the ledger holds it; null where nothing was recorded. */
  gamma: "positive" | "negative" | null;
  ivPct: number | null;
  /** The further of the two short deltas from zero. */
  delta: number | null;
  width: number | null;
  ending: MeicEnding | null;
}

const signOf = (range: [number, number] | null): MeicSign =>
  range === null ? "few" : range[0] > 0 ? "up" : range[1] < 0 ? "down" : "unclear";

function around(mean: number, se: number, sessions: number): [number, number] | null {
  if (sessions < MIN_SESSIONS) return null;
  const half = t90(sessions - 1) * se;
  return [round2(mean - half), round2(mean + half)];
}

/** `rows` read together. Condors of one session answer to the same move, so the range is taken between
 *  sessions (each one's summed distance from the mean), not between condors. */
export function cutOf(rows: readonly CondorRow[]): MeicCut {
  const sessions = new Set(rows.map((r) => r.day)).size;
  const nets = rows.flatMap((r) => (r.net === null ? [] : [r.net]));
  if (nets.length < rows.length || rows.length === 0) {
    return { condors: rows.length, sessions, net: rows.length === 0 ? 0 : null, perCondor: null, range: null, sign: null };
  }
  const net = sum(nets);
  const mean = net / rows.length;
  const off = new Map<string, number>();
  for (const r of rows) off.set(r.day, (off.get(r.day) ?? 0) + r.net! - mean);
  const se = Math.sqrt((sessions / Math.max(1, sessions - 1)) * sum([...off.values()].map((v) => v * v))) / rows.length;
  const range = around(mean, se, sessions);
  return { condors: rows.length, sessions, net: round2(net), perCondor: round2(mean), range, sign: signOf(range) };
}

/** Each session's net per condor; null where any session holds a condor without a net. */
function byDay(rows: readonly CondorRow[]): Map<string, number> | null {
  const days = new Map<string, number[]>();
  for (const r of rows) {
    if (r.net === null) return null;
    const list = days.get(r.day);
    if (list === undefined) days.set(r.day, [r.net]);
    else list.push(r.net);
  }
  return new Map([...days].map(([day, nets]) => [day, sum(nets) / nets.length]));
}

/** An arm's net per condor less control's, session by session, over the sessions both closed one in. */
export function againstControl(rows: readonly CondorRow[], control: readonly CondorRow[]): MeicRecordArm["vsControl"] {
  const [mine, theirs] = [byDay(rows), byDay(control)];
  if (mine === null || theirs === null) return null;
  const gaps = [...mine].flatMap(([day, v]) => (theirs.has(day) ? [v - theirs.get(day)!] : []));
  const n = gaps.length;
  if (n === 0) return null;
  const mean = sum(gaps) / n;
  const sd = Math.sqrt(sum(gaps.map((g) => (g - mean) ** 2)) / Math.max(1, n - 1));
  const range = around(mean, sd / Math.sqrt(n), n);
  return { sessions: n, diff: round2(mean), range, sign: signOf(range) };
}

function outcomesOf(rows: readonly CondorRow[]): MeicRecord["own"]["outcomes"] {
  const nets = rows.flatMap((r) => (r.net === null ? [] : [r.net]));
  if (nets.length < rows.length || rows.length === 0) return null;
  const wins = nets.filter((n) => n > 0);
  const losses = nets.filter((n) => n <= 0);
  const avgWin = wins.length === 0 ? null : sum(wins) / wins.length;
  const avgLoss = losses.length === 0 ? null : sum(losses) / losses.length;
  const lost = -sum(losses);
  return {
    wins: wins.length,
    losses: losses.length,
    avgWin: avgWin === null ? null : round2(avgWin),
    avgLoss: avgLoss === null ? null : round2(avgLoss),
    breakEvenPct: avgWin === null || avgLoss === null ? null : (-avgLoss / (avgWin - avgLoss)) * 100,
    profitFactor: lost > 0 ? round2(sum(wins) / lost) : null,
  };
}

const HOURS: Array<{ key: MeicEntryTime; has: (h: number | null) => boolean }> = [
  { key: "early", has: (h) => h !== null && h < 11 },
  { key: "middle", has: (h) => h !== null && h >= 11 && h < 13 },
  { key: "late", has: (h) => h !== null && h >= 13 },
  { key: "none", has: (h) => h === null },
];

/** Breaks that are not a change to how the arm trades: an outage, how fast the loop ran, the roster itself. */
const NOT_A_RULE = new Set(["partial_session", "process_throttling", "arm_added", "arm_retired"]);

export function changesFor(db: DatabaseHandle, arm: string | null, first: string | undefined, last: string | undefined) {
  if (first === undefined || last === undefined) return [];
  const whose = (scope: string | null | undefined) => scope == null || scope === "*" || scope === arm;
  return readMeasurementBreaks(db)
    .filter((b) => whose(b.scope) && !NOT_A_RULE.has(b.key) && b.date > first && b.date <= last)
    .map(({ date, key, note }) => ({ date, key, note }))
    .reverse();
}

function ownOf(db: DatabaseHandle, rows: readonly CondorRow[], arm: string | null): MeicRecord["own"] {
  const days = new Map<string, { condors: number; net: number | null }>();
  for (const r of rows) {
    const d = days.get(r.day) ?? { condors: 0, net: 0 };
    days.set(r.day, { condors: d.condors + 1, net: d.net === null || r.net === null ? null : d.net + r.net });
  }
  const dated = [...days].sort(([a], [b]) => a.localeCompare(b)).map(([date, d]) => ({ date, ...d }));
  // Over the whole scope or not at all: ratios up to a gap would read as the scope's.
  const whole = dated.every((d) => d.net !== null);
  const risk = whole ? riskSummary(equityCurve(dated.map((d) => ({ date: d.date, net: d.net! })))) : EMPTY_RISK;
  const unread = new Map<string, number>();
  for (const r of rows) for (const u of r.unread) unread.set(u, (unread.get(u) ?? 0) + 1);
  const fees = rows.every((r) => r.fees !== null) ? round2(sum(rows.map((r) => r.fees!))) : null;
  return {
    ...cutOf(rows),
    gross: round2(sum(rows.map((r) => r.gross))),
    fees,
    oneLot: rows.every((r) => r.lots === 1),
    days: dated,
    outcomes: outcomesOf(rows),
    ratios: {
      sharpe: risk.sharpe,
      sortino: risk.sortino,
      calmar: risk.calmar,
      recovery: risk.recoveryFactor,
      sessions: dated.length,
      thin: risk.undersampledFlag,
    },
    byEntry: HOURS.flatMap(({ key, has }) => {
      const some = rows.filter((r) => has(r.hour));
      return some.length === 0 ? [] : [{ key, ...cutOf(some) }];
    }),
    changes: changesFor(db, arm, dated[0]?.date, dated[dated.length - 1]?.date),
    unread: [...unread].map(([reading, condors]) => ({ reading, condors })),
  };
}

export const ledgerOf = (config: ConsoleConfig, mode: TradingMode) =>
  path.join(config.paths.meicDir, mode === "live" ? "meic_trades.db" : "paper_trades.db");

/** What `closedEntryCash` reads beside the row's own, and the costs. */
const ENTRY_COLUMNS = [
  "put_credit",
  "call_credit",
  "put_stop_cost",
  "call_stop_cost",
  "status",
  "settlement_fees",
  "slippage_dollars",
  "entry_mid_at_submit",
];

/** The column defaults to 0, so a 0 is a figure only beside the mid it was measured from. */
function slippageOf(r: Record<string, unknown>): number | null {
  const v = num(r["slippage_dollars"]);
  return v === 0 && num(r["entry_mid_at_submit"]) === null ? null : v;
}

/** Every settled condor of the ledger, symbol and era, whatever its arm. */
function rowsIn(db: DatabaseHandle, scope: MeicScopeFilter): CondorRow[] {
  const sc = scopeSql(db, { ...scope, profile: null });
  const readings = REGIME_DIMENSIONS.filter(([, col]) => hasColumn(db, "ic_trades", col));
  return db
    .prepare<string[], Record<string, unknown>>(
      `SELECT ic_order_id, ${icArmOrNull(db) ?? "NULL"} AS arm, symbol, trade_date, entry_time, pnl, fees, net_credit, quantity,
              ${[...ENTRY_COLUMNS, "gex_positive_at_entry", "iv_pct_at_entry", "put_delta_at_entry", "call_delta_at_entry", "wing_width"]
                .map((c) => `${meicCol(db, c)} AS ${c}`)
                .join(", ")}, ${endingSql(db)} AS ending,
              ${meicCol(db, "dollar_multiplier")} AS dollar_multiplier${readings.map(([, col]) => `, ${col}`).join("")}
         FROM ic_trades WHERE ${RESOLVED} AND pnl IS NOT NULL${sc.and}`,
    )
    .all(...sc.params)
    .map((r) => {
      const gross = Number(r["pnl"]);
      const fees = num(r["fees"]);
      const lots = num(r["quantity"]) ?? 1;
      const credit = num(r["net_credit"]);
      const gamma = num(r["gex_positive_at_entry"]);
      const deltas = ["put_delta_at_entry", "call_delta_at_entry"].flatMap((c) => (num(r[c]) === null ? [] : [Math.abs(num(r[c])!)]));
      const hour = /(?:^|[T ])(\d{2}):/.exec(str(r["entry_time"]) ?? "");
      return {
        id: str(r["ic_order_id"]) ?? "",
        arm: str(r["arm"]) ?? "not recorded",
        symbol: str(r["symbol"]) ?? "",
        day: str(r["trade_date"]) ?? "",
        entryTime: str(r["entry_time"]),
        gross,
        fees,
        net: fees === null ? null : gross - fees,
        credit: credit === null ? null : credit * (num(r["dollar_multiplier"]) ?? 100) * lots,
        entry: closedEntryCash(r),
        settlement: num(r["settlement_fees"]),
        slippage: slippageOf(r),
        lots,
        hour: hour === null ? null : Number(hour[1]),
        unread: readings.filter(([, col]) => (str(r[col]) ?? "") === "").map(([name]) => name),
        gamma: gamma === null ? null : gamma === 0 ? "negative" : "positive",
        ivPct: num(r["iv_pct_at_entry"]),
        delta: deltas.length === 0 ? null : Math.max(...deltas),
        width: num(r["wing_width"]),
        ending: str(r["ending"]) as MeicEnding | null,
      };
    });
}

export const inPool = (r: Pick<CondorRow, "arm">) => meicSetApartGroup(r.arm) === null;
/** The rows the page below the arm list reads: the arm picked, or every arm of its own. */
export const picked = (rows: CondorRow[], scope: MeicScopeFilter) =>
  rows.filter(scope.profile === null ? inPool : (r) => r.arm === scope.profile);

/** `rowsIn`, kept until the ledger moves: a press of another arm, and the market read, want the same rows. */
export const rowsKept = (config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): CondorRow[] => {
  const dbPath = ledgerOf(config, mode);
  return memoReadOnlyDb<CondorRow[]>(dbPath, keyOf("rows", dbPath, { ...scope, profile: null }), [], (db) => rowsIn(db, scope));
};

const keyOf = (what: string, dbPath: string, s: MeicScopeFilter) =>
  `meic-record-${what}:${dbPath}:${JSON.stringify([s.symbol, s.profile, s.era])}`;

type Read = Omit<MeicRecord, "mode" | "arms"> & { arms: Array<Omit<MeicRecordArm, "retired">> };

export async function readMeicRecord(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): Promise<MeicRecord> {
  const dbPath = ledgerOf(config, mode);
  const none = cutOf([]);
  const empty: Read = {
    arms: [],
    pool: none,
    since: null,
    own: {
      ...none,
      gross: 0,
      fees: 0,
      oneLot: true,
      days: [],
      outcomes: null,
      ratios: { sharpe: null, sortino: null, calmar: null, recovery: null, sessions: 0, thin: false },
      byEntry: [],
      changes: [],
      unread: [],
    },
  };
  const read = memoReadOnlyDb<Read>(dbPath, keyOf("ledger", dbPath, scope), empty, (db) => {
    const all = rowsKept(config, mode, scope);
    const own = picked(all, scope);
    // Live is read one arm at a time and never set beside another.
    const listed = mode === "live" ? own : all;
    const pool = listed.filter(inPool);
    const byArm = new Map<string, CondorRow[]>();
    for (const r of listed) {
      const list = byArm.get(r.arm);
      if (list === undefined) byArm.set(r.arm, [r]);
      else list.push(r);
    }
    const control = mode === "live" ? [] : (byArm.get(MEIC_CONTROL_ARM) ?? []);
    return {
      arms: [...byArm].map(([arm, rows]) => ({
        arm,
        group: meicSetApartGroup(arm),
        ...cutOf(rows),
        vsControl: arm === MEIC_CONTROL_ARM ? null : againstControl(rows, control),
      })),
      pool: cutOf(pool),
      since: pool.reduce<string | null>((first, r) => (first === null || r.day < first ? r.day : first), null),
      own: ownOf(db, own, scope.profile),
    };
  });
  // Outside the memo, which only the ledger moves: the config says which arms still trade.
  const standing = await standingsFor(
    config,
    "meic",
    read.arms.map((a) => a.arm),
    retiredSince(config, "meic"),
  );
  const last = Number.NEGATIVE_INFINITY;
  return {
    ...read,
    mode,
    arms: read.arms
      .map((a) => ({ ...a, retired: a.group === null && (standing.get(a.arm)?.kind ?? "trading") !== "trading" }))
      .sort((a, b) => (b.perCondor ?? last) - (a.perCondor ?? last) || a.arm.localeCompare(b.arm)),
  };
}

/** The middle half, by linear interpolation between the two nearest. */
export function quartiles(values: readonly number[]): MeicQuartiles | null {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const at = (p: number) => {
    const i = (s.length - 1) * p;
    const lo = s[Math.floor(i)]!;
    return round2(lo + (s[Math.ceil(i)]! - lo) * (i - Math.floor(i)));
  };
  return { n: s.length, q: [at(0.25), at(0.5), at(0.75)] };
}

export const TRENDS: MeicTrend[] = ["uptrend", "range", "downtrend", "none"];

/** The market's trend each session opened into, by core from the daily bars before it. The one read, and so
 *  the same answer, for every page that asks core for MEIC's record. */
export async function trendRead(
  config: ConsoleConfig,
  mode: TradingMode,
): Promise<{ error: string | null; of: (r: Pick<CondorRow, "day">) => MeicTrend }> {
  const got = await readModuleMetricsAsync(
    ledgerOf(config, mode),
    PERFORMANCE_MODULE_SCHEMA.meic,
    suiteEra(config.paths.orchestratorConfig).from,
    null,
    null,
    Date.now(),
    true,
    mode === "paper",
  );
  const regime = got.metrics?.regime;
  const labels = regime?.ok === true ? regime.labels : null;
  return {
    error: labels === null ? (got.error ?? regime?.error ?? "the market's trend could not be read") : null,
    of: (r) => TRENDS.find((t) => t === labels?.[r.day]) ?? "none",
  };
}

export async function readMeicRecordMarket(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): Promise<MeicRecordMarket> {
  const dbPath = ledgerOf(config, mode);
  const rows = picked(rowsKept(config, mode, scope), scope);
  // Core's window is the suite's, not this ledger's eras, so prices are read whole and joined by order id.
  const [prices, trend] = await Promise.all([readExcursions("meic", dbPath), trendRead(config, mode)]);

  const seen = new Map((prices.data?.positions ?? []).map((p) => [p.id, p]));
  const priced = rows.flatMap((r) => (seen.has(r.id) && r.net !== null ? [{ ...r, net: r.net, at: seen.get(r.id)! }] : []));
  const winners = priced.filter((r) => r.net > 0);
  const losers = priced.filter((r) => r.net <= 0);

  return {
    mode,
    moves: {
      error: prices.ok ? null : (prices.error ?? "prices could not be read"),
      priced: priced.length,
      unpriced: rows.length - priced.length,
      winners: quartiles(winners.map((r) => r.at.mae)),
      losers: quartiles(losers.map((r) => r.at.mfe)),
      losersAhead: losers.filter((r) => r.credit !== null && r.at.mfe >= r.credit / 2).length,
    },
    trend: {
      error: trend.error,
      cuts:
        trend.error !== null
          ? []
          : TRENDS.flatMap((key) => {
              const some = rows.filter((r) => trend.of(r) === key);
              return some.length === 0 ? [] : [{ key, ...cutOf(some) }];
            }),
    },
  };
}
