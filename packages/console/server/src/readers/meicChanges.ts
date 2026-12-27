import path from "node:path";
import type { MeicChange, MeicChangeScope, MeicChanges, MeicRuleChange } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { AsyncMemo, keepGood } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";
import { CURRENT_ERA, type MeicScopeFilter } from "./meic.js";

/**
 * MEIC's changes tab (`python -m cherrypick.meic.cli changes`), over the paper ledger. MEIC picks the arm
 * each one is read against and where its count starts, and core pairs and reads them: this names the
 * fields and works nothing out.
 */

const UNAVAILABLE = "MEIC's changes could not be read — cherrypick-meic must be installed (pip install -e packages/meic)";
// Every arm's sessions are resampled; the answer moves when a session settles.
const TTL_MS = 120_000;

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (argv) => spawnModuleCliAsync(["-m", "cherrypick.meic.cli", ...argv], UNAVAILABLE, [0, 1], 60_000);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setMeicChangesCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

type Printed = Omit<MeicChange, "toGo" | "pairedFirst" | "pairedLast"> & {
  togo: number | null;
  paired_first: string | null;
  paired_last: string | null;
};
const changeOf = ({ togo, paired_first, paired_last, ...c }: Printed): MeicChange => ({
  ...c,
  toGo: togo,
  pairedFirst: paired_first,
  pairedLast: paired_last,
});
const list = <T>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);
const day = (v: unknown) => (typeof v === "string" ? v : null);

export async function readMeicChanges(
  config: ConsoleConfig,
  scope: MeicChangeScope,
  filter: Pick<MeicScopeFilter, "symbol" | "era">,
  now: number = Date.now(),
): Promise<MeicChanges> {
  const argv = [
    "--db",
    path.join(config.paths.meicDir, "paper_trades.db"),
    "changes",
    `--scope=${scope}`,
    `--era=${filter.era ?? CURRENT_ERA}`,
    ...(filter.symbol === null ? [] : [`--symbol=${filter.symbol}`]),
  ];
  const res = await keepGood(memo, argv.join(" "), TTL_MS, now, () => caller(argv));
  const j = res.json ?? {};
  const failed = !res.ok || j["ok"] !== true;
  return {
    error: failed ? (res.error ?? (typeof j["error"] === "string" ? j["error"] : "the changes read gave nothing")) : null,
    scope,
    needed: typeof j["min_sessions"] === "number" ? j["min_sessions"] : 0,
    first: day(j["first"]),
    last: day(j["last"]),
    changes: list<Printed>(j["changes"]).map(changeOf),
    past: list<Printed>(j["past"]).map(changeOf),
    unscored: (j["unscored"] as MeicChanges["unscored"] | undefined) ?? { changes: 0, past: 0 },
    rules: list<MeicRuleChange>(j["rules"]),
  };
}
