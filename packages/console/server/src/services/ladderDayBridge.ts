import path from "node:path";
import type {
  BridgedResult,
  LadderArms,
  LadderChanges,
  LadderCosts,
  LadderDay,
  LadderDecisions,
  LadderGuide,
  LadderHeld,
  LadderLiveArms,
  LadderLiveChanges,
  LadderLiveCosts,
  LadderLiveDay,
  LadderLiveDecisions,
  LadderLiveHeld,
  LadderLivePerformance,
  LadderPerformance,
  LadderSold,
  LadderSoldPath,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { AsyncMemo } from "./asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "./moduleCli.js";

/**
 * One ladder session as what happened, asked of the module (`python -m cherrypick.ladder.cli day`):
 * the fills folded across the arms that shared them, each arm's realized money and marks, the levels
 * skipped at a cap, the quote gaps and the next buys at the close (`day.paper_day`); with `--live`,
 * the live ledger's session: its arm and disarm, the dry-run intents, its lots and paper's twin
 * (`day.live_day`). Every figure and every fold is the module's; the page words them.
 *
 * "Mirror a query, bridge a derivation": the folding, the marks (`rules.money`) and the next levels
 * (`rules.buy_level`, chain's anchor) are derivations. Both reads open the ledgers read only. A date
 * that is not `YYYY-MM-DD` never reaches a process. Memoised briefly per date: the page polls while a
 * session is open.
 */

const UNAVAILABLE = "ladder day read unavailable — is cherrypick-ladder installed?";
const TTL_MS = 20_000;
const DATE = /^\d{4}-\d{2}-\d{2}$/;

export type LadderDayMode = "paper" | "live";

function argv(config: ConsoleConfig, mode: LadderDayMode, date: string | null): string[] {
  const out = ["-m", "cherrypick.ladder.cli", "--db", path.join(config.paths.ladderDir, "paper_trades.db"), "day"];
  if (date !== null) out.push("--date", date);
  if (mode === "live") out.push("--live", "--live-db", path.join(config.paths.ladderDir, "live_trades.db"));
  return out;
}

type Caller = (argv: string[]) => SpawnedJson | Promise<SpawnedJson>;
const realCaller: Caller = (a) => spawnModuleCliAsync(a, UNAVAILABLE);
let caller: Caller = realCaller;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setLadderDayCaller(fn?: Caller): void {
  caller = fn ?? realCaller;
}

const cache = new AsyncMemo<SpawnedJson>();

/** Drop the memoised responses. Tests only. */
export function resetLadderDayCache(): void {
  cache.clear();
}

/** A `date` query value the module may be asked for, or null for "the latest with data". */
export function ladderDayDate(raw: unknown): string | null | undefined {
  if (raw === undefined || raw === null || raw === "") return null;
  return typeof raw === "string" && DATE.test(raw) ? raw : undefined;
}

async function read<T>(a: string[], now: number): Promise<BridgedResult<T>> {
  const res = await cache.get(a.join("\u0000"), TTL_MS, now, () => caller(a));
  if (!res.ok || res.json === null) return { ok: false, data: null, error: res.error ?? UNAVAILABLE };
  if (res.json["ok"] !== true) {
    const err = res.json["error"];
    return { ok: false, data: null, error: typeof err === "string" ? err : `${UNAVAILABLE} — refused` };
  }
  return { ok: true, data: res.json as unknown as T, error: null };
}

export function readLadderDay(config: ConsoleConfig, date: string | null, now = Date.now()): Promise<BridgedResult<LadderDay>> {
  return read<LadderDay>(argv(config, "paper", date), now);
}

export function readLadderLiveDay(config: ConsoleConfig, date: string | null, now = Date.now()): Promise<BridgedResult<LadderLiveDay>> {
  return read<LadderLiveDay>(argv(config, "live", date), now);
}

/** `cli held`: every open lot now, at the bid, and the room each arm has left (`held.py`). Read only. */
function heldArgv(config: ConsoleConfig, mode: LadderDayMode): string[] {
  const out = ["-m", "cherrypick.ladder.cli", "--db", path.join(config.paths.ladderDir, "paper_trades.db"), "held"];
  if (mode === "live") out.push("--live", "--live-db", path.join(config.paths.ladderDir, "live_trades.db"));
  return out;
}

export function readLadderHeld(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderHeld>> {
  return read<LadderHeld>(heldArgv(config, "paper"), now);
}

export function readLadderLiveHeld(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderLiveHeld>> {
  return read<LadderLiveHeld>(heldArgv(config, "live"), now);
}

/** `cli arms`: each arm's rule, its levels now, what it waits for and what it has made (`arms.py`). Read only. */
export function readLadderArms(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderArms>> {
  return read<LadderArms>(ledgerArgv(config, "paper", ["arms"]), now);
}

/** `cli arms --live`: live's rule, levels and limits, beside its paper twin. Read only: nothing here arms. */
export function readLadderLiveArms(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderLiveArms>> {
  return read<LadderLiveArms>(ledgerArgv(config, "live", ["arms"]), now);
}

/** `cli decisions`: one session's log, its missed minutes and the buys each arm skipped (`decisions.py`). Read only. */
export function readLadderDecisions(config: ConsoleConfig, date: string | null, now = Date.now()): Promise<BridgedResult<LadderDecisions>> {
  return read<LadderDecisions>(ledgerArgv(config, "paper", dated("decisions", date)), now);
}

/** `cli decisions --live`: live's session, and its skipped buys, orders and alerts since its first order. Read only. */
export function readLadderLiveDecisions(
  config: ConsoleConfig,
  date: string | null,
  now = Date.now(),
): Promise<BridgedResult<LadderLiveDecisions>> {
  return read<LadderLiveDecisions>(ledgerArgv(config, "live", dated("decisions", date)), now);
}

const since = (from: string | null): string[] => (from === null ? ["performance"] : ["performance", "--since", from]);

/** `cli performance`: each arm's path to its total, its falls and what it tied up (`performance.py`). Read only. */
export function readLadderPerformance(
  config: ConsoleConfig,
  from: string | null,
  now = Date.now(),
): Promise<BridgedResult<LadderPerformance>> {
  return read<LadderPerformance>(ledgerArgv(config, "paper", since(from)), now);
}

/** `cli performance --live`: the live ledger's path as one book, beside its paper twin. Read only. */
export function readLadderLivePerformance(
  config: ConsoleConfig,
  from: string | null,
  now = Date.now(),
): Promise<BridgedResult<LadderLivePerformance>> {
  return read<LadderLivePerformance>(ledgerArgv(config, "live", since(from)), now);
}

/** `cli changes`: each arm against the one it changes a rule of, and the rules changed (`changes.py`). Read only. */
export function readLadderChanges(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderChanges>> {
  return read<LadderChanges>(ledgerArgv(config, "paper", ["changes"]), now);
}

/** `cli changes --live`: what live trades by, and what changed on its own record. Read only. */
export function readLadderLiveChanges(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderLiveChanges>> {
  return read<LadderLiveChanges>(ledgerArgv(config, "live", ["changes"]), now);
}

/** `cli costs`: what fees took from each arm, and the quote at each of the twin's fills (`costs.py`). Read only. */
export function readLadderCosts(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderCosts>> {
  return read<LadderCosts>(ledgerArgv(config, "paper", ["costs"]), now);
}

/** `cli costs --live`: live's fees by source and side, and its fills beside its paper twin's. Read only. */
export function readLadderLiveCosts(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderLiveCosts>> {
  return read<LadderLiveCosts>(ledgerArgv(config, "live", ["costs"]), now);
}

/** `cli guide`: the rule as the settings have it, and one made-up week worked by it (`guide.py`). Opens no ledger. */
export function readLadderGuide(config: ConsoleConfig, now = Date.now()): Promise<BridgedResult<LadderGuide>> {
  return read<LadderGuide>(ledgerArgv(config, "paper", ["guide"]), now);
}

const dated = (verb: string, date: string | null): string[] => (date === null ? [verb] : [verb, "--date", date]);

export interface LadderSoldAsk {
  from: string | null;
  to: string | null;
  fund: string | null;
}

/** What the sold read may be asked for, or undefined where any part is not one: nothing else reaches a process. */
export function ladderSoldAsk(q: Record<string, unknown>): LadderSoldAsk | undefined {
  const from = ladderDayDate(q["from"]);
  const to = ladderDayDate(q["to"]);
  const raw = q["fund"];
  const fund = raw === undefined || raw === "" ? null : typeof raw === "string" && /^[A-Z]{1,6}$/.test(raw) ? raw : undefined;
  return from === undefined || to === undefined || fund === undefined ? undefined : { from, to, fund };
}

/** A lot's id as the ledgers write one (`arm:FUND:date:n`), or null. */
export function ladderLotId(raw: unknown): string | null {
  return typeof raw === "string" && /^[A-Za-z0-9][\w.-]{0,39}:[A-Z]{1,6}:\d{4}-\d{2}-\d{2}:\d{1,4}$/.test(raw) ? raw : null;
}

function ledgerArgv(config: ConsoleConfig, mode: LadderDayMode, verb: string[]): string[] {
  const out = ["-m", "cherrypick.ladder.cli", "--db", path.join(config.paths.ladderDir, "paper_trades.db"), ...verb];
  if (mode === "live") out.push("--live", "--live-db", path.join(config.paths.ladderDir, "live_trades.db"));
  return out;
}

/** `cli sold`: every sold lot, and what each arm's sold and open lots come to (`sold.py`). Read only. */
export function readLadderSold(
  config: ConsoleConfig,
  mode: LadderDayMode,
  ask: LadderSoldAsk,
  now = Date.now(),
): Promise<BridgedResult<LadderSold>> {
  const verb = ["sold"];
  if (ask.from !== null) verb.push("--from", ask.from);
  if (ask.to !== null) verb.push("--to", ask.to);
  if (ask.fund !== null) verb.push("--fund", ask.fund);
  return read<LadderSold>(ledgerArgv(config, mode, verb), now);
}

/** `cli sold-lot`: the bids recorded while one sold lot was held. Read only. */
export function readLadderSoldLot(
  config: ConsoleConfig,
  mode: LadderDayMode,
  id: string,
  now = Date.now(),
): Promise<BridgedResult<LadderSoldPath>> {
  return read<LadderSoldPath>(ledgerArgv(config, mode, ["sold-lot", "--id", id]), now);
}
