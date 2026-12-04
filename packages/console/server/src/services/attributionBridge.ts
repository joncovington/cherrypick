import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync } from "./moduleCli.js";
import type {
  AttributionArm,
  AttributionArmResult,
  AttributionCause,
  AttributionClock,
  AttributionExit,
  AttributionMoney,
  AttributionOverBound,
  AttributionStep,
  AttributionTotals,
  AttributionTrade,
  AttributionTradeResult,
  ResidualReason,
} from "@console/shared";

/**
 * Greek P&L attribution, read from `python -m cherrypick.core.attribution`: a bridge, not a mirror.
 * Core splits each closed MEIC condor's marked P&L along its recorded quote path and sums an arm's
 * trades row by row; nothing here derives a figure. Two verbs, both read-only: `list` (the stored
 * attribution over a window, which the nightly `attribution-meic` job writes) and `read` (one
 * condor, with its steps priced on that call). Core's one writing verb, the job that fills the store,
 * is never asked for from here, and no store is named: the console's reads never write anything.
 *
 * A trade core cannot read is counted under its reason, a trade the nightly job has not priced yet
 * is counted as that, and neither is ever a zero. A module core does not read answers `read: false`
 * with its own reason.
 */

const UNAVAILABLE = "attribution unavailable — core.attribution could not be read";

function obj(raw: unknown): Record<string, unknown> {
  return typeof raw === "object" && raw !== null && !Array.isArray(raw) ? (raw as Record<string, unknown>) : {};
}
const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" ? v : null);

function money(o: Record<string, unknown>): AttributionMoney {
  return {
    theta: num(o["theta"]),
    vega: num(o["vega"]),
    delta: num(o["delta"]),
    gamma: num(o["gamma"]),
    vannaCharm: num(o["vanna_charm"]),
    residual: num(o["residual"]),
    marked: num(o["marked"]),
    unmarked: num(o["unmarked"]),
    gross: num(o["gross"]),
    fees: numOrNull(o["fees"]),
    settlement: numOrNull(o["settlement"]),
    net: numOrNull(o["net"]),
    thetaVega: num(o["theta_vega"]),
    crossingThetaVega: num(o["crossing_theta_vega"]),
    slippageInGross: numOrNull(o["slippage_in_gross"]),
  };
}

function counts(raw: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [reason, n] of Object.entries(obj(raw))) if (typeof n === "number") out[reason] = n;
  return out;
}

const REASONS: readonly string[] = ["quote_gap", "at_intrinsic", "model_miss"];

function cause(raw: unknown): AttributionCause | null {
  const o = obj(raw);
  const t0 = str(o["t0"]);
  const t1 = str(o["t1"]);
  if (t0 === null || t1 === null) return null;
  const reason = str(o["reason"]);
  return { t0, t1, residual: num(o["residual"]), reason: reason !== null && REASONS.includes(reason) ? (reason as ResidualReason) : null };
}

function clock(o: Record<string, unknown>): AttributionClock {
  return {
    clock: str(o["clock"]) ?? "trading",
    overnightFraction: numOrNull(o["overnight_fraction"]),
    nonTradingDayFraction: numOrNull(o["non_trading_day_fraction"]),
  };
}

function reasons(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(obj(raw))) if (typeof v === "string") out[k] = v;
  return out;
}

function totals(raw: unknown): AttributionTotals {
  const o = obj(raw);
  return {
    ...money(o),
    trades: num(o["trades"]),
    notPricedYet: num(o["not_priced_yet"]),
    overBound: num(o["over_bound"]),
    settlementNotRecorded: num(o["settlement_not_recorded"]),
    lowCoverage: num(o["low_coverage"]),
    unpricedLegSteps: num(o["unpriced_leg_steps"]),
    sessions: num(o["sessions"]),
    firstSession: str(o["first_session"]),
    lastSession: str(o["last_session"]),
    notRead: counts(o["not_read"]),
  };
}

/** `list`'s JSON as one arm's attribution: that arm's totals and its over-bound trades. An arm with
 *  no row in the window has zero trades, and whatever was not priced yet is still counted. Exported
 *  for its tests. */
export function normalizeArm(json: Record<string, unknown>, arm: string, window: { from: string | null; to: string | null }): AttributionArm {
  const bound = obj(json["residual_bound"]);
  const over: AttributionOverBound[] = (Array.isArray(json["over_bound"]) ? json["over_bound"] : [])
    .map(obj)
    .filter((r) => r["arm"] === arm)
    .map((r) => ({
      positionId: String(r["position_id"] ?? ""),
      arm: str(r["arm"]),
      session: str(r["session"]),
      entryTime: str(r["entry_time"]),
      residual: num(r["residual"]),
      marked: num(r["marked"]),
      cause: cause(r["cause"]),
    }));
  return {
    window,
    clock: clock(json),
    residualBound: { fraction: num(bound["fraction"]), floor: num(bound["floor"]) },
    coverageFloor: num(json["coverage_floor"]),
    reasons: reasons(json["reasons"]),
    totals: totals(obj(json["arms"])[arm]),
    overBound: over,
    pricedAt: str(obj(json["stored"])["priced_at"]),
  };
}

function step(raw: unknown): AttributionStep {
  const o = obj(raw);
  return {
    t0: str(o["t0"]) ?? "",
    t1: str(o["t1"]) ?? "",
    theta: num(o["theta"]),
    vega: num(o["vega"]),
    delta: num(o["delta"]),
    gamma: num(o["gamma"]),
    vannaCharm: num(o["vanna_charm"]),
    residual: num(o["residual"]),
    net: num(o["net"]),
    thetaVega: num(o["theta_vega"]),
    crossesClose: o["crosses_close"] === true,
    unpricedLegs: num(o["unpriced_legs"]),
    atIntrinsicLegs: num(o["at_intrinsic_legs"]),
  };
}

/** `read`'s JSON as one attributed trade. Exported for its tests. */
export function normalizeTrade(json: Record<string, unknown>): AttributionTrade {
  const exits: AttributionExit[] = (Array.isArray(json["exits"]) ? json["exits"] : []).map(obj).map((e) => ({
    side: str(e["side"]) ?? "",
    time: str(e["time"]) ?? "",
    reason: str(e["reason"]),
  }));
  return {
    ...money(json),
    positionId: String(json["position_id"] ?? ""),
    arm: str(json["arm"]),
    session: str(json["session"]),
    symbol: str(json["symbol"]),
    clock: clock(json),
    samples: num(json["samples"]),
    entryTime: str(json["entry_time"]) ?? "",
    exitTime: str(json["exit_time"]) ?? "",
    firstMark: str(json["first_mark"]) ?? "",
    lastMark: str(json["last_mark"]) ?? "",
    coverage: numOrNull(json["coverage"]),
    overBound: json["over_bound"] === true,
    overBoundCause: cause(json["over_bound_cause"]),
    unpricedLegSteps: num(json["unpriced_leg_steps"]),
    coverageFloor: num(json["coverage_floor"]),
    reasons: reasons(json["reasons"]),
    exits,
    steps: Array.isArray(json["steps"]) ? json["steps"].map(step) : null,
  };
}

/** The `list` verb's arguments: the stored attribution of one ledger over a window, every arm's
 *  totals and no rows (the page draws totals and the over-bound list). Exported for its tests. */
export function argvList(dbPath: string, schema: string, from: string | null, to: string | null): string[] {
  const argv = ["-m", "cherrypick.core.attribution", "list", "--db", dbPath, "--schema", schema, "--limit", "0"];
  if (from !== null) argv.push("--start", from);
  if (to !== null) argv.push("--end", to);
  return argv;
}

/** The `read` verb's arguments: one condor, with its steps. Exported for its tests. */
export function argvRead(dbPath: string, schema: string, positionId: string, steps: boolean): string[] {
  const argv = ["-m", "cherrypick.core.attribution", "read", "--db", dbPath, "--schema", schema, "--position-id", positionId];
  if (steps) argv.push("--steps");
  return argv;
}

/** Core's answer for a module it does not read: `{ok: true, read: false, reason}`. */
function notRead(json: Record<string, unknown>): string | null {
  return json["read"] === false ? (str(json["reason"]) ?? "not read for this module") : null;
}

type ArmCaller = (dbPath: string, schema: string, from: string | null, to: string | null) => Promise<Record<string, unknown> | string>;
type TradeCaller = (dbPath: string, schema: string, positionId: string, steps: boolean) => Promise<Record<string, unknown> | string>;

/** The parsed JSON of a refused-or-failed spawn is a string (the error); otherwise `{ok: true, ...}`. */
async function spawnJson(argv: string[]): Promise<Record<string, unknown> | string> {
  const res = await spawnModuleCliAsync(argv, UNAVAILABLE);
  if (!res.ok || res.json === null) return res.error ?? UNAVAILABLE;
  if (res.json["ok"] !== true) {
    const err = res.json["error"];
    return typeof err === "string" ? err : `${UNAVAILABLE} — refused`;
  }
  return res.json;
}

const defaultArm: ArmCaller = (dbPath, schema, from, to) => spawnJson(argvList(dbPath, schema, from, to));
const defaultTrade: TradeCaller = (dbPath, schema, positionId, steps) => spawnJson(argvRead(dbPath, schema, positionId, steps));
let armCaller = defaultArm;
let tradeCaller = defaultTrade;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAttributionCallers(arm?: ArmCaller, trade?: TradeCaller): void {
  armCaller = arm ?? defaultArm;
  tradeCaller = trade ?? defaultTrade;
}

// `list` reads the ledger's closed records and the store (1.5 s for 43,000 condors) and gives every
// arm at once, so one read serves every arm page over a window; the answer moves only when the
// nightly job prices or a condor closes.
const LIST_TTL_MS = 120_000;
const lists = new AsyncMemo<Record<string, unknown>>();

export async function readAttributionArm(
  dbPath: string,
  schema: string,
  arm: string,
  window: { from: string | null; to: string | null },
  now = Date.now(),
): Promise<AttributionArmResult> {
  // A failed spawn throws inside the memo so it is not kept for the TTL; the next request asks again.
  let json: Record<string, unknown>;
  try {
    json = await lists.get(`${dbPath}|${schema}|${window.from ?? ""}|${window.to ?? ""}`, LIST_TTL_MS, now, async () => {
      const res = await armCaller(dbPath, schema, window.from, window.to);
      if (typeof res === "string") throw new Error(res);
      return res;
    });
  } catch (e) {
    return { ok: false, read: false, reason: null, error: e instanceof Error ? e.message : String(e), data: null };
  }
  const reason = notRead(json);
  if (reason !== null) return { ok: true, read: false, reason, error: null, data: null };
  return { ok: true, read: true, reason: null, error: null, data: normalizeArm(json, arm, window) };
}

// A trade is read with its steps (a few hundred rows, ~75 KB) when its card opens. A closed trade
// does not change, so a priced answer is kept (a refusal is asked again: a recording gap may be filled); the count is bounded, oldest out, because each `read` loads
// the whole ledger's rows (1.5 s) and a long session of opened trades must not grow without limit.
const TRADE_KEEP = 40;
const trades = new Map<string, AttributionTradeResult>();
const inflight = new Map<string, Promise<AttributionTradeResult>>();

async function loadTrade(dbPath: string, schema: string, positionId: string): Promise<AttributionTradeResult> {
  const json = await tradeCaller(dbPath, schema, positionId, true);
  if (typeof json === "string") return { ok: false, read: false, attributed: false, reason: null, error: json, trade: null };
  const reason = notRead(json);
  if (reason !== null) return { ok: true, read: false, attributed: false, reason, error: null, trade: null };
  if (json["attributed"] !== true) {
    return { ok: true, read: true, attributed: false, reason: str(json["reason"]) ?? "not attributed", error: null, trade: null };
  }
  return { ok: true, read: true, attributed: true, reason: null, error: null, trade: normalizeTrade(json) };
}

export function readAttributionTrade(dbPath: string, schema: string, positionId: string): Promise<AttributionTradeResult> {
  const key = `${dbPath}|${schema}|${positionId}`;
  const kept = trades.get(key);
  if (kept !== undefined) {
    trades.delete(key);
    trades.set(key, kept); // most recently used last
    return Promise.resolve(kept);
  }
  const running =
    inflight.get(key) ??
    loadTrade(dbPath, schema, positionId).then((result) => {
      inflight.delete(key);
      if (result.attributed) {
        trades.set(key, result);
        if (trades.size > TRADE_KEEP) trades.delete(trades.keys().next().value as string);
      }
      return result;
    });
  inflight.set(key, running);
  return running;
}

/** Drop the memoised readings. Tests only. */
export function resetAttributionCache(): void {
  lists.clear();
  trades.clear();
  inflight.clear();
}
