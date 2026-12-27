import type { EarningsSetApartGroup } from "../setApart.js";
import type { EarningsTradeRow } from "./modules.js";

/**
 * Earnings' today tab in one read (`GET /api/earnings/today`): one window and one era behind every card.
 * Every pooled figure is the strategy arms' alone; a set-apart arm has a line of its own and is in no sum.
 * Money is the suite's layout: whole-position dollars, signed cash flow, each cost a positive figure.
 */
export interface EarningsToday {
  /** The ET date the reading was made on, and whether the market opens on it (null: calendar unread). */
  today: string;
  tradingDay: boolean | null;
  halfDay: boolean;
  nextSession: string | null;
  window: { from: string | null; to: string | null; label: string };
  /** The day read, and the days a step or the picker can go to: those with a close, and today; newest first. */
  day: string;
  prev: string | null;
  next: string | null;
  sessions: string[];
  /** Whether the window holds today: what is open and what comes next are said only then. */
  current: boolean;
  money: EarningsWindowMoney;
  /** The newest session with a close before the window, where the window has none. */
  lastClose: string | null;
  moves: EarningsMove[];
  arms: EarningsArmDay[];
  open: EarningsHeld | null;
  /** The first rows, how many there are, and how many ended for each reason (null: never recorded). */
  closed: { rows: EarningsTradeRow[]; total: number; reasons: Array<{ reason: string | null; trades: number }> };
  clock: EarningsClock | null;
  tonight: EarningsTonight | null;
  era: EarningsEra;
}

/** The window's closes. A cost whose split is missing on any row is null, and its amount is in `fees`. */
export interface EarningsWindowMoney {
  trades: number;
  wins: number;
  /** Null where a row has no recorded entry price. */
  entry: number | null;
  exit: number | null;
  gross: number;
  fees: number;
  settlement: number | null;
  slippage: number | null;
  net: number;
  /** Gross less net: every cost together. */
  costs: number;
  best: number | null;
  worst: number | null;
  /** The summed most-it-can-lose; null where any trade did not record it. */
  atRisk: number | null;
}

/** One report: a name and the session its trades were entered. */
export interface EarningsMove {
  symbol: string;
  entered: string;
  /** Percent of the price at entry, up or down; null where never saved. */
  expectedPct: number | null;
  /** Percent from the price at entry to the first price of the next session; null where either is missing. */
  movedPct: number | null;
  /** Net of the window's closes on it; null where none closed in it. */
  net: number | null;
  /** How many of its trades are still open. */
  open: number;
}

export interface EarningsArmDay {
  arm: string;
  group: EarningsSetApartGroup | null;
  closed: number;
  /** Held now; null for a window that does not hold today, where it was not read. */
  open: number | null;
  net: number;
}

export interface EarningsHeldTrade {
  orderId: string;
  symbol: string;
  strategy: string;
  entered: string | null;
  /** Sessions held, as the module counts them: 0 on the entry day, 1 from the day after. Null: calendar unread. */
  sessionsHeld: number | null;
  /** The sessions a winner may be carried, for the strategies the cap binds. */
  sessionCap: number | null;
  expiration: string | null;
  entryCash: number | null;
  /** The cash of closing at the last usable price, signed. */
  closeNow: number | null;
  entryCost: number | null;
  /** The part of `entryCost` that is slippage; null where never recorded. */
  entrySlippage: number | null;
  /** entryCash + closeNow − entryCost: before what closing would cost. */
  net: number | null;
  markedAt: string | null;
  /** Gross dollars at which the strategy closes it; null where its settings give none. */
  stop: number | null;
  target: number | null;
  maxLoss: number | null;
  /** What the loop's last check decided and what held it back; null where it is simply holding. */
  waiting: { reason: string; gate: string } | null;
}

export interface EarningsHeld {
  trades: EarningsHeldTrade[];
  names: number;
  /** Sums over every held trade; null where any is missing. */
  entry: number | null;
  closeNow: number | null;
  /** Entering's fees and its slippage. Where the split was never recorded, slippage is null and inside the fees. */
  entryFees: number | null;
  entrySlippage: number | null;
  net: number | null;
  atRisk: number | null;
  /** How many could not be priced, and the oldest price behind the sums. */
  unmarked: number;
  oldestMark: string | null;
  nextExpiry: { date: string; trades: number; closeBy: string } | null;
  loopAt: string | null;
}

/** The day's times, "HH:MM" ET. */
export interface EarningsClock {
  now: string;
  exits: string;
  expiryClose: string;
  /** Null on a half day: nothing is entered. */
  scan: string | null;
  lastEntry: string | null;
  close: string;
}

export type EarningsReportTime = "after" | "before" | "unknown";

export interface EarningsTonight {
  /** The session its names would be entered on: today, or the next one where today has none. */
  entryDay: string;
  /** The morning check's names that report between that day's close and the next open. */
  names: Array<{
    symbol: string;
    when: EarningsReportTime;
    date: string;
    expectedPct: number | null;
    ivRv: number | null;
    tier: "recommended" | "near_miss" | "fail" | "unknown";
    reasons: string[];
  }>;
  checkedAt: string | null;
  checking: { done: number; total: number } | null;
  /** The afternoon scan is running: it has begun its log and not finished. */
  scanning: boolean;
  /** The afternoon scan, once finished. */
  scan: { names: number; entered: string[]; reasons: Array<{ reason: string; names: number }> } | null;
}

export interface EarningsEra {
  /** The first entry session of the era; null: all history. */
  from: string | null;
  net: number;
  trades: number;
  /** The net over the trades; null where none closed. */
  perTrade: number | null;
  wins: number;
  sessions: number;
  strategies: number;
  retired: number;
  /** Every week from the first close to the last, a week with none at 0; `week` is its Monday. */
  weeks: Array<{ week: string; net: number; trades: number }>;
  /** The ended trials together, for the one line that names them; each is in `apart` too. */
  trials: { arms: number; net: number };
  apart: Array<{ arm: string; group: EarningsSetApartGroup; trades: number; net: number }>;
}
