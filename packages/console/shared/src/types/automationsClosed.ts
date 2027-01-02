import type { ModelledCounts } from "../modelled.js";
import type { AutomationsHistoryRow } from "./automations.js";
import type { AutomationDayLeg } from "./automationsDay.js";
import type { AutomationOpenPath } from "./automationsOpen.js";

/**
 * The automations' history tab: every closed trade of a range, narrowed to an automation, a symbol or an ending, and
 * what they add up to (`GET /api/automations/closed`); and one of them opened (`GET /api/automations/trade`, the
 * module's `cli trade`). Money is the ledger's own, whole-position dollars, signed; costs are positive figures.
 */

/** Trades and their net. */
export interface AutomationTally {
  trades: number;
  net: number;
}

export interface AutomationClosedRow extends AutomationsHistoryRow {
  /** The day it counts on: the session it ended, or the day a settlement was booked. */
  closedOn: string;
  /** When it closed, HH:MM New York; null for a settled one. */
  closedAt: string | null;
  net: number;
}

export interface AutomationTradeRef {
  positionId: string;
  automation: string;
  closedOn: string;
  net: number;
}

export interface AutomationClosedDay extends AutomationTally {
  day: string;
}

export interface AutomationsClosed {
  dbPresent: boolean;
  today: string;
  /** What the range holds to narrow by, whatever is picked. An ending of "" recorded none. */
  options: { automations: string[]; symbols: string[]; endings: string[] };
  /** The rows add up: entry + exit = gross; gross - fees - settlement - slippage = net. */
  money: AutomationTally & {
    entry: number | null;
    exit: number | null;
    gross: number | null;
    fees: number | null;
    settlement: number | null;
    slippage: number | null;
  };
  won: AutomationTally;
  lost: AutomationTally;
  /** How many closes were modelled rather than measured, by kind, and the net without the ones at a floor. */
  modelled: ModelledCounts;
  netWithoutFloor: number | null;
  /** Closed trades with no net recorded: in no figure here. */
  noNet: number;
  perTrade: number | null;
  best: AutomationTradeRef | null;
  worst: AutomationTradeRef | null;
  /** The most trades first; the ones past those named are `otherEndings`. */
  endings: Array<AutomationTally & { ending: string | null }>;
  otherEndings: (AutomationTally & { endings: number }) | null;
  /** Oldest first, with the trading days on which nothing closed (`trades` 0) between the first and the last. */
  days: AutomationClosedDay[];
  /** The trading days from the first close to the last; null with no calendar, or a close on a day that did not trade. */
  tradingDays: number | null;
  bestDay: AutomationClosedDay | null;
  worstDay: AutomationClosedDay | null;
  /** Newest day first, whole days only, so a day's count and net are its rows'. */
  list: { days: Array<AutomationClosedDay & { rows: AutomationClosedRow[] }>; trades: number };
}

/** One cycle of a long that was rolled. `closedOn` and `net` are null for the one still open. */
export interface AutomationCycle {
  positionId: string;
  from: string;
  closedOn: string | null;
  net: number | null;
}

/** One closed trade as it went. Every figure is the module's. */
export interface AutomationTrade {
  ok: boolean;
  error: string | null;
  found: boolean;
  positionId: string;
  automation: string;
  symbol: string;
  /** It started as a roll: its entry is the long it kept, at its price then, and the new short. */
  rolled: boolean;
  expiration: string;
  quantity: number;
  legs: AutomationDayLeg[];
  /** A share, signed as cash, at the middle price. */
  entryPrice: number | null;
  exitPrice: number | null;
  maxLoss: number | null;
  sessionsHeld: number;
  /** Was any price recorded while it was open? */
  priced: boolean;
  /** Over the recorded prices and how it ended. */
  best: number | null;
  worst: number | null;
  /** Its last point is the close, at the booked net. */
  path: AutomationOpenPath;
  /** Every cycle of the same long, oldest first; itself alone when it never rolled. */
  chain: AutomationCycle[];
  /** The net of the cycles that have ended. */
  together: number | null;
}
