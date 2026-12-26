import type {
  BridgedResult,
  StudyCompare,
  StudyCompareArm,
  StudyCompareBar,
  StudyCompareCell,
  StudyCompareColumn,
  StudyCompareArmRef,
  StudyCompareBandArm,
  StudyCompareBands,
  StudyCompareCurve,
  StudyCompareDefinition,
  StudyCompareDetail,
  StudyCompareFact,
  StudyCompareFill,
  StudyCompareFilter,
  StudyCompareFilterArm,
  StudyCompareGroup,
  StudyCompareObservation,
  StudyComparePair,
  StudyComparePairCell,
  StudyCompareStudy,
  StudyCompareWhole,
  StudyCompareWindow,
  StudyCompareYearCell,
  StudyCompareYears,
} from "@console/shared";
import { AsyncMemo, STALE_MS, keepGood } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";
import { obj as rec } from "../readers/db.js";

/**
 * Compare › studies (`python -m cherrypick.cli study-compare [--studies a,b] [--fill model|mid]`; the
 * orchestrator's `studycompare` over the backtest's `read study-compare`). Every figure, bar and word
 * is theirs: this renames the reply and decides nothing. The `detail` block under the table is readings
 * only: each entry is rebuilt field by field, so no verdict word the reply might carry reaches the page.
 *
 * Memoised ~30 s per argument, a failed read never kept; the list of every study (no picks) is then served
 * stale for up to an hour while it refreshes. The caller is NOT the gate: the route refuses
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
const cache = new AsyncMemo<SpawnedJson>();

/** Drop the memoised responses. Tests only. */
export function resetStudyCompareCache(): void {
  cache.clear();
}

function memo(req: StudyCompareRequest, now: number): Promise<SpawnedJson> {
  // Only the list is served past the TTL: a comparison's figures are always read again.
  return keepGood(cache, JSON.stringify(req), TTL_MS, now, () => caller(req), req.studies.length === 0 ? STALE_MS : 0);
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
  return {
    key,
    from,
    through,
    judged: strings(r["judged"]),
    reported: strings(r["reported"]),
    observed: strings(r["observed"]),
    whole: r["whole"] === true,
  };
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

/** One cell. An observation's cell is never a verdict, whatever the reply says: one marked so is
 *  shaped as a reading. A `via` rides on a reading only. */
function toCell(v: unknown, observation: boolean): StudyCompareCell | null {
  const r = rec(v);
  const column = s(r["column"]);
  const said = KINDS.find((k) => k === r["kind"]);
  if (column === null || said === undefined) return null;
  const kind = observation && said === "verdict" ? "reading" : said;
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
    via: kind === "reading" ? s(r["via"]) : null,
  };
}

function toArm(v: unknown, observation: boolean): StudyCompareArm | null {
  const r = rec(v);
  const arm = s(r["arm"]);
  if (arm === null) return null;
  return {
    arm,
    verdict: observation ? null : s(r["verdict"]),
    why: observation ? null : s(r["why"]),
    baseline: r["baseline"] === true,
    failed: observation ? [] : strings(r["failed"]),
    cells: list(r["cells"])
      .map((c) => toCell(c, observation))
      .filter(nonNull),
  };
}

function toObservation(v: unknown): StudyCompareObservation | null {
  if (v === null || typeof v !== "object" || Array.isArray(v)) return null;
  const r = rec(v);
  const replays: Record<string, StudyCompareArmRef> = {};
  for (const [arm, x] of Object.entries(rec(r["replays"]))) {
    const ref = toRef(rec(x));
    if (ref !== null) replays[arm] = ref;
  }
  return { replays, alreadyRead: s(r["already_read"]) };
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
  const observation = toObservation(r["observation"]);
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
    arms: list(r["arms"])
      .map((a) => toArm(a, observation !== null))
      .filter(nonNull),
    cutBefore: s(r["cut_before"]),
    observation,
  };
}

function toFact(v: unknown): StudyCompareFact | null {
  const r = rec(v);
  const key = s(r["key"]);
  const count = n(r["count"]);
  const of = n(r["of"]);
  const words = s(r["words"]);
  const rule = s(r["rule"]);
  if (key === null || words === null || rule === null) return null;
  // Both counted or neither: a count with nothing it is out of is no fact.
  if ((count === null) !== (of === null)) return null;
  return { key, count, of, words, rule };
}

function toRef(r: Record<string, unknown>): StudyCompareArmRef | null {
  const study = s(r["study"]);
  const arm = s(r["arm"]);
  return study === null || arm === null ? null : { study, arm };
}

function toCurve(v: unknown): StudyCompareCurve | null {
  const r = rec(v);
  const ref = toRef(r);
  if (ref === null) return null;
  const points = list(r["points"]).flatMap((p): [string, number][] => {
    const d = Array.isArray(p) ? s(p[0]) : null;
    const c = Array.isArray(p) ? n(p[1]) : null;
    return d === null || c === null ? [] : [[d, c]];
  });
  const judged = list(r["judged"]).flatMap((w) => {
    const from = s(rec(w)["from"]);
    const through = s(rec(w)["through"]);
    return from === null || through === null ? [] : [{ from, through }];
  });
  return { ...ref, points, judged, words: s(r["words"]) };
}

function toPairCell(v: unknown): StudyComparePairCell | null {
  const r = rec(v);
  const column = s(r["column"]);
  if (column === null) return null;
  return { column, sessions: n(r["sessions"]), meanDiff: n(r["mean_diff"]), t: n(r["t"]), words: s(r["words"]) };
}

function toPair(v: unknown): StudyComparePair | null {
  const r = rec(v);
  const a = toRef(rec(r["a"]));
  const b = toRef(rec(r["b"]));
  const kind = r["kind"] === "within" || r["kind"] === "across" ? r["kind"] : null;
  if (a === null || b === null || kind === null) return null;
  return { kind, a, b, cells: list(r["cells"]).map(toPairCell).filter(nonNull) };
}

function toGroup(v: unknown): StudyCompareGroup | null {
  const r = rec(v);
  const band = s(r["band"]);
  return band === null ? null : { band, n: n(r["n"]) ?? 0, meanNet: n(r["mean_net"]), words: s(r["words"]) };
}

function toBandArm(v: unknown): StudyCompareBandArm | null {
  const r = rec(v);
  const ref = toRef(r);
  return ref === null ? null : { ...ref, groups: list(r["groups"]).map(toGroup).filter(nonNull), words: s(r["words"]) };
}

function toBands(v: unknown): StudyCompareBands {
  const r = rec(v);
  const bands = list(r["bands"]).flatMap((b) => {
    const name = s(rec(b)["name"]);
    return name === null ? [] : [{ name, top: n(rec(b)["top"]) }];
  });
  return { bands, words: s(r["words"]), arms: list(r["arms"]).map(toBandArm).filter(nonNull) };
}

function toFilterArm(v: unknown): StudyCompareFilterArm | null {
  const r = rec(v);
  const arm = s(r["arm"]);
  if (arm === null) return null;
  const side = (x: unknown) => ({ n: n(rec(x)["n"]) ?? 0, meanNet: n(rec(x)["mean_net"]) });
  return {
    arm,
    kept: side(r["kept"]),
    setAside: side(r["set_aside"]),
    noPrior: n(rec(r["no_prior"])["n"]) ?? 0,
    diff: n(r["diff"]),
    t: n(r["t"]),
  };
}

function toFilter(v: unknown): StudyCompareFilter | null {
  const r = rec(v);
  const child = s(r["child"]);
  const parent = s(r["parent"]);
  if (child === null || parent === null) return null;
  return { child, parent, words: s(r["words"]) ?? "", note: s(r["note"]), arms: list(r["arms"]).map(toFilterArm).filter(nonNull) };
}

function toYearCell(v: unknown): StudyCompareYearCell | null {
  const r = rec(v);
  const year = n(r["year"]);
  return year === null ? null : { year, n: n(r["n"]), meanNet: n(r["mean_net"]), words: s(r["words"]) };
}

function toYears(v: unknown): StudyCompareYears {
  const r = rec(v);
  const arms = list(r["arms"]).flatMap((x) => {
    const a = rec(x);
    const ref = toRef(a);
    return ref === null ? [] : [{ ...ref, cells: list(a["cells"]).map(toYearCell).filter(nonNull), words: s(a["words"]) }];
  });
  return { years: list(r["years"]).map(n).filter(nonNull), arms };
}

function toWhole(v: unknown): StudyCompareWhole | null {
  const r = rec(v);
  const ref = toRef(r);
  if (ref === null) return null;
  const source = r["source"] === "record" || r["source"] === "reading" ? r["source"] : null;
  return {
    ...ref,
    trades: n(r["trades"]),
    from: s(r["from"]),
    through: s(r["through"]),
    perYear: n(r["per_year"]),
    yearNet: n(r["year_net"]),
    drawdownP99Year: n(r["drawdown_p99_year"]),
    worst: n(r["worst"]),
    source,
    words: s(r["words"]),
  };
}

function toDetail(v: unknown): StudyCompareDetail | null {
  if (v === null || typeof v !== "object") return null;
  const r = rec(v);
  return {
    cumulative: list(r["cumulative"]).map(toCurve).filter(nonNull),
    pairs: list(r["pairs"]).map(toPair).filter(nonNull),
    bands: toBands(r["bands"]),
    filters: list(r["filters"]).map(toFilter).filter(nonNull),
    years: toYears(r["years"]),
    whole: list(r["whole"]).map(toWhole).filter(nonNull),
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
      facts: list(j["facts"]).map(toFact).filter(nonNull),
      detail: toDetail(j["detail"]),
      withheld: j["withheld"] === true,
    },
    error: null,
  };
}

/** The caller has checked every slug and the fill. No studies is the list form. */
export async function readStudyCompare(req: StudyCompareRequest, now = Date.now()): Promise<BridgedResult<StudyCompare>> {
  return shapeCompare(await memo(req, now), req.fill);
}
