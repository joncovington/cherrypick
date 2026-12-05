import { ARM_SETTING_MODULES, type ArmSettingModule, type ArmSettings, type ArmSettingsResult } from "@console/shared";
import { AsyncMemo } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * A module's arms in words (#1798): `python -m cherrypick.<module>.cli arm-settings`, each running arm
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

export const isArmSettingModule = (m: string): m is ArmSettingModule => (ARM_SETTING_MODULES as readonly string[]).includes(m);

const SECTIONS = new Set(["TRADE", "ENTRY", "FILTERS", "EXITS", "SIZE", "OTHER"]);
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** One arm as the module printed it, or null when it is not that shape. */
function armOf(v: unknown): ArmSettings | null {
  if (!isObj(v) || typeof v["name"] !== "string" || !Array.isArray(v["rows"])) return null;
  const rows = v["rows"].filter(
    (r): r is ArmSettings["rows"][number] =>
      isObj(r) &&
      SECTIONS.has(String(r["section"])) &&
      typeof r["key"] === "string" &&
      typeof r["label"] === "string" &&
      typeof r["value"] === "string",
  );
  return { name: v["name"], spec: isObj(v["spec"]) ? v["spec"] : {}, rows };
}

export async function readArmSettings(module: ArmSettingModule, now: number = Date.now()): Promise<ArmSettingsResult> {
  const res = await memo.get(module, TTL_MS, now, () => caller(module));
  if (!res.ok) return { module, arms: [], error: res.error };
  if (res.json?.["ok"] !== true) return { module, arms: [], error: String(res.json?.["error"] ?? `${module}'s arms could not be read`) };
  const arms = Array.isArray(res.json["arms"]) ? res.json["arms"].map(armOf).filter((a): a is ArmSettings => a !== null) : [];
  return { module, arms, error: null };
}
