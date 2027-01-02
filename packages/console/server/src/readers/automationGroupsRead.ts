import {
  readModelledCounts,
  type AutomationsGroupsRead,
  type AutomationsGroupUnit,
  type AutomationsLine,
  type AutomationsOpenMark,
} from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * Every automation group read as one unit (`python -m cherrypick.automations.cli groups-read`): its
 * members' line stacked, net and drawdown against its allocation, the most risk held at once against
 * its cap, the entries the cap or a share refused, and how its members move together. The package
 * computes all of it; here its snake-case line is put in the performance page's own line shape, and
 * what its members hold open is added from the marks the performance page reads.
 */

const UNAVAILABLE = "the group read is unavailable — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 60_000;

type Caller = () => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = () => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "groups-read"], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setGroupsReadCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

/** Forget the memoised read, so a save's moves and budgets show at once. */
export function invalidateGroupUnits(): void {
  memo.clear();
}

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** What `members` hold open, added: null where they hold nothing, and no figure once any one is unpriced. */
function openOf(members: unknown, open: Record<string, AutomationsOpenMark>): AutomationsOpenMark | null {
  const held = (Array.isArray(members) ? members : []).flatMap((m) => open[String(m)] ?? []);
  if (held.length === 0) return null;
  const marked = held.some((o) => o.marked === null) ? null : Math.round(held.reduce((t, o) => t + o.marked!, 0) * 100) / 100;
  return { positions: held.reduce((t, o) => t + o.positions, 0), marked };
}

/** The stretch of the curve the largest fall ran over, or null where the two do not fit. */
function fallOf(v: unknown, points: number): AutomationsLine["fall"] {
  const f = (typeof v === "object" && v !== null ? v : {}) as Record<string, unknown>;
  const { start, end } = f;
  if (!Number.isInteger(end) || (end as number) < 0 || (end as number) >= points) return null;
  if (start !== null && (!Number.isInteger(start) || (start as number) < 0 || (start as number) >= (end as number))) return null;
  return { start: start as number | null, end: end as number };
}

/** The package's line (`groupread.line`) in the performance page's shape. */
export function lineFrom(raw: unknown): AutomationsLine {
  const r = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  const curve = Array.isArray(r["curve"]) ? (r["curve"] as Array<Record<string, unknown>>) : [];
  return {
    trades: num(r["trades"]) ?? 0,
    net: num(r["net"]) ?? 0,
    gross: num(r["gross"]) ?? 0,
    fees: num(r["fees"]) ?? 0,
    settlement: num(r["settlement"]) ?? 0,
    slippage: num(r["slippage"]) ?? 0,
    netStress: num(r["net_stress"]) ?? 0,
    netMid: num(r["net_mid"]) ?? 0,
    wins: num(r["wins"]) ?? 0,
    mean: num(r["mean"]),
    worst: num(r["worst"]),
    drawdown: num(r["drawdown"]) ?? 0,
    floorSettled: num(r["floor_settled"]) ?? 0,
    // A line from a package before the split has no `net_priced`: nothing was marked, so it is the whole net.
    netPriced: "net_priced" in r ? num(r["net_priced"]) : (num(r["net"]) ?? 0),
    // A line from a package before the counts by kind has the floor's count alone.
    modelled: "modeled" in r ? readModelledCounts(r["modeled"]) : readModelledCounts({ floor_settled: num(r["floor_settled"]) }),
    curve: curve.map((p) => ({ x: String(p["x"] ?? ""), y: num(p["y"]) ?? 0 })),
    fall: fallOf(r["fall"], curve.length),
  };
}

export async function readGroupUnits(
  now: number = Date.now(),
  open: Record<string, AutomationsOpenMark> = {},
): Promise<AutomationsGroupsRead> {
  const res = await memo.get("read", TTL_MS, now, () => caller());
  const empty: AutomationsGroupsRead = { groups: [], ungrouped: { members: [], line: lineFrom({}) }, error: null };
  if (!res.ok || res.json === null) return { ...empty, error: res.ok ? "the group read gave nothing" : res.error };
  if (res.json["ok"] !== true) return { ...empty, error: String(res.json["error"] ?? "the group read failed") };
  const groups = Array.isArray(res.json["groups"]) ? (res.json["groups"] as Array<Record<string, unknown>>) : [];
  const loose = (res.json["ungrouped"] ?? {}) as Record<string, unknown>;
  return {
    groups: groups.map((g) => ({ ...(g as unknown as AutomationsGroupUnit), line: lineFrom(g["line"]), open: openOf(g["members"], open) })),
    ungrouped: {
      members: Array.isArray(loose["members"]) ? (loose["members"] as string[]) : [],
      line: lineFrom(loose["line"]),
      open: openOf(loose["members"], open),
    },
    error: null,
  };
}
