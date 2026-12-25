import type { LiveDryRun } from "@console/shared";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";

/**
 * Earnings' live readiness, read from the module that owns it (`python -m
 * cherrypick.earnings.live_loop --status`): files, the ledger and the keyring, never a broker. This file
 * spawns one read-only verb and holds no verb that arms, disarms or halts.
 *
 * A failed or malformed answer is `{ok: false, error}`: a dead bridge reads as neither ready nor not.
 */

const UNAVAILABLE = "earnings live status unavailable — is cherrypick-earnings installed?";

export interface EarningsLiveGate {
  name: string;
  ok: boolean;
  reason: string;
  /** `all`: the loop does nothing while it is unmet. `entries`: what is held is still managed. */
  blocks: "all" | "entries";
}

export interface EarningsLiveStatus {
  today: string | null;
  /** The module's literal boolean, null when it does not say. */
  dryRun: boolean | null;
  note: string | null;
  account: unknown;
  armedToday: boolean;
  /** Whether an arm given now would stand until switched off (`next_arm_stands`). */
  nextArmStands: boolean;
  halted: boolean;
  gates: EarningsLiveGate[];
  /** null: the ledger could not be read, so what is held is unknown. */
  openPositions: number | null;
  workingOrders: number | null;
  held: boolean;
}

const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

export function shapeEarningsStatus(res: SpawnedJson): { ok: true; status: EarningsLiveStatus } | { ok: false; error: string } {
  if (!res.ok || res.json === null) return { ok: false, error: res.error ?? "no answer" };
  const d = res.json;
  if (d["ok"] === false) return { ok: false, error: str(d["error"]) ?? "status refused" };
  const gates = (Array.isArray(d["gates"]) ? (d["gates"] as unknown[]) : []).flatMap((g): EarningsLiveGate[] => {
    const r = (typeof g === "object" && g !== null ? g : {}) as Record<string, unknown>;
    const name = str(r["name"]);
    if (name === null || typeof r["ok"] !== "boolean") return [];
    // Anything but the literal `entries` is read as the stricter one.
    return [{ name, ok: r["ok"], reason: str(r["reason"]) ?? "", blocks: r["blocks"] === "entries" ? "entries" : "all" }];
  });
  if (gates.length === 0) return { ok: false, error: `${UNAVAILABLE} (the status has no gates: the package may be out of date)` };
  const hold = (typeof d["broker_held"] === "object" && d["broker_held"] !== null ? d["broker_held"] : {}) as Record<string, unknown>;
  const some = (v: unknown): boolean => typeof v === "object" && v !== null && Object.keys(v).length > 0;
  return {
    ok: true,
    status: {
      today: str(d["today"]),
      dryRun: typeof d["dry_run"] === "boolean" ? d["dry_run"] : null,
      note: str(d["note"]),
      account: d["account"],
      armedToday: d["armed_today"] === true,
      nextArmStands: d["next_arm_stands"] === true,
      halted: d["halt_flag"] === true,
      gates,
      openPositions: num(d["open_positions"]),
      workingOrders: num(d["working_orders"]),
      held: some(hold["unresolved"]) || some(hold["unrecorded"]),
    },
  };
}

type Caller = () => SpawnedJson | Promise<SpawnedJson>;
const spawnCaller: Caller = () => spawnModuleCliAsync(["-m", "cherrypick.earnings.live_loop", "--status"], UNAVAILABLE);
let caller: Caller = spawnCaller;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setEarningsLiveCaller(fn?: Caller): void {
  caller = fn ?? spawnCaller;
}

const TTL_MS = 30_000;
const cache = new AsyncMemo<LiveDryRun>();

/** The dry-run posture for the page's chip, from the status's own boolean: anything else is unknown. */
export function readEarningsDryRun(now = Date.now()): Promise<LiveDryRun> {
  return cache.get("dry-run", TTL_MS, now, async () => {
    const s = shapeEarningsStatus(await caller());
    return !s.ok || s.status.dryRun === null ? "unknown" : s.status.dryRun ? "dry-run" : "live";
  });
}

/** Drop the memoised readout. Tests only. */
export function resetEarningsLiveCache(): void {
  cache.clear();
}
