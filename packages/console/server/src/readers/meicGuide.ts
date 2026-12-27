import path from "node:path";
import type { MeicGuide } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { AsyncMemo, keepGood } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";

/**
 * MEIC's help tab (`python -m cherrypick.meic.cli arm-guide`). MEIC resolves each arm's settings and says
 * which differ from the arm it is read against, so this passes its answer on and works nothing out.
 */

const UNAVAILABLE = "MEIC's arms could not be read — cherrypick-meic must be installed (pip install -e packages/meic)";
// Settings and dates: it moves when someone edits an arm or an arm trades its first session.
const TTL_MS = 60_000;

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (argv) => spawnModuleCliAsync(["-m", "cherrypick.meic.cli", ...argv], UNAVAILABLE, [0, 1], 60_000);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setMeicGuideCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

export async function readMeicGuide(config: ConsoleConfig, now: number = Date.now()): Promise<MeicGuide> {
  const argv = ["--db", path.join(config.paths.meicDir, "paper_trades.db"), "arm-guide"];
  const res = await keepGood(memo, argv.join(" "), TTL_MS, now, () => caller(argv));
  const j = res.json ?? {};
  const failed = !res.ok || j["ok"] !== true;
  return {
    error: failed ? (res.error ?? (typeof j["error"] === "string" ? j["error"] : "the arms read gave nothing")) : null,
    arms: Array.isArray(j["arms"]) ? (j["arms"] as MeicGuide["arms"]) : [],
    past: Array.isArray(j["past"]) ? (j["past"] as MeicGuide["past"]) : [],
  };
}
