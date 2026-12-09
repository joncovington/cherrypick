import type {
  LadderArmRule,
  LadderArmSummary,
  LadderEquity,
  LadderEquityPoint,
  LadderFund,
  LadderLiveSummary,
  LadderLotMark,
  LadderMarkSource,
  LadderStatus,
  LadderSummary,
} from "@console/shared";
import { spawnModuleCliAsync } from "./moduleCli.js";
import { AsyncMemo } from "./asyncMemo.js";

/**
 * The three ladder answers this package must not compute for itself, asked of the module's own
 * read-only CLI (`python -m cherrypick.ladder.cli`):
 *
 * - `status`: each fund's previous close and each arm's next buy level. Which close is the reference
 *   and how a chain anchors on its last lot are the module's `rules.py`; a copy here would drift.
 * - `summary`: each arm's lots, realised net, open lots at the bid and the group's 18-day counts.
 * - `equity`: each arm by session, realised and marked at the session's last bid. The mark is the
 *   net a sale at that bid would book, by the module's own `rules.money`, so the fees are its too.
 *
 * `readers/ladder.ts` reads the ledger directly for the lots. Each failure folds to
 * `{ ok: false, error }`, so the page says the module's read is unavailable instead of drawing an
 * empty table that looks like "nothing yet".
 */

const UNAVAILABLE = "ladder read unavailable — is cherrypick-ladder installed?";

type Json = Record<string, unknown>;

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const str = (v: unknown): string | null => (typeof v === "string" && v !== "" ? v : null);
const obj = (v: unknown): Json => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Json) : {});
const strings = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

export function normaliseStatus(j: Json): Omit<LadderStatus, "ok" | "error"> {
  const arms: Record<string, LadderArmRule> = {};
  for (const [name, a] of Object.entries(obj(j["arms"]))) {
    arms[name] = { entry: str(obj(a)["entry"]) ?? "", target: str(obj(a)["target"]) ?? "" };
  }
  const funds: Record<string, LadderFund> = {};
  for (const [symbol, f] of Object.entries(obj(j["funds"]))) {
    const raw = obj(f);
    funds[symbol] = {
      bid: num(raw["bid"]),
      ask: num(raw["ask"]),
      refClose: num(raw["ref_close"]),
      nextBuy: Object.fromEntries(Object.entries(obj(raw["next_buy"])).map(([arm, v]) => [arm, num(v)])),
    };
  }
  return {
    date: str(j["date"]),
    hours: str(j["hours"]),
    inHours: typeof j["in_hours"] === "boolean" ? j["in_hours"] : null,
    arms,
    funds,
  };
}

function armSummary(a: Json): LadderArmSummary {
  return {
    lots: num(a["lots"]) ?? 0,
    closed: num(a["closed"]) ?? 0,
    open: num(a["open"]) ?? 0,
    netPnl: num(a["net_pnl"]) ?? 0,
    grossPnl: num(a["gross_pnl"]) ?? 0,
    fees: num(a["fees"]) ?? 0,
    unrealisedAtBid: num(a["unrealised_at_bid"]) ?? 0,
    soldWithin18d: num(a["sold_within_18d"]) ?? 0,
    inHospital: num(a["in_hospital"]) ?? 0,
    medianHoldDays: num(a["median_hold_days"]),
    longestClosedHoldDays: num(a["longest_closed_hold_days"]),
    oldestOpenDays: num(a["oldest_open_days"]),
    symbols: strings(a["symbols"]),
  };
}

/** `open_lots` by position id. A mark without `source` (an older module) reads as `session`; no bid, no source. */
function lotMarks(j: Json): Record<string, LadderLotMark> {
  return Object.fromEntries(
    (Array.isArray(j["open_lots"]) ? j["open_lots"] : []).flatMap((raw) => {
      const l = obj(raw);
      const id = str(l["position_id"]);
      const bid = num(l["bid"]);
      const source: LadderMarkSource | null = bid === null ? null : l["source"] === "overnight" ? "overnight" : "session";
      return id === null
        ? []
        : [
            [
              id,
              {
                symbol: str(l["symbol"]),
                bid,
                at: str(l["at"]),
                source,
                valueAtBid: num(l["value_at_bid"]),
                changeAtBid: num(l["change_at_bid"]),
              },
            ],
          ];
    }),
  );
}

export function normaliseSummary(j: Json): Omit<LadderSummary, "ok" | "error"> {
  return {
    arms: Object.fromEntries(Object.entries(obj(j["arms"])).map(([arm, a]) => [arm, armSummary(obj(a))])),
    openLots: lotMarks(j),
  };
}

function equityPoint(p: Json): LadderEquityPoint {
  const session = str(p["session"]);
  if (session === null) throw new Error("an equity point without a session");
  return {
    session,
    realised: num(p["realized"]) ?? 0,
    unrealised: num(p["unrealized"]),
    marked: num(p["marked"]),
    openLots: num(p["open_lots"]) ?? 0,
    openCost: num(p["open_cost"]) ?? 0,
    unmarked: num(p["unmarked"]) ?? 0,
  };
}

export function normaliseEquity(j: Json): Omit<LadderEquity, "ok" | "error"> {
  return {
    arms: Object.fromEntries(
      Object.entries(obj(j["arms"])).map(([arm, pts]) => [arm, (Array.isArray(pts) ? pts : []).map((p) => equityPoint(obj(p)))]),
    ),
  };
}

type Verb = "status" | "summary" | "equity";
type Caller = (dbPath: string, verb: Verb, extra?: string[]) => Promise<{ ok: boolean; json: Json | null; error: string | null }>;

const realCaller: Caller = (dbPath, verb, extra = []) =>
  spawnModuleCliAsync(["-m", "cherrypick.ladder.cli", "--db", dbPath, verb, ...extra], UNAVAILABLE);

let caller: Caller = realCaller;

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setLadderCaller(fn?: Caller): void {
  caller = fn ?? realCaller;
}

async function ask<T extends { ok: boolean; error: string | null }>(
  dbPath: string,
  verb: Verb,
  shape: (j: Json) => Omit<T, "ok" | "error">,
  failed: Omit<T, "ok" | "error">,
): Promise<T> {
  const res = await caller(dbPath, verb);
  if (!res.ok || res.json === null) return { ok: false, error: res.error, ...failed } as T;
  try {
    return { ok: true, error: null, ...shape(res.json) } as T;
  } catch (err) {
    return { ok: false, error: `${UNAVAILABLE} — ${(err as Error).message}`, ...failed } as T;
  }
}

export function readLadderStatus(dbPath: string): Promise<LadderStatus> {
  return ask<LadderStatus>(dbPath, "status", normaliseStatus, { date: null, hours: null, inHours: null, arms: {}, funds: {} });
}

export function readLadderSummary(dbPath: string): Promise<LadderSummary> {
  return ask<LadderSummary>(dbPath, "summary", normaliseSummary, { arms: {}, openLots: {} });
}

export function readLadderEquity(dbPath: string): Promise<LadderEquity> {
  return ask<LadderEquity>(dbPath, "equity", normaliseEquity, { arms: {} });
}

/** `equity --live`: the live ledger's book by session, its open lots marked at paper's session bids (the
 *  live loop stores none). A refusal the module prints (`ok: false`, no live ledger) is passed on. */
export async function readLadderLiveEquity(paperDb: string, liveDb: string): Promise<LadderEquity> {
  const res = await caller(paperDb, "equity", ["--live", "--live-db", liveDb]);
  if (!res.ok || res.json === null) return { ok: false, error: res.error, arms: {} };
  if (res.json["ok"] === false) return { ok: false, error: str(res.json["error"]) ?? UNAVAILABLE, arms: {} };
  try {
    return { ok: true, error: null, ...normaliseEquity(res.json) };
  } catch (err) {
    return { ok: false, error: `${UNAVAILABLE} — ${(err as Error).message}`, arms: {} };
  }
}

/** `summary --live`: the live ledger's arms, marked at paper's latest recorded bid, or off-session at the
 *  fund's overnight bid when fresher (`source`). A null mark stays null. */
export function normaliseLiveSummary(j: Json): Omit<LadderLiveSummary, "ok" | "error"> {
  return {
    liveArm: str(j["live_arm"]),
    arms: Object.fromEntries(
      Object.entries(obj(j["arms"])).map(([arm, raw]) => {
        const a = obj(raw);
        return [arm, { ...armSummary(a), unrealisedAtBid: num(a["unrealised_at_bid"]), unmarked: num(a["unmarked"]) ?? 0 }];
      }),
    ),
    openLots: lotMarks(j),
  };
}

// Live › today polls every few seconds; the marks move once a minute, with the paper loop's tick.
const MARKS_TTL_MS = 20_000;
const marksMemo = new AsyncMemo<LadderLiveSummary>();

/** `readLadderLiveSummary`, memoised for a page that polls (Live › today's ladder mark). */
export function readLadderLiveMarks(paperDb: string, liveDb: string, now = Date.now()): Promise<LadderLiveSummary> {
  return marksMemo.get(`${paperDb}|${liveDb}`, MARKS_TTL_MS, now, () => readLadderLiveSummary(paperDb, liveDb));
}

/** Drop the memoised marks. Tests only. */
export function resetLadderLiveMarksCache(): void {
  marksMemo.clear();
}

/** The live ledger's summary, over the paper ledger for its marks (both read only, by the module). A
 *  refusal the module prints (`ok: false`, no live ledger) is passed on with its reason. */
export async function readLadderLiveSummary(paperDb: string, liveDb: string): Promise<LadderLiveSummary> {
  const empty = { liveArm: null, arms: {}, openLots: {} };
  const res = await caller(paperDb, "summary", ["--live", "--live-db", liveDb]);
  if (!res.ok || res.json === null) return { ok: false, error: res.error, ...empty };
  if (res.json["ok"] === false) return { ok: false, error: str(res.json["error"]) ?? UNAVAILABLE, ...empty };
  try {
    return { ok: true, error: null, ...normaliseLiveSummary(res.json) };
  } catch (err) {
    return { ok: false, error: `${UNAVAILABLE} — ${(err as Error).message}`, ...empty };
  }
}
