import type {
  BridgedResult,
  StudiesBoard,
  StudyGrid,
  StudyGridRow,
  StudyGroup,
  StudyJudgedOn,
  StudyResult,
  StudyRival,
  StudyRow,
  StudySuccessor,
  PackageCorrection,
  StudyCorrection,
  StudyTask,
  StudyVerdict,
  StudyVersion,
} from "@console/shared";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";
import { obj as rec } from "../readers/db.js";

/**
 * The Backtest page's studies board (`python -m cherrypick.cli hypotheses-board`; the orchestrator's
 * `hypotheses.board`): each register row with its result files' verdicts
 * and its queue rows. Every rule is the orchestrator's: the group, the summary word, which status
 * wins. This renames the reply, drops a result file's full path for its name, and decides nothing.
 *
 * Memoised 30 s, then served stale while it refreshes (`AsyncMemo`): the board reads every result file,
 * ~10 s. The orchestrator takes a licensed result's figures out while the results gate is closed, so
 * the caller says which way the gate stands and each way keeps its own answer. The caller's word and the
 * orchestrator's can differ for a moment (a features read that failed counts as closed), so with the gate
 * closed only a board the orchestrator itself marked `withheld` is kept or served.
 */

const UNAVAILABLE = "studies board read unavailable — the orchestrator must be installed";
const GATE_UNSETTLED = "studies board not shown: whether licensed results may be shown is being read again";
const GROUPS: readonly StudyGroup[] = ["in_progress", "declared", "finished", "observation"];
const ARGV = ["-m", "cherrypick.cli", "hypotheses-board"];

let caller: () => Promise<SpawnedJson> = () => spawnModuleCliAsync(ARGV, UNAVAILABLE);

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setStudiesCaller(fn?: () => Promise<SpawnedJson>): void {
  caller = fn ?? (() => spawnModuleCliAsync(ARGV, UNAVAILABLE));
}

export const TTL_MS = 30_000;
const memo = new AsyncMemo<SpawnedJson>();

/** Drop the memoised response. Tests only. */
export function resetStudiesCache(): void {
  memo.clear();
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

function toVerdicts(v: unknown): StudyVerdict[] | null {
  if (!Array.isArray(v)) return null;
  const out: StudyVerdict[] = [];
  for (const x of v) {
    const r = rec(x);
    const verdict = s(r["verdict"]);
    if (verdict === null) return null;
    out.push({ arm: s(r["arm"]), verdict });
  }
  return out;
}

function toGridRow(v: unknown): StudyGridRow | null {
  const r = rec(v);
  const arm = s(r["arm"]);
  const setting = n(r["setting"]);
  if (arm === null || setting === null) return null;
  return {
    arm,
    setting,
    label: s(r["label"]) ?? String(setting),
    mean: n(r["mean"]),
    n: n(r["n"]),
    verdict: s(r["verdict"]),
    declared: r["declared"] === true,
  };
}

/** A grid block as the study wrote it; null unless it names a parameter and at least one setting. */
function toGrid(v: unknown): StudyGrid | null {
  const g = rec(v);
  const parameter = s(g["parameter"]);
  const rows = list(g["rows"])
    .map(toGridRow)
    .filter((x): x is StudyGridRow => x !== null);
  if (parameter === null || rows.length === 0) return null;
  const neighbourhood: Record<string, string> = {};
  for (const [arm, word] of Object.entries(rec(g["neighbourhood"]))) {
    if (typeof word === "string") neighbourhood[arm] = word;
  }
  return { parameter, measure: s(g["measure"]) ?? "", declared: s(g["declared"]) ?? "", rows, neighbourhood };
}

/** A result file's replay version against its script's log; null when neither is known. */
function toVersion(v: unknown): StudyVersion | null {
  if (v === null || typeof v !== "object" || Array.isArray(v)) return null;
  const r = rec(v);
  const since: StudyCorrection[] = [];
  for (const c of list(r["since"])) {
    const x = rec(c);
    const on = s(x["on"]);
    const what = s(x["what"]);
    if (on === null || what === null) continue;
    since.push({ on, what, beforeRead: x["before_read"] === true });
  }
  const packageSince: PackageCorrection[] = [];
  for (const c of list(r["package_since"])) {
    const x = rec(c);
    const on = s(x["on"]);
    const what = s(x["what"]);
    const log = s(x["log"]);
    if (on === null || what === null || log === null) continue;
    // `packages/automations/src/cherrypick/automations/corrections.py` -> "automations".
    const parts = log.split("/");
    packageSince.push({ on, what, beforeRead: x["before_read"] === true, package: parts[parts.length - 2] ?? log });
  }
  return {
    version: n(r["version"]),
    current: n(r["current"]),
    commit: s(r["commit"]),
    stale: r["stale"] === true,
    since,
    changedFiles: list(r["changed_files"]).filter((f): f is string => typeof f === "string"),
    packageSince,
    error: s(r["error"]),
  };
}

function toResult(v: unknown): StudyResult | null {
  const r = rec(v);
  const name = s(r["name"]);
  if (name === null) return null;
  const sp = r["span"];
  const span =
    Array.isArray(sp) && sp.length === 2 && typeof sp[0] === "string" && typeof sp[1] === "string"
      ? ([sp[0], sp[1]] as [string, string])
      : null;
  return {
    // An older orchestrator sends no source: every result it sends is the register's.
    source: r["source"] === "queue" ? "queue" : "register",
    name,
    present: r["present"] === true,
    modified: s(r["modified"]),
    window: s(r["window"]),
    span,
    runId: s(r["run_id"]),
    verdicts: toVerdicts(r["verdicts"]),
    summary: s(r["summary"]),
    grid: toGrid(r["grid"]),
    notes: s(r["notes"]),
    version: toVersion(r["version"]),
  };
}

function toTask(v: unknown): StudyTask | null {
  const r = rec(v);
  const id = n(r["id"]);
  const step = s(r["step"]);
  const status = s(r["status"]);
  if (id === null || step === null || status === null) return null;
  return {
    id,
    kind: s(r["kind"]),
    step,
    status,
    createdAt: s(r["created_at"]),
    startedAt: s(r["started_at"]),
    finishedAt: s(r["finished_at"]),
  };
}

function toRival(v: unknown): StudyRival | null {
  const r = rec(v);
  const explanation = s(r["explanation"]);
  const check = s(r["check"]);
  return explanation === null || check === null ? null : { explanation, check };
}

const JUDGED_ON: readonly StudyJudgedOn[] = ["forward", "replay", "replay+forward"];

function toSuccessor(v: unknown): StudySuccessor | null {
  const r = rec(v);
  const by = n(r["by"]);
  const on = s(r["on"]);
  const why = s(r["why"]);
  return by === null || on === null || why === null ? null : { by, on, why };
}

function toRow(v: unknown): StudyRow | null {
  const r = rec(v);
  const id = n(r["id"]);
  const study = s(r["study"]);
  const title = s(r["title"]);
  const status = s(r["status"]);
  const group = s(r["group"]) as StudyGroup | null;
  if (id === null || study === null || title === null || status === null || group === null || !GROUPS.includes(group)) return null;
  const queue = rec(r["queue"]);
  return {
    id,
    study,
    title,
    status,
    legacy: r["legacy"] === true,
    pointer: s(r["pointer"]),
    outcome: s(r["outcome"]),
    provisional: r["provisional"] === true,
    measure: s(r["measure"]),
    expected: s(r["expected"]),
    sample: s(r["sample"]),
    rule: s(r["rule"]),
    mechanism: s(r["mechanism"]),
    rivals: list(r["rivals"])
      .map(toRival)
      .filter((x): x is StudyRival => x !== null),
    scripts: list(r["scripts"]).filter((x): x is string => typeof x === "string"),
    tests: list(r["tests"]).filter((x): x is string => typeof x === "string"),
    group,
    supersededBy: toSuccessor(r["superseded_by"]),
    supersedes: list(r["supersedes"]).filter((x): x is number => typeof x === "number" && Number.isInteger(x)),
    judgedOn: JUDGED_ON.find((j) => j === r["judged_on"]) ?? "replay",
    waitingLine: s(rec(r["waiting_on"])["line"]),
    results: list(r["results"])
      .map(toResult)
      .filter((x): x is StudyResult => x !== null),
    queueActive: queue["active"] === true,
    tasks: list(queue["tasks"])
      .map(toTask)
      .filter((x): x is StudyTask => x !== null),
    lastActivity: s(r["last_activity"]),
  };
}

export function shapeStudies(res: SpawnedJson): BridgedResult<StudiesBoard> {
  if (!res.ok || res.json === null) return { ok: false, data: null, error: res.error ?? UNAVAILABLE };
  if (res.json["ok"] !== true) return { ok: false, data: null, error: String(res.json["error"] ?? UNAVAILABLE) };
  const rows = list(res.json["rows"])
    .map(toRow)
    .filter((x): x is StudyRow => x !== null);
  const unregistered = list(res.json["unregistered"]).filter((x): x is string => typeof x === "string");
  return { ok: true, data: { rows, unregistered }, error: null };
}

/** The closed gate's read. A board with its figures still in is thrown away: a load that rejects is never kept. */
async function withheldOnly(): Promise<SpawnedJson> {
  const res = await caller();
  if (res.json?.["ok"] === true && res.json["withheld"] !== true) throw new Error(GATE_UNSETTLED);
  return res;
}

export async function readStudies(resultsOn: boolean, now = Date.now()): Promise<BridgedResult<StudiesBoard>> {
  if (resultsOn) return shapeStudies(await memo.get("open", TTL_MS, now, caller));
  try {
    return shapeStudies(await memo.get("closed", TTL_MS, now, withheldOnly));
  } catch (err) {
    return { ok: false, data: null, error: err instanceof Error ? err.message : UNAVAILABLE };
  }
}
