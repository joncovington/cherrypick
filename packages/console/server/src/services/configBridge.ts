import { suitePython } from "@console/shared/paths";
import { spawn } from "node:child_process";
import { pythonArgv, timedOut } from "./moduleCli.js";

/**
 * The console's only route to suite config: the orchestrator's own editor, reached as a subprocess
 * (`python -m cherrypick.orchestrator.configcli`, JSON in / JSON out).
 *
 * This package holds NO config-writing logic of its own, deliberately. The guarded-pointer table
 * (which is what makes it impossible to arm or de-risk live trading from here), the byte-span
 * splicing that keeps a config's `_note`/`_header` documentation and key order intact, the
 * timestamped backup and the atomic write are live-safety properties that live in one place in
 * Python. A TypeScript reimplementation would be a second copy free to drift from the first.
 *
 * Same bridging pattern, and the same reason, as `auth/suiteBridge.ts`: the authority lives on the
 * Python side and Node asks it rather than reproducing it.
 */

export type BridgeCode =
  | "guarded"
  | "conflict"
  | "invalid"
  | "not_found"
  | "bad_request"
  | "unavailable"
  // `set_live_arm`'s own refusals (orchestrator `livearm.py`): each says a different thing to a person.
  | "confirm_required"
  | "unsupported"
  | "unknown_arm"
  | "no_twin"
  | "not_flat"
  | "status_unreadable"
  | "journal_unwritable";

export interface BridgeFailure {
  ok: false;
  error: string;
  code: BridgeCode;
  /** Present on a guarded/not-found refusal: the pointer that was refused. */
  pointer?: string;
  issues?: Array<[string, string]>;
  /** Present on `not_flat`: why the loop cannot change its arm now, in words. */
  blockers?: string[];
}

export type BridgeOk = { ok: true } & Record<string, unknown>;
export type BridgeResult = BridgeOk | BridgeFailure;

export type BridgeRequest =
  | { op: "targets" }
  | { op: "load"; target: string }
  | { op: "save"; target: string; expected_mtime?: number | null; edits: Array<{ pointer: string; value: unknown }> }
  | { op: "halt_status" }
  | { op: "set_halt"; present: boolean; confirm?: string }
  | { op: "live_arm_options" }
  | { op: "set_live_arm"; module: "meic"; arm: string; confirm: string }
  | { op: "features" }
  | { op: "automation_backtest"; name: string; window?: string; one_contract?: boolean; go_on?: boolean }
  | { op: "automation_runs"; name: string }
  | { op: "automation_run"; name: string; run: string }
  | { op: "automation_ideas"; name: string }
  | { op: "automation_idea_searches"; name: string }
  | { op: "automation_idea_search"; name: string; id: string }
  | { op: "automation_idea_declare"; name: string; id: string; idea: string; mechanism?: string }
  | { op: "automation_idea_holdout"; name: string; id: string; idea: string }
  | { op: "library_results" }
  | { op: "library_uncovered" }
  | { op: "library_declare"; id: string; point: string; mechanism?: string }
  | { op: "automation_grid"; name: string }
  | { op: "automation_grids"; name: string }
  | { op: "automation_grid_result"; name: string; id: string }
  | { op: "automation_grid_declare"; name: string; id: string; setting: string; mechanism?: string }
  | { op: "automation_grid_holdout"; name: string; id: string; setting: string }
  | { op: "automation_variants"; name: string }
  | { op: "automation_variant_batches"; name: string }
  | { op: "automation_variant_batch"; name: string; id: string }
  | { op: "automation_variant_declare"; name: string; id: string; variant: string; mechanism?: string }
  | { op: "automation_variant_holdout"; name: string; id: string; variant: string }
  | { op: "automation_draft"; name: string; automation?: Record<string, unknown> }
  | { op: "automation_today"; name: string; automation?: Record<string, unknown> }
  | { op: "automation_payoff"; name: string; automation?: Record<string, unknown> }
  | { op: "automation_strategy"; strategy: string; settings: Record<string, string | number | boolean> }
  | {
      op: "automation_entry";
      entry: string;
      settings: Record<string, string | number | boolean>;
      filters: Array<{ filter: string; settings: Record<string, string | number | boolean> }>;
    }
  | { op: "automation_save"; name: string; automation: Record<string, unknown>; create_only?: boolean }
  | { op: "automation_groups" }
  | {
      op: "automation_groups_check";
      groups: Record<string, unknown>;
      members: Record<string, string | null>;
      switches: Record<string, boolean>;
      starts?: Record<string, string>;
    }
  | {
      op: "automation_groups_save";
      groups: Record<string, unknown>;
      members: Record<string, string | null>;
      switches: Record<string, boolean>;
      starts?: Record<string, string>;
    }
  | { op: "automation_reference"; name: string; run: string | null }
  | { op: "automation_retire"; name: string; retired: boolean }
  | { op: "intent_set"; trade: string; intent: string | null; expected_mtime?: number }
  | { op: "fullset_plan"; symbol: string; from?: string }
  | { op: "fullset_add"; symbol: string; from?: string; run?: string };

const UNAVAILABLE = "config bridge unavailable — the orchestrator package must be installed (pip install -e packages/orchestrator)";

const TIMEOUT_MS = 20_000;
/**
 * An addition to the full set asks the backtest planner twice, then the automations module (its run).
 * The library's read answers in megabytes and works out again each result that changed, every one after
 * an update: seconds on an idle host and past the general limit on a busy one (#2207). Its limit stays under the orchestrator's own for the
 * same question (60 s), so this bridge's message is the one a person reads. The Not covered list asks the
 * screen script about every refused candidate: 11-17 s on an idle host.
 */
const SLOW_OPS: Partial<Record<BridgeRequest["op"], number>> = {
  fullset_add: 90_000,
  fullset_plan: 45_000,
  library_results: 45_000,
  library_uncovered: 45_000,
};

/** How long one op may run before its child is killed. */
export function limitFor(op: BridgeRequest["op"]): number {
  return SLOW_OPS[op] ?? TIMEOUT_MS;
}

/**
 * One configcli call, off the event loop: a synchronous spawn held every request and the heartbeat
 * for its ~0.5 s, once per target on the Config page (six in a row, ~3 s, 2026-11-02).
 */
function spawnCaller(req: BridgeRequest): Promise<BridgeResult> {
  return spawnBridge(req, pythonArgv(["-m", "cherrypick.orchestrator.configcli"]), limitFor(req.op));
}

/**
 * The spawn itself, with its argv and limit given so a test can run a real child at a short limit.
 * A child killed at its limit says it timed out, never that the package is missing: it started, so
 * the install is not what failed.
 */
export function spawnBridge(req: BridgeRequest, argv: string[], timeoutMs: number): Promise<BridgeResult> {
  return new Promise((resolve) => {
    const unavailable = (detail: string): void => resolve({ ok: false, code: "unavailable", error: `${UNAVAILABLE} ${detail}` });
    let child;
    try {
      child = spawn(suitePython(), argv, { windowsHide: true });
    } catch (err) {
      unavailable(`(${(err as Error).message})`);
      return;
    }
    let stdout = "";
    let stderr = "";
    child.stdout.setEncoding("utf-8").on("data", (d: string) => (stdout += d));
    child.stderr.setEncoding("utf-8").on("data", (d: string) => (stderr += d));
    let cutOff = false;
    const timer = setTimeout(() => {
      // Only a child this timer ended counts: one that had already exited as the limit passed
      // (its `close` not yet delivered) keeps its own answer, a write that landed included.
      cutOff = child.kill();
    }, timeoutMs);
    child.on("error", (err) => {
      clearTimeout(timer);
      unavailable(`(${err.message})`);
    });
    child.on("close", (status) => {
      clearTimeout(timer);
      if (cutOff && status !== 0) {
        resolve({ ok: false, code: "unavailable", error: timedOut(UNAVAILABLE, timeoutMs) });
        return;
      }
      // A refusal rides in the body on status 0; a non-zero status means the bridge itself broke,
      // which is a different thing for the caller to say and a different thing to fix.
      if (status !== 0) {
        unavailable(`— ${stderr.trim().split(/\r?\n/).pop() || `exit ${String(status)}`}`);
        return;
      }
      try {
        resolve(JSON.parse(stdout.trim()) as BridgeResult);
      } catch {
        unavailable("— unparseable response");
      }
    });
    child.stdin.on("error", () => undefined); // a child that dies early reports through `close`
    child.stdin.end(JSON.stringify(req));
  });
}

type Caller = (req: BridgeRequest) => BridgeResult | Promise<BridgeResult>;
let caller: Caller = spawnCaller;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setBridgeCaller(fn?: Caller): void {
  caller = fn ?? spawnCaller;
}

export async function callConfigCli(req: BridgeRequest): Promise<BridgeResult> {
  return caller(req);
}

/** The HTTP status a refusal maps to. Everything the client shows keys off this. */
export function statusForCode(code: BridgeCode): number {
  switch (code) {
    case "guarded":
      return 403;
    case "conflict":
      return 409;
    case "invalid":
      return 422;
    case "not_found":
      return 404;
    case "unavailable":
      return 502;
    case "not_flat":
      return 409;
    case "unknown_arm":
    case "no_twin":
      return 422;
    case "status_unreadable":
      return 503;
    case "journal_unwritable":
      return 500;
    default:
      return 400;
  }
}
