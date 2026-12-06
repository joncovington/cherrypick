import { ARM_SECTIONS, ARM_STATES, type ArmSettingModule, type ArmState, type ArmSettings, type ArmSettingsResult } from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * A module's arms in words (#1798): `python -m cherrypick.<module>.cli arm-settings`, each declared arm
 * resolved and worded by the module itself and passed through. Config read only; no figure.
 */

const TTL_MS = 60_000;

type Caller = (module: ArmSettingModule) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (module) =>
  spawnModuleCliAsync(
    ["-m", `cherrypick.${module}.cli`, "arm-settings"],
    `${module}'s arms could not be read: the module must be installed`,
  );
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setArmSettingsCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

const SECTIONS = new Set<string>(ARM_SECTIONS);
const STATES = new Set<string>(ARM_STATES);
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** One arm as the module printed it, or null when it is not that shape. */
function armOf(v: unknown): ArmSettings | null {
  if (!isObj(v) || typeof v["name"] !== "string" || !Array.isArray(v["rows"])) return null;
  const rows = v["rows"]
    .filter(
      (r): r is ArmSettings["rows"][number] =>
        isObj(r) &&
        SECTIONS.has(String(r["section"])) &&
        typeof r["key"] === "string" &&
        typeof r["label"] === "string" &&
        typeof r["value"] === "string",
    )
    // A scope the tab cannot read keeps its row, read as the arm's own.
    .map(({ scope, ...r }) => (scope === "module" ? { ...r, scope } : r));
  // An arm that names no state runs; one whose state the tab cannot read is never said to.
  const named = v["state"] !== undefined;
  const known = STATES.has(String(v["state"]));
  const state: ArmState = !named ? "running" : known ? (v["state"] as ArmState) : "off";
  const reason =
    named && !known
      ? `the module gave a state the tab cannot read: ${String(v["state"])}`
      : typeof v["reason"] === "string"
        ? v["reason"]
        : null;
  return { name: v["name"], state, reason, spec: isObj(v["spec"]) ? v["spec"] : {}, rows };
}

export async function readArmSettings(module: ArmSettingModule, now: number = Date.now()): Promise<ArmSettingsResult> {
  const res = await memo.get(module, TTL_MS, now, () => caller(module));
  if (!res.ok) return { module, arms: [], note: null, error: res.error };
  if (res.json?.["ok"] !== true)
    return { module, arms: [], note: null, error: String(res.json?.["error"] ?? `${module}'s arms could not be read`) };
  const arms = Array.isArray(res.json["arms"]) ? res.json["arms"].map(armOf).filter((a): a is ArmSettings => a !== null) : [];
  const note = typeof res.json["note"] === "string" ? res.json["note"] : null;
  return { module, arms, note, error: null };
}
