import fs from "node:fs";
import path from "node:path";
import type { ArmModule, ArmStanding, RetiredArmsPayload } from "@console/shared";
import { meicRiskConfigPath, type ConsoleConfig } from "../config.js";
import { readJson } from "./db.js";
import { readVerdict } from "../services/verdictBridge.js";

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

/** The strategies earnings' filtered arm runs (MIRRORS `core.registry.EARNINGS_FILTERED_STRATEGIES`). */
export const EARNINGS_FILTERED_STRATEGIES: readonly string[] = ["iron_condor", "iron_fly"];

/** Earnings' exit arms, exit -> the strategies it runs on (MIRRORS `core.registry.EARNINGS_EXIT_ARMS`). */
export const EARNINGS_EXIT_ARMS: Readonly<Record<string, readonly string[]>> = {
  "protect-breakeven": ["iron_condor"],
  "hold-3": ["expected_move_butterfly"],
};

/** A block's arm names: its keys, less the `_`-prefixed notes a config keeps beside them. */
function namesOf(block: unknown): string[] {
  if (block === null || typeof block !== "object" || Array.isArray(block)) return [];
  return Object.keys(block).filter((k) => !k.startsWith("_"));
}

/**
 * The arms a module's config `doc` names, by the module's own shape; null when it names none.
 * MIRRORS `core.registry.arms_in` (held to it by `registry-arms-mirror.test.ts`): earnings books each
 * strategy as `strat_test:<strategy>` and adds the filtered arm `filtered:<strategy>` for the condor and
 * the fly (#2110) and the exit arm `exit:<exit>:<strategy>`, automations names its `automations` block, calendars runs its
 * books again under `friday:`, and every other module reads the first registry spelling present.
 */
export function armsIn(module: string, doc: unknown): Set<string> | null {
  if (doc === null || typeof doc !== "object" || Array.isArray(doc)) return null;
  const d = doc as Record<string, unknown>;
  if (module === "earnings") {
    const names = namesOf(d["strategies"]);
    if (!names.length) return null;
    const filtered = names.filter((s) => EARNINGS_FILTERED_STRATEGIES.includes(s)).map((s) => `filtered:${s}`);
    const exits = Object.entries(EARNINGS_EXIT_ARMS).flatMap(([e, ss]) => names.filter((s) => ss.includes(s)).map((s) => `exit:${e}:${s}`));
    return new Set([...names.map((s) => `strat_test:${s}`), ...filtered, ...exits]);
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

/**
 * Each arm's standing: history from the registry (`isHistory`), else retired where `retiredSince`
 * names it (with its date, or null), else trading. Fails open: an unknown registry or retired list
 * makes an arm trading, never hidden.
 */
export function armStandings(
  tags: readonly string[],
  registry: Set<string> | null,
  retiredSince: ReadonlyMap<string, string | null>,
): Map<string, ArmStanding> {
  const standing = (tag: string): ArmStanding => {
    if (isHistory(tag, registry)) return { kind: "history", since: null };
    if (retiredSince.has(tag)) return { kind: "retired", since: retiredSince.get(tag) ?? null };
    return { kind: "trading", since: null };
  };
  return new Map(tags.map((tag) => [tag, standing(tag)]));
}

/**
 * The arms `module` has retired, each with its date where the module records one, from the module's
 * own source, by the shapes `armsIn` reads: earnings' strategy report (the verdict's per-arm
 * `retired`, the first session the arm's structure opened nothing), automations' `retired` date on
 * each automation, and every other module's `enabled: false` with no date (calendars' under its
 * `friday:` twin too). An unavailable report or file retires nothing (`armStandings` fails open), and
 * this never rejects: a caller starts it beside its own read and may return before awaiting it.
 */
export async function retiredSince(config: ConsoleConfig, module: string): Promise<Map<string, string | null>> {
  try {
    if (module === "earnings") {
      const res = await readVerdict(null, false);
      const arms = res.ok && res.verdict !== null ? res.verdict.arms : [];
      return new Map(arms.filter((a) => a.retired !== null).map((a) => [a.arm, a.retired]));
    }
    if (module === "automations") return new Map(retiredAutomations(config));
    const off = disabledArms(config, module);
    const tags = module === "calendars" ? [...off, ...off.map((b) => `friday:${b}`)] : off;
    return new Map(tags.map((arm) => [arm, null]));
  } catch {
    return new Map();
  }
}

/** Each automation whose `retired` is set, with that date (`automations.arms`: false, or the ISO
 *  date it was retired). */
function retiredAutomations(config: ConsoleConfig): Array<[string, string]> {
  try {
    const doc = readJson(registryFile(config, "automations")) as Record<string, unknown>;
    const block = doc["automations"];
    if (block === null || typeof block !== "object" || Array.isArray(block)) return [];
    return Object.entries(block as Record<string, unknown>).flatMap(([name, v]) => {
      const retired = v !== null && typeof v === "object" ? (v as Record<string, unknown>)["retired"] : undefined;
      return typeof retired === "string" && retired !== "" ? [[name, retired] as [string, string]] : [];
    });
  } catch {
    return [];
  }
}

/** Each of `tags`' standing in `module`: `armStandings` over its registry and `retired`, the
 *  module's `retiredSince`, which a caller starts beside its own read (earnings' is a subprocess).
 *  The one call both the performance and the analysis reads make, so the two never disagree. */
export async function standingsFor(
  config: ConsoleConfig,
  module: string,
  tags: readonly string[],
  retired: Promise<Map<string, string | null>>,
): Promise<Map<string, ArmStanding>> {
  return armStandings(tags, registryArms(config, module), await retired);
}

/** The arms `module`'s own config declares `enabled: false`, sorted; none for a missing or unreadable
 *  file. Reads that one file only. */
function disabledArms(config: ConsoleConfig, module: string): string[] {
  try {
    const doc = JSON.parse(fs.readFileSync(registryFile(config, module), "utf8")) as Record<string, unknown>;
    return Object.entries(registryOf(doc))
      .filter(([, v]) => v !== null && typeof v === "object" && (v as Record<string, unknown>)["enabled"] === false)
      .map(([name]) => name)
      .sort();
  } catch {
    return [];
  }
}

/** Retired = the module's own config says `enabled: false`. A missing or unreadable file lists
 *  nothing, so the filters fall back to showing every arm rather than hiding live ones. */
export function readRetiredArms(config: ConsoleConfig): RetiredArmsPayload {
  const modules: ArmModule[] = ["flies", "meic", "bwb", "curve", "pmcc", "contango"];
  const retired = {} as Record<ArmModule, string[]>;
  for (const module of modules) retired[module] = disabledArms(config, module);
  return { retired };
}
