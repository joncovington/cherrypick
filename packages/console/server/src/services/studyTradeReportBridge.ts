import type { BridgedResult, StudyTradeReportPayload, StudyTradeReportScope, TradeReport } from "@console/shared";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";
import { obj as rec } from "../readers/db.js";

/**
 * A backtest study's trade-analysis report (`python -m cherrypick.cli study-trade-report --study <slug>
 * [--arm A] [--window K]`; the orchestrator's `studytradereport` over the backtest's `read
 * study-trade-report`). Every figure and word is theirs: this renames the reply and decides nothing,
 * except that a report whose scope is not a backtest's is refused, so a module's paper or live report
 * never shows here.
 *
 * Memoised ~30 s per argument. The caller is NOT the gate: the route refuses before reaching here unless
 * the suite says `backtest_results: true`, and checks the slug, arm and window so nothing else spawns.
 */

const UNAVAILABLE = "study trade report unavailable — the orchestrator must be installed";
export const NOT_BACKTEST = "not a backtest report";

export interface StudyTradeReportRequest {
  study: string;
  arm: string | null;
  window: string | null;
}

function argv(req: StudyTradeReportRequest): string[] {
  return [
    "-m",
    "cherrypick.cli",
    "study-trade-report",
    "--study",
    req.study,
    ...(req.arm ? ["--arm", req.arm] : []),
    ...(req.window ? ["--window", req.window] : []),
  ];
}

const spawn = (req: StudyTradeReportRequest) => spawnModuleCliAsync(argv(req), UNAVAILABLE, [0, 1], 60_000);
let caller: (req: StudyTradeReportRequest) => Promise<SpawnedJson> = spawn;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setStudyTradeReportCaller(fn?: (req: StudyTradeReportRequest) => Promise<SpawnedJson>): void {
  caller = fn ?? spawn;
}

const TTL_MS = 30_000;
const cache = new Map<string, { at: number; value: Promise<SpawnedJson> }>();

/** Drop the memoised responses. Tests only. */
export function resetStudyTradeReportCache(): void {
  cache.clear();
}

function memo(req: StudyTradeReportRequest, now: number): Promise<SpawnedJson> {
  const key = JSON.stringify(req);
  const hit = cache.get(key);
  if (hit && now - hit.at < TTL_MS) return hit.value;
  const value = caller(req);
  cache.set(key, { at: now, value });
  return value;
}

function toScope(v: unknown): StudyTradeReportScope | null {
  const r = rec(v);
  const { name, arm, window, part, trades } = r;
  if (typeof name !== "string" || typeof arm !== "string" || typeof window !== "string") return null;
  if (typeof part !== "number" || typeof trades !== "number") return null;
  return { name, arm, window, part, trades };
}

export function shapeStudyTradeReport(res: SpawnedJson, study: string): BridgedResult<StudyTradeReportPayload> {
  if (!res.ok || res.json === null) return { ok: false, data: null, error: res.error ?? UNAVAILABLE };
  const j = res.json;
  if (j["ok"] !== true) return { ok: false, data: null, error: String(j["error"] ?? UNAVAILABLE) };
  const report = j["report"] === null || j["report"] === undefined ? null : (j["report"] as TradeReport);
  if (report !== null && rec(rec(report)["scope"])["mode"] !== "backtest") return { ok: false, data: null, error: NOT_BACKTEST };
  const scopes = (Array.isArray(j["scopes"]) ? j["scopes"] : []).map(toScope).filter((x): x is StudyTradeReportScope => x !== null);
  const cut = j["cut_before"];
  return {
    ok: true,
    data: { study: typeof j["study"] === "string" ? j["study"] : study, scopes, report, cutBefore: typeof cut === "string" ? cut : null },
    error: null,
  };
}

/** The caller has checked the slug, arm and window. */
export async function readStudyTradeReport(
  req: StudyTradeReportRequest,
  now = Date.now(),
): Promise<BridgedResult<StudyTradeReportPayload>> {
  return shapeStudyTradeReport(await memo(req, now), req.study);
}
