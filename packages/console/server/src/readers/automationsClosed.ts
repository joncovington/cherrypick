/**
 * The automations' history tab (`GET /api/automations/closed`): every closed trade of a range, narrowed to one
 * automation, symbol or ending, and what they add up to. The money is each ledger row's own; this file only adds rows.
 * One trade opened (`GET /api/automations/trade`) is the module's read (`cli trade`, `closedread.py`).
 */
import {
  modelledCounts,
  type AutomationClosedDay,
  type AutomationClosedRow,
  type AutomationsClosed,
  type AutomationsHistoryRow,
  type AutomationTally,
  type AutomationTrade,
  type AutomationTradeRef,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { AsyncMemo, keepGood } from "../services/asyncMemo.js";
import { spawnModuleCliAsync, type SpawnedJson } from "../services/moduleCli.js";
import { closedStructures } from "./automations.js";
import { camelize } from "./automationsDay.js";
import { inRange, type DateRange } from "./dateRange.js";
import { str } from "./db.js";
import { etParts, nextSession, plusDays, r2, type Calendar } from "./earningsCommon.js";

/** The endings the card names; the rest are one line. */
const ENDINGS = 6;
/** Trades the list opens with, and the most it gives. */
const SHOW = 8;
const MAX_SHOW = 5000;

export interface AutomationsClosedQuery {
  range: DateRange;
  automation: string | null;
  symbol: string | null;
  /** A stored exit reason; "" is a trade that recorded none. */
  ending: string | null;
  /** Show whole days until there are this many trades. */
  show?: number | undefined;
  /** A trade the list must reach, whatever `show` says. */
  at: string | null;
}

/** The day a closed trade counts on, as `closedread.closed_on` has it: the session it ended, but for a settled one
 *  the day its settlement was booked. */
export function closedOnOf(r: Pick<AutomationsHistoryRow, "exitReason" | "exitSession" | "bookedOn">): string | null {
  return r.exitReason === "settlement" ? (r.bookedOn ?? r.exitSession) : (r.exitSession ?? r.bookedOn);
}

const tally = (rows: ReadonlyArray<{ net: number }>): AutomationTally => ({
  trades: rows.length,
  net: r2(rows.reduce((n, r) => n + r.net, 0)),
});

/** A column's sum; null when any row never recorded it, for a sum without that row would be a smaller cost. */
function whole(rows: readonly AutomationClosedRow[], of: (r: AutomationClosedRow) => number | null): number | null {
  let n = 0;
  for (const r of rows) {
    const v = of(r);
    if (v === null) return null;
    n += v;
  }
  return r2(n);
}

function groupBy<T>(rows: readonly T[], key: (t: T) => string): Map<string, T[]> {
  const out = new Map<string, T[]>();
  for (const r of rows) {
    const k = key(r);
    const got = out.get(k);
    if (got === undefined) out.set(k, [r]);
    else got.push(r);
  }
  return out;
}

const refOf = (r: AutomationClosedRow | undefined): AutomationTradeRef | null =>
  r === undefined ? null : { positionId: r.positionId, automation: r.arm, closedOn: r.closedOn, net: r.net };

const sorted = (values: Iterable<string>) => [...new Set(values)].sort();

/** The days with a close, and between them the trading days without one. */
function everyDay(closed: AutomationClosedDay[], cal: Calendar): { days: AutomationClosedDay[]; tradingDays: number | null } {
  const last = closed.at(-1)?.day;
  if (last === undefined || !cal.available) return { days: closed, tradingDays: null };
  const by = new Map(closed.map((d) => [d.day, d]));
  const trading = new Set<string>();
  // From the day before the first close, so that one is asked of the calendar too.
  for (let d = nextSession(plusDays(closed[0]!.day, -1), cal); d <= last; d = nextSession(d, cal)) trading.add(d);
  const days = sorted([...trading, ...by.keys()]).map((day) => by.get(day) ?? { day, trades: 0, net: 0 });
  return { days, tradingDays: closed.every((d) => trading.has(d.day)) ? trading.size : null };
}

export function readAutomationsClosed(
  config: ConsoleConfig,
  q: AutomationsClosedQuery,
  cal: Calendar,
  nowMs: number = Date.now(),
): AutomationsClosed {
  const read = closedStructures(config);
  const all = (read ?? []).flatMap(({ row, raw }): Array<AutomationsHistoryRow & { closedOn: string; closedAt: string | null }> => {
    const day = closedOnOf(row);
    // A row with no day at all is in no range; the ledger has never written one.
    return day === null ? [] : [{ ...row, closedOn: day, closedAt: row.exitReason === "settlement" ? null : clock(raw["exit_minute"]) }];
  });
  const inScope = all.filter((r) => inRange(r.closedOn, q.range));
  const asked = inScope.filter(
    (r) =>
      (q.automation === null || r.arm === q.automation) &&
      (q.symbol === null || r.symbol === q.symbol) &&
      (q.ending === null || (r.exitReason ?? "") === q.ending),
  );
  const here = asked.flatMap((r): AutomationClosedRow[] => (r.netPnl === null ? [] : [{ ...r, net: r.netPnl }]));

  const byNet = [...here].sort((a, b) => b.net - a.net || a.positionId.localeCompare(b.positionId));
  const endings = [...groupBy(here, (r) => r.exitReason ?? "").entries()]
    .map(([ending, rows]) => ({ ending: ending === "" ? null : ending, ...tally(rows), rows }))
    .sort((a, b) => b.trades - a.trades || (a.ending ?? "").localeCompare(b.ending ?? ""));
  // One ending more than fits is shown rather than called "1 other".
  const named = endings.length <= ENDINGS + 1 ? endings.length : ENDINGS;
  const rest = endings.slice(named);

  const perDay = [...groupBy(here, (r) => r.closedOn).entries()]
    .map(([day, rows]) => ({ day, ...tally(rows), rows }))
    .sort((a, b) => b.day.localeCompare(a.day));
  const closed = perDay.map(({ rows: _, ...d }) => d).reverse();
  const best = [...closed].sort((a, b) => b.net - a.net || a.day.localeCompare(b.day));

  const show = Math.max(1, Math.min(MAX_SHOW, q.show ?? SHOW));
  const reach = q.at === null ? -1 : perDay.findIndex((d) => d.rows.some((r) => r.positionId === q.at));
  const list: typeof perDay = [];
  let shown = 0;
  for (const [i, d] of perDay.entries()) {
    if (shown >= show && i > reach) break;
    list.push({ ...d, rows: [...d.rows].sort(latestFirst) });
    shown += d.trades;
  }

  const floored = here.filter((r) => r.modelled.includes("floor_settled"));
  return {
    dbPresent: read !== null,
    today: etParts(nowMs).date,
    options: {
      automations: sorted(inScope.map((r) => r.arm)),
      symbols: sorted(inScope.map((r) => r.symbol)),
      endings: sorted(inScope.map((r) => r.exitReason ?? "")),
    },
    money: {
      ...tally(here),
      entry: whole(here, (r) => r.entryCash),
      exit: whole(here, (r) => r.exitCash),
      gross: whole(here, (r) => r.grossPnl),
      fees: whole(here, (r) => r.fees),
      settlement: whole(here, (r) => r.settlementFees),
      slippage: whole(here, (r) => r.slippage),
    },
    won: tally(here.filter((r) => r.net > 0)),
    lost: tally(here.filter((r) => r.net <= 0)),
    modelled: modelledCounts(here.map((r) => r.modelled)),
    netWithoutFloor: floored.length === here.length ? null : tally(here.filter((r) => !floored.includes(r))).net,
    noNet: asked.length - here.length,
    perTrade: here.length === 0 ? null : r2(tally(here).net / here.length),
    best: refOf(byNet[0]),
    worst: refOf(byNet.at(-1)),
    endings: endings.slice(0, named).map(({ rows: _, ...e }) => e),
    otherEndings: rest.length === 0 ? null : { endings: rest.length, ...tally(rest.flatMap((e) => e.rows)) },
    ...everyDay(closed, cal),
    bestDay: best[0] ?? null,
    worstDay: best.at(-1) ?? null,
    list: { days: list, trades: shown },
  };
}

/** Minutes after midnight as HH:MM. */
function clock(minute: unknown): string | null {
  if (typeof minute !== "number") return null;
  return `${String(Math.floor(minute / 60)).padStart(2, "0")}:${String(minute % 60).padStart(2, "0")}`;
}

/** Inside a day: the last to close first, the settled ones (booked before the open) after them. */
const latestFirst = (a: AutomationClosedRow, b: AutomationClosedRow) =>
  (b.closedAt ?? "").localeCompare(a.closedAt ?? "") || a.arm.localeCompare(b.arm) || a.positionId.localeCompare(b.positionId);

/* --- one trade opened ----------------------------------------------------------------------- */

const UNAVAILABLE = "the trade could not be read — the automations package must be installed (pip install -e packages/automations)";
const TTL_MS = 60_000;

type Caller = (id: string) => SpawnedJson | Promise<SpawnedJson>;
const spawnCli: Caller = (id) => spawnModuleCliAsync(["-m", "cherrypick.automations.cli", "trade", "--id", id], UNAVAILABLE);
let caller: Caller = spawnCli;
const memo = new AsyncMemo<SpawnedJson>();

/** Swap the subprocess out in tests. Pass nothing to restore the real one. */
export function setAutomationTradeCaller(fn?: Caller): void {
  caller = fn ?? spawnCli;
  memo.clear();
}

/** An id the ledger could hold, and nothing a command line could read as an option. */
export const automationTradeId = (v: unknown): string | null =>
  typeof v === "string" && /^[A-Za-z0-9][A-Za-z0-9:_.-]{0,119}$/.test(v) ? v : null;

function noTrade(error: string | null): AutomationTrade {
  return {
    ok: error === null,
    error,
    found: false,
    positionId: "",
    automation: "",
    symbol: "",
    rolled: false,
    expiration: "",
    quantity: 1,
    legs: [],
    entryPrice: null,
    exitPrice: null,
    maxLoss: null,
    sessionsHeld: 0,
    priced: false,
    best: null,
    worst: null,
    path: { openMinute: 570, gapMinutes: 45, sessions: [], points: [] },
    chain: [],
    together: null,
  };
}

export async function readAutomationTrade(id: string, now: number = Date.now()): Promise<AutomationTrade> {
  const res = await keepGood(memo, id, TTL_MS, now, () => caller(id));
  if (!res.ok || res.json === null) return noTrade(res.ok ? "the trade read gave nothing" : res.error);
  if (res.json["ok"] !== true) return noTrade(str(res.json["error"]) ?? "the trade read failed");
  if (res.json["found"] !== true) return noTrade(null);
  return { ...noTrade(null), ...(camelize(res.json) as Partial<AutomationTrade>), ok: true, error: null, found: true };
}
