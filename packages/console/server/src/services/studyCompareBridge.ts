import type {
  BridgedResult,
  StudyCompare,
  StudyCompareArm,
  StudyCompareBar,
  StudyCompareCell,
  StudyCompareColumn,
  StudyCompareDefinition,
  StudyCompareFill,
  StudyCompareStudy,
  StudyCompareWindow,
} from "@console/shared";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";
import { obj as rec } from "../readers/db.js";

/**
 * Compare › studies (`python -m cherrypick.cli study-compare [--studies a,b] [--fill model|mid]`; the
 * orchestrator's `studycompare` over the backtest's `read study-compare`). Every figure, bar and word
 * is theirs: this renames the reply and decides nothing.
 *
 * Memoised ~30 s per argument, as the Report tab is. The caller is NOT the gate: the route refuses
 * before reaching here unless the suite says `backtest_results: true`, and it checks each slug and the
 * fill so nothing else is ever spawned. A three-study reading runs the tail bootstrap per column, in
 * parallel: allow two minutes.
 */

const UNAVAILABLE = "study comparison unavailable — the orchestrator must be installed";
export const TIMEOUT_MS = 120_000;

export interface StudyCompareRequest {
  studies: string[];
  fill: StudyCompareFill;
}

function argv(req: StudyCompareRequest): string[] {
  const picks = req.studies.length > 0 ? ["--studies", req.studies.join(",")] : [];
  return ["-m", "cherrypick.cli", "study-compare", ...picks, "--fill", req.fill];
}

let caller: (req: StudyCompareRequest) => Promise<SpawnedJson> = (req) => spawnModuleCliAsync(argv(req), UNAVAILABLE, [0, 1], TIMEOUT_MS);

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setStudyCompareCaller(fn?: (req: StudyCompareRequest) => Promise<SpawnedJson>): void {
  caller = fn ?? ((req) => spawnModuleCliAsync(argv(req), UNAVAILABLE, [0, 1], TIMEOUT_MS));
}

export const TTL_MS = 30_000;
const cache = new Map<string, { at: number; value: Promise<SpawnedJson> }>();

/** Drop the memoised responses. Tests only. */
export function resetStudyCompareCache(): void {
  cache.clear();
}

function memo(req: StudyCompareRequest, now: number): Promise<SpawnedJson> {
  const key = JSON.stringify(req);
  const hit = cache.get(key);
  if (hit && now - hit.at < TTL_MS) return hit.value;
  const value = caller(req);
  cache.set(key, { at: now, value });
  return value;
}

function s(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function n(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function list(v: unknown): unknown[] {
  return Array.isArray(v) ? v : [];
}

function strings(v: unknown): string[] {
  return list(v).filter((x): x is string => typeof x === "string");
}

function nonNull<T>(x: T | null): x is T {
  return x !== null;
}

function toColumn(v: unknown): StudyCompareColumn | null {
  const r = rec(v);
  const key = s(r["key"]);
  const from = s(r["from"]);
  const through = s(r["through"]);
  if (key === null || from === null || through === null) return null;
  return { key, from, through, judged: strings(r["judged"]), reported: strings(r["reported"]), whole: r["whole"] === true };
}

function toBars(v: unknown): Record<string, StudyCompareBar> {
  const out: Record<string, StudyCompareBar> = {};
  for (const [k, b] of Object.entries(rec(v))) {
    const r = rec(b);
    out[k] = { verdict: s(r["verdict"]), why: s(r["why"]) };
  }
  return out;
}

const KINDS = ["verdict", "reading", "empty"] as const;

function toCell(v: unknown): StudyCompareCell | null {
  const r = rec(v);
  const column = s(r["column"]);
  const kind = KINDS.find((k) => k === r["kind"]);
  if (column === null || kind === undefined) return null;
  return {
    column,
    kind,
    words: s(r["words"]),
    // Only a verdict cell carries a word: a reading is never a verdict, whatever the reply says.
    verdict: kind === "verdict" ? s(r["verdict"]) : null,
    n: n(r["n"]),
    capitalT: n(r["capital_t"]),
    deltaT: n(r["delta_t"]),
    bars: kind === "empty" ? {} : toBars(r["bars"]),
    meanNet: n(r["mean_net"]),
    rows: n(r["rows"]),
    first: s(r["first"]),
    last: s(r["last"]),
  };
}

function toArm(v: unknown): StudyCompareArm | null {
  const r = rec(v);
  const arm = s(r["arm"]);
  if (arm === null) return null;
  return { arm, verdict: s(r["verdict"]), why: s(r["why"]), cells: list(r["cells"]).map(toCell).filter(nonNull) };
}

function toWindow(v: unknown): StudyCompareWindow | null {
  const r = rec(v);
  const key = s(r["key"]);
  const from = s(r["from"]);
  const through = s(r["through"]);
  return key === null || from === null || through === null ? null : { key, from, through, judged: r["judged"] === true };
}

function toStudy(v: unknown): StudyCompareStudy | null {
  const r = rec(v);
  const study = s(r["study"]);
  if (study === null) return null;
  return {
    study,
    id: n(r["id"]),
    title: s(r["title"]),
    hypothesis: s(r["hypothesis"]),
    status: s(r["status"]),
    outcome: s(r["outcome"]),
    provisional: r["provisional"] === true,
    holdoutSeen: r["holdout_seen"] === true,
    stale: r["stale"] === true,
    comparable: r["comparable"] === true,
    why: s(r["why"]),
    verdictFill: s(r["verdict_fill"]),
    fills: strings(r["fills"]),
    windows: list(r["windows"]).map(toWindow).filter(nonNull),
    arms: list(r["arms"]).map(toArm).filter(nonNull),
  };
}

function toDefinition(v: unknown): StudyCompareDefinition | null {
  const r = rec(v);
  const term = s(r["term"]);
  const text = s(r["text"]);
  return term === null || text === null ? null : { term, text };
}

export function shapeCompare(res: SpawnedJson, fill: StudyCompareFill): BridgedResult<StudyCompare> {
  if (!res.ok || res.json === null) return { ok: false, data: null, error: res.error ?? UNAVAILABLE };
  const j = res.json;
  if (j["ok"] !== true) return { ok: false, data: null, error: String(j["error"] ?? UNAVAILABLE) };
  return {
    ok: true,
    data: {
      fill: j["fill"] === "mid" ? "mid" : fill,
      columns: list(j["columns"]).map(toColumn).filter(nonNull),
      studies: list(j["studies"]).map(toStudy).filter(nonNull),
      definitions: list(j["definitions"]).map(toDefinition).filter(nonNull),
      withheld: j["withheld"] === true,
    },
    error: null,
  };
}

/** The caller has checked every slug and the fill. No studies is the list form. */
export async function readStudyCompare(req: StudyCompareRequest, now = Date.now()): Promise<BridgedResult<StudyCompare>> {
  return shapeCompare(await memo(req, now), req.fill);
}
