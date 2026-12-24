import type {
  AutomationReadiness,
  AutomationsReadiness,
  ReadinessEvents,
  ReadinessLabel,
  ReadinessReference,
  ReadinessRun,
} from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { backtestResultsOn, getFeatures } from "../services/featuresBridge.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * Each automation's readiness, for the chips on its page and at switch-on: a finished explore run of
 * it as saved, a pinned reference, and the calendar speaking today for the labels its skips read.
 *
 * Two reads, joined by the module and not here: the backtest package lists each finished Builder
 * result's stored automation (`python -m cherrypick.backtest read automation-specs`), and the
 * automations package takes those on stdin and answers the three items
 * (`python -m cherrypick.automations.cli readiness`). Nothing is judged here. The console adds only
 * what it alone knows: a licensed run is dropped before the module is asked while licensed results
 * are not shown (the run item then reads `withheld`), and a run item whose backtest read failed or
 * whose result file did not parse reads `unknown`, never ready and never missing.
 *
 * A warning only: no route reads this to refuse a switch.
 */

const NO_BACKTEST = "the finished runs are unavailable — cherrypick-backtest must be installed";
const NO_MODULE = "the readiness read is unavailable — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 60_000;
/** The backtest read parses every Builder result whole. */
const SPECS_TIMEOUT_MS = 90_000;
const RESULT_FILE = /^builder-([a-z0-9][a-z0-9-]{1,47})-\d{10}\.json$/;

type SpecsCaller = () => SpawnedJson | Promise<SpawnedJson>;
type ModuleCaller = (stdin: string) => SpawnedJson | Promise<SpawnedJson>;
const spawnSpecs: SpecsCaller = () =>
  spawnModuleCliAsync(["-m", "cherrypick.backtest", "read", "automation-specs"], NO_BACKTEST, [0], SPECS_TIMEOUT_MS);
const spawnModule: ModuleCaller = (stdin) =>
  spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "readiness"], NO_MODULE, [0], 30_000, stdin);
let specsCaller: SpecsCaller = spawnSpecs;
let moduleCaller: ModuleCaller = spawnModule;
const memo = new AsyncMemo<AutomationsReadiness>();

/** Swap the two subprocesses out in tests. Pass nothing to restore the real ones. */
export function setAutomationReadinessCallers(specs?: SpecsCaller, module?: ModuleCaller): void {
  specsCaller = specs ?? spawnSpecs;
  moduleCaller = module ?? spawnModule;
  memo.clear();
}

/** A save, a pin or a retire changes the answer: the next read asks again. */
export function invalidateAutomationReadiness(): void {
  memo.clear();
}

function obj(v: unknown): Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}

function str(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

const RUN_STATES = new Set<ReadinessRun["state"]>(["ready", "earlier_edit", "none", "study", "unknown"]);
const REF_STATES = new Set<ReadinessReference["state"]>(["pinned", "none", "unknown"]);
const EVENT_STATES = new Set<ReadinessEvents["state"]>(["covered", "uncovered", "none_read", "unknown"]);

/** One automation's items as the module gave them; a state this build does not know reads `unknown`. */
function shape(raw: unknown): AutomationReadiness {
  const row = obj(raw);
  const [run, reference, events] = [obj(row["run"]), obj(row["reference"]), obj(row["events"])];
  const labels = Array.isArray(events["labels"]) ? (events["labels"] as unknown[]) : [];
  return {
    run: {
      state: RUN_STATES.has(run["state"] as ReadinessRun["state"]) ? (run["state"] as ReadinessRun["state"]) : "unknown",
      run: str(run["run"]),
      generated_at: str(run["generated_at"]),
      blocks: Array.isArray(run["blocks"]) ? (run["blocks"] as unknown[]).filter((b): b is string => typeof b === "string") : [],
    },
    reference: {
      state: REF_STATES.has(reference["state"] as ReadinessReference["state"])
        ? (reference["state"] as ReadinessReference["state"])
        : "unknown",
      run: str(reference["run"]),
    },
    events: {
      state: EVENT_STATES.has(events["state"] as ReadinessEvents["state"]) ? (events["state"] as ReadinessEvents["state"]) : "unknown",
      labels: labels.flatMap((l): ReadinessLabel[] => {
        const label = str(obj(l)["label"]);
        return label === null ? [] : [{ label, known: obj(l)["known"] === true, through: str(obj(l)["through"]) }];
      }),
    },
  };
}

async function read(open: boolean): Promise<AutomationsReadiness> {
  const specs = await specsCaller();
  const specsError =
    !specs.ok || specs.json === null
      ? (specs.error ?? "the finished runs read gave nothing")
      : specs.json["ok"] !== true
        ? String(specs.json["error"] ?? "the finished runs read failed")
        : null;
  // Fail closed: a row not plainly our own is licensed.
  const runs: Record<string, unknown[]> = {};
  const withheld = new Set<string>();
  const unreadable = new Set<string>();
  if (specsError === null) {
    for (const [name, rows] of Object.entries(obj(specs.json!["specs"]))) {
      const all = Array.isArray(rows) ? (rows as unknown[]) : [];
      runs[name] = all.filter((r) => open || obj(r)["licensed"] === false);
      // Only a withheld run the module would have counted hides the answer: it never counts a one-contract run.
      if (all.some((r) => !runs[name]!.includes(r) && obj(r)["sizing"] !== "one_contract")) withheld.add(name);
    }
    for (const file of Array.isArray(specs.json!["unreadable"]) ? (specs.json!["unreadable"] as unknown[]) : []) {
      const m = typeof file === "string" ? RESULT_FILE.exec(file) : null;
      if (m) unreadable.add(m[1]!);
    }
  }
  const res = await moduleCaller(JSON.stringify(specsError === null ? { runs } : {}));
  if (!res.ok || res.json === null) return { date: null, automations: {}, error: res.ok ? "the readiness read gave nothing" : res.error };
  if (res.json["ok"] !== true) return { date: null, automations: {}, error: String(res.json["error"] ?? "the readiness read failed") };
  const automations: Record<string, AutomationReadiness> = {};
  for (const [name, raw] of Object.entries(obj(res.json["automations"]))) {
    const row = shape(raw);
    const settled = row.run.state === "ready" || row.run.state === "study";
    if (!settled && withheld.has(name)) row.run = { state: "withheld", run: null, generated_at: null, blocks: [] };
    else if (row.run.state === "none" && unreadable.has(name)) row.run = { ...row.run, state: "unknown" };
    automations[name] = row;
  }
  return { date: str(res.json["date"]), automations, error: specsError };
}

export async function readAutomationsReadiness(now: number = Date.now()): Promise<AutomationsReadiness> {
  const open = backtestResultsOn(await getFeatures());
  return memo.get(open ? "open" : "withheld", TTL_MS, now, () => read(open));
}
