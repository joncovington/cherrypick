import fs from "node:fs";
import path from "node:path";
import type { ArmModule, RetiredArmsPayload } from "@console/shared";
import { meicRiskConfigPath, type ConsoleConfig } from "../config.js";
import { readJson } from "./db.js";

/** Where each module keeps its arm registry (`core.registry.registry_path`): `<module>.json` in the
 *  config dir, which the module configs share, except MEIC's risk config. */
export function registryFile(config: ConsoleConfig, module: string): string {
  if (module === "meic") return meicRiskConfigPath(config);
  return path.join(path.dirname(config.paths.fliesConfig), `${module}.json`);
}

/** The suite's accepted registry spellings, in core's order (`config.ARM_REGISTRY_KEYS`). */
const ARM_REGISTRY_KEYS = ["arms", "books", "profiles"] as const;

/** The registry under whichever spelling the file uses: the suite reads `arms`, `books` and
 *  `profiles` alike (`cherrypick.core.config`), so this does too. */
export function registryOf(doc: Record<string, unknown>): Record<string, unknown> {
  for (const key of ARM_REGISTRY_KEYS) {
    const v = doc[key];
    if (v !== null && typeof v === "object" && !Array.isArray(v)) return v as Record<string, unknown>;
  }
  return {};
}

/** A block's arm names: its keys, less the `_`-prefixed notes a config keeps beside them. */
function namesOf(block: unknown): string[] {
  if (block === null || typeof block !== "object" || Array.isArray(block)) return [];
  return Object.keys(block).filter((k) => !k.startsWith("_"));
}

/**
 * The arms a module's config `doc` names, by the module's own shape; null when it names none.
 * MIRRORS `core.registry.arms_in` (held to it by `registry-arms-mirror.test.ts`): earnings books each
 * strategy as `strat_test:<strategy>`, automations names its `automations` block, calendars runs its
 * books again under `friday:`, and every other module reads the first registry spelling present.
 */
export function armsIn(module: string, doc: unknown): Set<string> | null {
  if (doc === null || typeof doc !== "object" || Array.isArray(doc)) return null;
  const d = doc as Record<string, unknown>;
  if (module === "earnings") {
    const names = namesOf(d["strategies"]);
    return names.length ? new Set(names.map((s) => `strat_test:${s}`)) : null;
  }
  if (module === "automations") {
    const names = namesOf(d["automations"]);
    return names.length ? new Set(names) : null;
  }
  const key = ARM_REGISTRY_KEYS.find((k) => k in d);
  const names = key === undefined ? [] : namesOf(d[key]);
  if (!names.length) return null;
  return module === "calendars" ? new Set([...names, ...names.map((b) => `friday:${b}`)]) : new Set(names);
}

/** The arms `module`'s config names now, or null (fail open) when it is missing or unreadable.
 *  MEIC's is its own risk file alone, as in `core.registry.registry_path`: the shipped control-only
 *  example MEIC falls back to would make every other arm history while the home file is lost. */
export function registryArms(config: ConsoleConfig, module: string): Set<string> | null {
  try {
    const file = module === "meic" ? config.paths.meicRiskConfig : registryFile(config, module);
    return armsIn(module, readJson(file));
  } catch {
    return null; // no config dir to resolve the file in
  }
}

/** Whether `arm` is history (#1579): the registry is known and does not hold it. An unknown
 *  registry makes nothing history, so a lost config never hides or unpairs a live arm. */
export function isHistory(arm: string, registry: Set<string> | null): boolean {
  return registry !== null && !registry.has(arm);
}

/** Retired = the module's own config says `enabled: false`. A missing or unreadable file lists
 *  nothing, so the filters fall back to showing every arm rather than hiding live ones. */
export function readRetiredArms(config: ConsoleConfig): RetiredArmsPayload {
  const modules: ArmModule[] = ["flies", "meic", "bwb", "curve", "pmcc", "contango"];
  const retired = {} as Record<ArmModule, string[]>;
  for (const module of modules) {
    let names: string[] = [];
    try {
      const doc = JSON.parse(fs.readFileSync(registryFile(config, module), "utf8")) as Record<string, unknown>;
      names = Object.entries(registryOf(doc))
        .filter(([, v]) => v !== null && typeof v === "object" && (v as Record<string, unknown>)["enabled"] === false)
        .map(([name]) => name)
        .sort();
    } catch {
      names = [];
    }
    retired[module] = names;
  }
  return { retired };
}
