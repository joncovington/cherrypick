import type {
  CvarTail,
  FirstUnscored,
  MaeNetResult,
  RegimeNet,
  RollingEra,
  SessionRegime,
  GroupMoney,
  PnlTrade,
  SessionDay,
  Underwater,
  ArmMarked,
  ModelledCounts,
} from "@console/shared";
import { spawnModuleCli, spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";
import { AsyncMemo } from "./asyncMemo.js";

/**
 * The shared calibration-reading bundle, read from the module that owns the math.
 *
 * `python -m cherrypick.core.metrics read` runs the exact normalise-then-summarize pipeline
 * `orchestrator.report`/`calibrate` already run over a module's ledger -- `ledgers.READERS` +
 * `profiles.group_by_tag` + `calibration_reading` -- for one schema, grouped by that schema's
 * own profile tag. A TypeScript re-derivation would be a second implementation of `calibration_
 * reading`'s ~20 metrics free to drift from the one `calibrate` actually promotes on, which is the
 * exact mistake `services/report.ts` already made once (its own docstring calls the net rules
 * "copied exactly" and they had already drifted from the orchestrator's). Same bridging pattern
 * and the same reason as `configBridge.ts`/`calendarsBridge.ts`/`screenBridge.ts`.
 *
 * Field names inside `reading` stay snake_case, matching `calibration_reading`'s own JSON verbatim
 * (the `ScreenMetrics`/`funnel` convention `screenBridge.ts` already uses) -- a ~20-key hand
 * mapping to camelCase would be a second place for those names to drift apart.
 */

export interface ModuleMetricsGroup {
  reading: Record<string, unknown>;
  /** [session, net] pairs in session order -- `core.metrics.session_nets_dated`. */
  session_nets: Array<[string, number]>;
  /** The earliest session holding a record with no net, and how many (`core.metrics.first_unscored`);
   *  absent from an older core. */
  first_unscored?: FirstUnscored;
  /** Raw per-trade net P&L, in the same row order the schema's reader returned them. */
  trade_nets: number[];
  /** The group's money laid out to add up (`core.metrics.money`); absent from an older core. */
  money?: GroupMoney;
  /** #996 part 3 (`core.metrics`): the rolling eras, the CVaR's tail, net by the market's trend. */
  rolling?: RollingEra[];
  tail?: CvarTail | null;
  by_regime?: Record<string, RegimeNet>;
  /** The fall from the running high per session (`core.analysis.underwater`). */
  underwater?: Underwater;
  /** Each weekday from the arm's first entry (`core.analysis.session_calendar`). */
  calendar?: SessionDay[];
  /** Whether the module keeps a log of its loop's runs (`core.ledgers.LOOP_TABLES`). */
  loop_log?: boolean;
  /** The arm marked whole (`core.excursions.armmarked`). */
  marked?: ArmMarked;
  /** Closes modelled rather than measured, by kind (`core.analysis.modeled_counts`); absent where none. */
  modeled?: ModelledCounts;
  strip?: "marked" | "by_session";
}

export interface ModuleMetrics {
  schema: string;
  n_records: number;
  groups: Record<string, ModuleMetricsGroup>;
  money: GroupMoney | null;
  /** Each session's market trend (`core.marketregime`); absent from an older core. */
  regime?: SessionRegime;
  /** Arms holding positions that closed nothing in the read, marked at their holdings alone. */
  held?: Record<string, ArmMarked>;
}

export interface ModuleMetricsResult {
  ok: boolean;
  metrics: ModuleMetrics | null;
  error: string | null;
}

const UNAVAILABLE = "calibration metrics unavailable — cherrypick-core must be installed (pip install -e packages/core)";

function argvFor(dbPath: string, schema: string, start: string | null, end: string | null, era: string | null, regime = false): string[] {
  const argv = ["-m", "cherrypick.core.metrics", "read", "--db", dbPath, "--schema", schema];
  if (start !== null) argv.push("--start", start);
  if (end !== null) argv.push("--end", end);
  // The module's own stamped era (`ledgers.ERA_SCHEMAS` only -- the CLI refuses any other schema).
  if (era !== null) argv.push("--era", era);
  // The market's trend per session: a stream-cache read only the performance tab draws.
  if (regime) argv.push("--regime");
  return argv;
}

function spawnCaller(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
): ModuleMetricsResult {
  return shape(spawnModuleCli(argvFor(dbPath, schema, start, end, era), UNAVAILABLE), schema);
}

/** The same read without blocking the event loop (`spawnModuleCliAsync`), shaped by the same code. */
async function spawnCallerAsync(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  regime = false,
): Promise<ModuleMetricsResult> {
  return shape(await spawnModuleCliAsync(argvFor(dbPath, schema, start, end, era, regime), UNAVAILABLE), schema);
}

/** The CLI's answer as the page reads it. Exported for its tests. */
export function shape(res: SpawnedJson, schema: string): ModuleMetricsResult {
  if (!res.ok || res.json === null) return { ok: false, metrics: null, error: res.error };
  // The CLI itself reports {"ok": false, "error": ...} for an unknown schema or an unreadable db
  // (never a traceback across the subprocess boundary) -- surface that the same way a spawn
  // failure is surfaced, so the card head shows one error shape regardless of which layer refused.
  if (res.json["ok"] !== true) {
    const err = res.json["error"];
    return { ok: false, metrics: null, error: typeof err === "string" ? err : `${UNAVAILABLE} — refused` };
  }
  // Every field the CLI reads passes through (`regime` and whatever core adds next), so a new one is
  // never dropped here by omission; only the fields the page leans on get a default.
  const { ok: _ok, error: _error, ...fields } = res.json;
  return {
    ok: true,
    metrics: {
      ...(fields as Partial<ModuleMetrics>),
      schema: typeof fields["schema"] === "string" ? fields["schema"] : schema,
      n_records: typeof fields["n_records"] === "number" ? fields["n_records"] : 0,
      groups: (fields["groups"] ?? {}) as Record<string, ModuleMetricsGroup>,
      money: (fields["money"] ?? null) as GroupMoney | null,
    },
    error: null,
  };
}

let caller = spawnCaller;
let asyncCaller = spawnCallerAsync;

/** Swap the subprocess out in tests (both paths). Pass nothing to restore the real ones. */
export function setMetricsCaller(fn?: typeof spawnCaller): void {
  caller = fn ?? spawnCaller;
  asyncCaller =
    fn === undefined ? spawnCallerAsync : (dbPath, schema, start, end, era) => Promise.resolve(fn(dbPath, schema, start, end, era));
}

// A calibration reading replays a whole ledger through ~20 metric functions, and the answer moves
// only when a new trade closes. Every performance slide polls; this must not turn a poll into a
// subprocess.
const TTL_MS = 120_000;
const cache = new Map<string, { at: number; value: ModuleMetricsResult }>();

export function readModuleMetrics(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  now = Date.now(),
): ModuleMetricsResult {
  const key = `${dbPath}|${schema}|${start ?? ""}|${end ?? ""}|${era ?? ""}`;
  const hit = cache.get(key);
  if (hit !== undefined && now - hit.at < TTL_MS) return hit.value;
  const value = caller(dbPath, schema, start, end, era);
  cache.set(key, { at: now, value });
  return value;
}

// Reads in flight, by the same key: a second request for a ledger being read waits on the first.
const inflight = new Map<string, Promise<ModuleMetricsResult>>();

/** `readModuleMetrics` without blocking the server: the same cache, one subprocess per key at a time
 *  (the P&L calendar reads every module's ledger at once through this). `regime` adds each session's
 *  market trend and net by it, a stream-cache read only the performance tab asks for. */
export function readModuleMetricsAsync(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  now = Date.now(),
  regime = false,
): Promise<ModuleMetricsResult> {
  const key = `${dbPath}|${schema}|${start ?? ""}|${end ?? ""}|${era ?? ""}${regime ? "|regime" : ""}`;
  const hit = cache.get(key);
  if (hit !== undefined && now - hit.at < TTL_MS) return Promise.resolve(hit.value);
  const pending = inflight.get(key);
  if (pending !== undefined) return pending;
  const read = asyncCaller(dbPath, schema, start, end, era, regime).then((value) => {
    cache.set(key, { at: Date.now(), value });
    return value;
  });
  inflight.set(key, read);
  void read.finally(() => inflight.delete(key));
  return read;
}

// ------------------------------------------------------------------ one arm's trades on one session
/**
 * `python -m cherrypick.core.metrics trades`: the records behind one group's `session_nets` entry,
 * read by the same `_records` in core, so the rows always sum to the calendar cell they drill from.
 * Not memoised: it runs on a click, over one session.
 */
export interface ModuleTradesResult {
  ok: boolean;
  trades: PnlTrade[];
  error: string | null;
}

function spawnTrades(dbPath: string, schema: string, session: string, tag: string, era: string | null) {
  const argv = ["-m", "cherrypick.core.metrics", "trades", "--db", dbPath, "--schema", schema];
  argv.push("--start", session, "--end", session, "--tag", tag);
  if (era !== null) argv.push("--era", era);
  return spawnModuleCliAsync(argv, UNAVAILABLE).then((res): ModuleTradesResult => {
    if (!res.ok || res.json === null) return { ok: false, trades: [], error: res.error };
    if (res.json["ok"] !== true) {
      const err = res.json["error"];
      return { ok: false, trades: [], error: typeof err === "string" ? err : `${UNAVAILABLE} — refused` };
    }
    return { ok: true, trades: (res.json["trades"] ?? []) as PnlTrade[], error: null };
  });
}

let tradesCaller = spawnTrades;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setTradesCaller(fn?: typeof spawnTrades): void {
  tradesCaller = fn ?? spawnTrades;
}

export function readModuleTradesAsync(
  dbPath: string,
  schema: string,
  session: string,
  tag: string,
  era: string | null = null,
): Promise<ModuleTradesResult> {
  return tradesCaller(dbPath, schema, session, tag, era);
}

// ------------------------------------------------------------------ each excursion's net
/**
 * `python -m cherrypick.core.metrics mae-net`: a module's excursions (MAE per position, on stdin) beside
 * each position's net from the same ledger, joined in core on the position id, with core's MAE
 * quartiles (#996 part 3). Memoised on the ledger alone, like the excursions it is handed (which
 * move on the same TTL); a failure is not remembered, so the next poll retries.
 */
const maeMemo = new AsyncMemo<MaeNetResult>();
const MAE_FAILED: Omit<MaeNetResult, "error"> = { ok: false, pairs: [], unmatched: 0, quartiles: null, byTag: {} };

/** A failed read, thrown inside the memo so it is never memoised, and handed back as the result. */
class MaeNetFailed extends Error {
  constructor(readonly result: MaeNetResult) {
    super(result.error ?? "mae-net failed");
  }
}

export function readMaeNetAsync(
  dbPath: string,
  schema: string,
  start: string | null,
  era: string | null,
  positions: ReadonlyArray<{ id: string; tag: string; mae: number }>,
  now = Date.now(),
): Promise<MaeNetResult> {
  const key = `${dbPath}|${schema}|${start ?? ""}|${era ?? ""}`;
  return maeMemo
    .get(key, TTL_MS, now, async () => {
      const value = await spawnMaeNet(dbPath, schema, start, era, JSON.stringify({ positions }));
      if (!value.ok) throw new MaeNetFailed(value);
      return value;
    })
    .catch((err: unknown) => (err instanceof MaeNetFailed ? err.result : { ...MAE_FAILED, error: String(err) }));
}

async function spawnMaeNet(dbPath: string, schema: string, start: string | null, era: string | null, input: string): Promise<MaeNetResult> {
  const argv = ["-m", "cherrypick.core.metrics", "mae-net", "--db", dbPath, "--schema", schema];
  if (start !== null) argv.push("--start", start);
  if (era !== null) argv.push("--era", era);
  const res = await spawnModuleCliAsync(argv, UNAVAILABLE, [0], 30_000, input);
  const j = (res.json ?? {}) as Record<string, unknown>;
  if (!res.ok || j["ok"] !== true) return { ...MAE_FAILED, error: res.error ?? String(j["error"] ?? "mae-net failed") };
  return normalizeMaeNet(j);
}

/** `core.metrics mae-net`'s answer as the page reads it, `arms_share_lots` included. Exported for its tests. */
export function normalizeMaeNet(j: Record<string, unknown>): MaeNetResult {
  return {
    ok: true,
    pairs: (j["pairs"] as MaeNetResult["pairs"] | undefined) ?? [],
    unmatched: typeof j["unmatched"] === "number" ? j["unmatched"] : 0,
    quartiles: (j["quartiles"] as MaeNetResult["quartiles"] | undefined) ?? null,
    byTag: (j["by_tag"] as MaeNetResult["byTag"] | undefined) ?? {},
    armsShareLots: j["arms_share_lots"] === true,
    error: null,
  };
}

/** Drop the memoised readings. Tests only. */
export function resetMetricsCache(): void {
  cache.clear();
  maeMemo.clear();
  inflight.clear();
}
