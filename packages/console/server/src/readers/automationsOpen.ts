import type { AutomationOpenTotal, AutomationsOpen } from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";
import { camelize } from "./automationsDay.js";

/**
 * Everything the automations hold now, asked of the module (`python -m cherrypick.automations.cli open`): each trade's
 * net after entry costs, its price against the strikes it sold, its path since it opened, what would end it, and the
 * most they can lose. All of it is the module's (`openread.py`); the keys become camelCase and nothing else changes. A
 * failure folds to `{ok: false, error}`, never an empty book.
 */

const UNAVAILABLE = "the open trades could not be read — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 30_000;

type Caller = () => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = () => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "open"], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAutomationsOpenCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

const NONE = { open: 0, unpriced: 0, maxLoss: null, net: null };
const NO_TOTAL: AutomationOpenTotal = {
  ...NONE,
  rolled: 0,
  past: 0,
  entryValue: null,
  worth: null,
  since: null,
  entryFees: null,
  entrySlippage: null,
};

export function emptyOpen(error: string | null): AutomationsOpen {
  return {
    ok: error === null,
    error,
    absent: false,
    today: "",
    priced: null,
    trades: [],
    prices: {},
    total: { ...NO_TOTAL },
    byAutomation: [],
    byDay: [],
    week: { ...NONE, next: false, hows: [] },
    expired: [],
  };
}

export async function readAutomationsOpen(now: number = Date.now()): Promise<AutomationsOpen> {
  const res = await memo.get("open", TTL_MS, now, () => caller());
  if (!res.ok || res.json === null) return emptyOpen(res.ok ? "the open read gave nothing" : res.error);
  if (res.json["ok"] !== true) return emptyOpen(String(res.json["error"] ?? "the open read failed"));
  if (res.json["absent"] === true) return { ...emptyOpen(null), absent: true };
  return { ...emptyOpen(null), ...(camelize(res.json) as Partial<AutomationsOpen>), ok: true, error: null, absent: false };
}
