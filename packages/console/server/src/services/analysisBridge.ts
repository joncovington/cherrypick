import { ANALYSIS_VERSION, type ArmAnalysis } from "@console/shared";
import { spawnModuleCli, spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";

/**
 * The per-arm strategy analysis, read from the module that owns the math.
 *
 * `python -m cherrypick.core.analysis read` runs `core.ledgers`' reader for one schema and
 * `core.analysis.arm_reading` per arm: streaks, drawdown episodes, profit durability and the
 * reshuffle stress test (packages/core/docs/module-map.md). A derivation, so it is bridged, never
 * mirrored -- the same rule and pattern as `metricsBridge.ts`, whose grouping it shares, so the
 * performance and analysis slides always describe the same arms.
 *
 * A reply whose `version` is not `ANALYSIS_VERSION` is refused: a field that changed meaning would
 * otherwise render under the old label.
 */

export interface ModuleAnalysis {
  schema: string;
  n_records: number;
  /** The declared-allocation file read for `--module`, and the reason it applied nothing, if so. */
  allocations: { path: string | null; error: string | null };
  /** Whether the schema holds a fund's shares rather than an option structure (`core.ledgers.holds_shares`). */
  holds_shares?: boolean;
  /** The sessions the stress test, the per-session Sharpe and the rolling window wait for
   *  (`core.analysis`'s `STRESS_MIN_SESSIONS`, `core.metrics.MIN_EFFECTIVE_N` and `ROLLING_WINDOW`).
   *  Absent from an older core. */
  thresholds?: { stress_sessions: number; sharpe_sessions: number; rolling_sessions: number };
  groups: Record<string, ArmAnalysis>;
}

export interface ModuleAnalysisBridgeResult {
  ok: boolean;
  analysis: ModuleAnalysis | null;
  error: string | null;
}

function thresholdsOf(raw: unknown): ModuleAnalysis["thresholds"] {
  if (typeof raw !== "object" || raw === null) return undefined;
  const t = raw as Record<string, unknown>;
  return typeof t["stress_sessions"] === "number" && typeof t["sharpe_sessions"] === "number" && typeof t["rolling_sessions"] === "number"
    ? { stress_sessions: t["stress_sessions"], sharpe_sessions: t["sharpe_sessions"], rolling_sessions: t["rolling_sessions"] }
    : undefined;
}

function allocationsOf(raw: unknown): ModuleAnalysis["allocations"] {
  if (typeof raw !== "object" || raw === null) return { path: null, error: null };
  const o = raw as Record<string, unknown>;
  return {
    path: typeof o["path"] === "string" ? o["path"] : null,
    error: typeof o["error"] === "string" ? o["error"] : null,
  };
}

const UNAVAILABLE = "strategy analysis unavailable — cherrypick-core must be installed (pip install -e packages/core)";

function argvFor(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null,
  module: string | null,
): string[] {
  const argv = ["-m", "cherrypick.core.analysis", "read", "--db", dbPath, "--schema", schema];
  if (start !== null) argv.push("--start", start);
  if (end !== null) argv.push("--end", end);
  if (era !== null) argv.push("--era", era);
  // Whose declared allocations apply (`<home>/config/arm_capital.json`); core reads the file.
  if (module !== null) argv.push("--module", module);
  return argv;
}

function spawnCaller(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  module: string | null = null,
): ModuleAnalysisBridgeResult {
  return shape(spawnModuleCli(argvFor(dbPath, schema, start, end, era, module), UNAVAILABLE), schema);
}

/** The same read without blocking the event loop (`spawnModuleCliAsync`), shaped by the same code. */
async function spawnCallerAsync(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  module: string | null = null,
): Promise<ModuleAnalysisBridgeResult> {
  return shape(await spawnModuleCliAsync(argvFor(dbPath, schema, start, end, era, module), UNAVAILABLE), schema);
}

/** The CLI's reply as a typed result: a refusal named, a version this console does not read refused. */
function shape(res: SpawnedJson, schema: string): ModuleAnalysisBridgeResult {
  if (!res.ok || res.json === null) return { ok: false, analysis: null, error: res.error };
  if (res.json["ok"] !== true) {
    const err = res.json["error"];
    return { ok: false, analysis: null, error: typeof err === "string" ? err : `${UNAVAILABLE} — refused` };
  }
  const version = res.json["version"];
  if (version !== ANALYSIS_VERSION) {
    return {
      ok: false,
      analysis: null,
      error: `strategy analysis version ${String(version)} — this console reads version ${ANALYSIS_VERSION}`,
    };
  }
  return {
    ok: true,
    analysis: {
      schema: typeof res.json["schema"] === "string" ? (res.json["schema"] as string) : schema,
      n_records: typeof res.json["n_records"] === "number" ? (res.json["n_records"] as number) : 0,
      allocations: allocationsOf(res.json["allocations"]),
      holds_shares: res.json["holds_shares"] === true,
      thresholds: thresholdsOf(res.json["thresholds"]),
      groups: (res.json["groups"] ?? {}) as Record<string, ArmAnalysis>,
    },
    error: null,
  };
}

let caller = spawnCaller;
let asyncCaller = spawnCallerAsync;

/** Swap the subprocess out in tests (both paths). Pass nothing to restore the real ones. */
export function setAnalysisCaller(fn?: typeof spawnCaller): void {
  caller = fn ?? spawnCaller;
  asyncCaller = fn === undefined ? spawnCallerAsync : (...args) => Promise.resolve(fn(...args));
}

// The stress test reshuffles every arm's sessions 2,000 times; the answer moves only when a trade
// closes. Memoised like the metrics reading, so a poll is never a subprocess.
const TTL_MS = 120_000;
const cache = new Map<string, { at: number; value: ModuleAnalysisBridgeResult }>();

export function readAnalysis(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  module: string | null = null,
  now = Date.now(),
): ModuleAnalysisBridgeResult {
  const key = `${dbPath}|${schema}|${start ?? ""}|${end ?? ""}|${era ?? ""}|${module ?? ""}`;
  const hit = cache.get(key);
  if (hit !== undefined && now - hit.at < TTL_MS) return hit.value;
  const value = caller(dbPath, schema, start, end, era, module);
  cache.set(key, { at: now, value });
  return value;
}

// Reads in flight, by the same key: a second request for a ledger being read waits on the first
// subprocess rather than starting its own (two tabs opened together, or Compare's risk tab racing a
// module's analysis tab).
const inflight = new Map<string, Promise<ModuleAnalysisBridgeResult>>();

/** `readAnalysis` without blocking the server: the same cache, one subprocess per key at a time. */
export function readAnalysisAsync(
  dbPath: string,
  schema: string,
  start: string | null,
  end: string | null,
  era: string | null = null,
  module: string | null = null,
  now = Date.now(),
): Promise<ModuleAnalysisBridgeResult> {
  const key = `${dbPath}|${schema}|${start ?? ""}|${end ?? ""}|${era ?? ""}|${module ?? ""}`;
  const hit = cache.get(key);
  if (hit !== undefined && now - hit.at < TTL_MS) return Promise.resolve(hit.value);
  const pending = inflight.get(key);
  if (pending !== undefined) return pending;
  const read = asyncCaller(dbPath, schema, start, end, era, module).then((value) => {
    cache.set(key, { at: Date.now(), value });
    return value;
  });
  inflight.set(key, read);
  void read.finally(() => inflight.delete(key));
  return read;
}

/** Drop the memoised analyses. Tests only. */
export function resetAnalysisCache(): void {
  cache.clear();
  inflight.clear();
}
