/**
 * What MEIC's config sets for an arm, resolved as `paper._merged_params` does, for the pages that draw a
 * rule beside what the arm holds. Pure over the two config files; nothing here reads a ledger.
 */
import path from "node:path";
import type { TradingMode } from "@console/shared";
import { meicRiskConfigPath, type ConsoleConfig } from "../config.js";
import { num, readJson, str } from "./db.js";

const obj = (v: unknown): Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : {};

/** `meic.json` and the arm registry, as read. */
export interface MeicArmConfig {
  base: unknown;
  registry: unknown;
}

export function readMeicArmConfig(config: ConsoleConfig): MeicArmConfig {
  return {
    base: readJson(path.join(config.paths.cherrypick, "config", "meic.json")),
    registry: config.paths.meicRiskConfig ? readJson(meicRiskConfigPath(config)) : null,
  };
}

/** The live loop trades `live.arm`, whatever the ledger calls it; an arm that shadows another
 *  (`shadow_of`, or live's for `follows_live`) falls back to that one before the top level. */
function layers(arm: string, mode: TradingMode, c: MeicArmConfig) {
  const top = obj(c.base);
  const live = obj(top["live"]);
  const profiles = obj(obj(c.registry)["profiles"]);
  const liveArm = str(live["arm"])?.trim() ?? "";
  const own = obj(profiles[mode === "live" ? liveArm : arm]);
  const shadowed = str(own["shadow_of"]) ?? (own["follows_live"] === true ? liveArm : null);
  return { top, live, own, shadowed: shadowed === null ? null : obj(profiles[shadowed]) };
}

/** One key's value for an arm: its own, else the arm it shadows, else the top level. */
export function armSetting(key: string, arm: string, mode: TradingMode, c: MeicArmConfig): unknown {
  const { top, own, shadowed } = layers(arm, mode, c);
  return own[key] ?? shadowed?.[key] ?? top[key];
}

/**
 * The most buying power an arm may have open, or null where nothing caps it. The `live` block's own cap
 * narrows what live trades and what its shadows start from; a shadow's own cap still stands over both.
 */
export function buyingPowerLimit(arm: string, mode: TradingMode, c: MeicArmConfig): number | null {
  const KEY = "max_open_bp_dollars";
  const { top, live, own, shadowed } = layers(arm, mode, c);
  const cap = (v: unknown) => num(v) || null;
  if (mode !== "live" && KEY in own) return cap(own[KEY]);
  const under = cap(mode === "live" ? (own[KEY] ?? top[KEY]) : (shadowed?.[KEY] ?? top[KEY]));
  const narrowed = mode === "live" || shadowed !== null ? cap(live[KEY]) : null;
  return under === null || narrowed === null ? (under ?? narrowed) : Math.min(under, narrowed);
}

/** What one side may cost before the arm closes it, a share, or null where the arm holds to settlement. The
 *  ratio is the trade's own, as the loop reads it, else the arm's. */
export function sideStop(arm: string, mode: TradingMode, c: MeicArmConfig, ratio: number | null, credit: number | null): number | null {
  if (armSetting("per_side_stop_management", arm, mode, c) === false || credit === null) return null;
  const times = ratio || num(armSetting("stop_trigger_ratio", arm, mode, c));
  return times ? Math.round(times * credit * 10_000) / 10_000 : null;
}
