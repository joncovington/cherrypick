import { counts, obj } from "../readers/db.js";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync } from "./moduleCli.js";
import {
  PERFORMANCE_MODULE_SCHEMA,
  type PerformanceModuleId,
  type ArmDistributions,
  type ExcursionPosition,
  type ExcursionsDistribution,
  type ExcursionsData,
  type ExcursionsResult,
} from "@console/shared";

/**
 * MAE/MFE per closed position (packages/core/docs/module-map.md), for every module, through one verb:
 * `python -m cherrypick.core.excursions list`. It reads the ledger's closed records over the same
 * window `core.metrics` reads, so each position is a trade the performance reading nets, under the
 * same id and arm. Each position carries the basis its module's marks are in. A position core cannot
 * price (no marks, a structure it does not price, a session before the quote history) is counted
 * under its reason in `notPriced`, never shown as a 0. MEIC's condors are priced from the quote
 * history, minutes for a whole ledger, so core answers MEIC's from the store its nightly
 * `excursions-meic` job writes; a condor closed since that run is counted as not priced yet.
 */

const UNAVAILABLE = "excursions unavailable — core.excursions could not be read";

function distribution(raw: unknown): ExcursionsDistribution {
  const obj = typeof raw === "object" && raw !== null ? (raw as Record<string, unknown>) : {};
  const median = typeof obj["median"] === "number" ? (obj["median"] as number) : null;
  const n = typeof obj["n"] === "number" ? (obj["n"] as number) : 0;
  return { median, n };
}

/** `core.excursions list`'s JSON as the page reads it. Exported for its tests. */
export function normalize(json: Record<string, unknown>): ExcursionsData {
  const rows = Array.isArray(json["positions"]) ? (json["positions"] as Record<string, unknown>[]) : [];
  const positions: ExcursionPosition[] = rows
    .filter((r) => typeof r["mae"] === "number" && typeof r["mfe"] === "number")
    .map((r) => ({
      id: String(r["id"] ?? ""),
      tag: typeof r["tag"] === "string" ? r["tag"] : "",
      symbol: typeof r["symbol"] === "string" ? r["symbol"] : "",
      mae: r["mae"] as number,
      mfe: r["mfe"] as number,
      n: typeof r["n"] === "number" ? r["n"] : 0,
      basis: typeof r["basis"] === "string" ? r["basis"] : "",
    }));
  const notPricedByTag: Record<string, Record<string, number>> = {};
  for (const [tag, raw] of Object.entries(obj(json["not_priced_by_tag"]))) notPricedByTag[tag] = counts(raw);
  const distributionByTag: ArmDistributions = {};
  for (const [tag, raw] of Object.entries(obj(json["distribution_by_tag"]))) {
    if (typeof raw !== "object" || raw === null) continue;
    const both = raw as Record<string, unknown>;
    distributionByTag[tag] = { mae: distribution(both["mae"]), mfe: distribution(both["mfe"]) };
  }
  return {
    positions,
    maeDistribution: distribution(json["mae_distribution"]),
    mfeDistribution: distribution(json["mfe_distribution"]),
    notPriced: counts(json["not_priced"]),
    notPricedByTag,
    distributionByTag,
    armsShareLots: json["arms_share_lots"] === true,
  };
}

/** The verb's arguments for one module's ledger over a window. Exported for its tests. */
export function argvFor(module: PerformanceModuleId, dbPath: string, start: string | null, era: string | null): string[] {
  const argv = ["-m", "cherrypick.core.excursions", "list", "--db", dbPath, "--schema", PERFORMANCE_MODULE_SCHEMA[module]];
  if (start !== null) argv.push("--start", start);
  if (era !== null) argv.push("--era", era);
  return argv;
}

async function spawnCaller(
  module: PerformanceModuleId,
  dbPath: string,
  start: string | null,
  era: string | null,
): Promise<ExcursionsResult> {
  const res = await spawnModuleCliAsync(argvFor(module, dbPath, start, era), UNAVAILABLE);
  if (!res.ok || res.json === null) return { ok: false, data: null, error: res.error };
  if (res.json["ok"] !== true) {
    const err = res.json["error"];
    return { ok: false, data: null, error: typeof err === "string" ? err : `${UNAVAILABLE} — refused` };
  }
  return { ok: true, data: normalize(res.json), error: null };
}

type Caller = (
  module: PerformanceModuleId,
  dbPath: string,
  start: string | null,
  era: string | null,
) => ExcursionsResult | Promise<ExcursionsResult>;
let caller: Caller = spawnCaller;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setExcursionsCaller(fn?: Caller): void {
  caller = fn ?? spawnCaller;
}

// A read prices every closed position's marks (a few seconds for the largest ledger read here); the
// answer only moves when a position closes, so it is kept two minutes.
const TTL_MS = 120_000;
const cache = new AsyncMemo<ExcursionsResult>();

export function readExcursions(
  module: PerformanceModuleId,
  dbPath: string,
  start: string | null = null,
  era: string | null = null,
  now = Date.now(),
): Promise<ExcursionsResult> {
  return cache.get(`${module}|${dbPath}|${start ?? ""}|${era ?? ""}`, TTL_MS, now, () => caller(module, dbPath, start, era));
}

/** Drop the memoised readings. Tests only. */
export function resetExcursionsCache(): void {
  cache.clear();
}
