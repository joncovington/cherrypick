import type { EarningsClock, EarningsHeld, EarningsHeldTrade } from "./earningsToday.js";
import type { EarningsTradeRow } from "./modules.js";

/**
 * Earnings' positions tab (`GET /api/earnings/positions`): what is held now, at the loop's own last usable
 * price. Sums are the strategies' own trades; a set-apart copy is listed beside its original and is in none.
 */
export interface EarningsPositions {
  today: string;
  /** Null: the calendar is unread. */
  tradingDay: boolean | null;
  halfDay: boolean;
  /** Every name and strategy held, whatever is picked. */
  options: { names: string[]; strategies: string[] };
  held: EarningsHeld & {
    /** entry + closeNow; null where either is. */
    gross: number | null;
    /** Exits decided and not yet taken. */
    blocked: number;
    /** The first time a clock rule would close one of them. */
    firstEnd: { day: string; time: string } | null;
  };
  byName: EarningsRiskRow[];
  byExpiry: Array<EarningsRiskRow & { capped: boolean }>;
  events: EarningsHeldEvent[];
  calendar: EarningsDatedEnd[];
  copies: EarningsCopy[];
  /** What closed last and what comes next, read only while nothing is held. */
  idle: { day: string | null; rows: EarningsTradeRow[]; nextEntry: string | null } | null;
  clock: EarningsClock;
}

export interface EarningsRiskRow {
  /** The name, or the expiration date. */
  key: string;
  trades: number;
  /** Added trade by trade; null where one did not record it. */
  atRisk: number | null;
  net: number | null;
}

/** One report's open trades, over one price scale. */
export interface EarningsHeldEvent {
  symbol: string;
  entered: string | null;
  priceEntry: number | null;
  priceNow: number | null;
  movedPct: number | null;
  /** Percent either way; null where never saved. */
  expectedPct: number | null;
  scale: { lo: number; hi: number } | null;
  trades: EarningsPosition[];
}

export interface EarningsLegAt {
  action: "buy" | "sell";
  contracts: number;
  kind: "call" | "put";
  strike: number;
}

/** What the loop's last pass did: `held` decided to close and could not. */
export interface EarningsLoopSays {
  state: "holding" | "held" | "entry" | "unpriced" | "unchecked";
  reason: string | null;
  gate: string | null;
  /** Minutes wide quotes have held it, and the minutes they may; null for any other gate. */
  waited: { minutes: number; of: number } | null;
}

export interface EarningsPosition extends EarningsHeldTrade {
  /** entryCash + closeNow. */
  gross: number | null;
  /** Entering's cost less its slippage; the whole of it where the split was never recorded. */
  entryFees: number | null;
  legs: EarningsLegAt[];
  /** The sold strike nearest the price: percent of the price away, negative once past it. */
  nearest: { kind: "call" | "put" | "middle"; awayPct: number; above: boolean } | null;
  loop: EarningsLoopSays;
}

/** A close the clock would make, if no price rule acts first. */
export interface EarningsDatedEnd {
  day: string;
  /** "HH:MM" ET. */
  time: string;
  kind: "patience" | "sessions" | "pin" | "expiry";
  trades: Array<{ orderId: string; symbol: string; strategy: string }>;
}

export interface EarningsCopy {
  orderId: string;
  arm: string;
  symbol: string;
  strategy: string;
  loop: EarningsLoopSays;
  entered: string | null;
  sessionsHeld: number | null;
  sessionCap: number | null;
  markedAt: string | null;
  /** The breakeven rule has been switched on by a good enough price; null for any other copy, or where unknown. */
  armed: boolean | null;
  net: number | null;
  /** The strategy's own trade on the same report; null where there is none. */
  original: { net: number | null; closedAt: string | null } | null;
}

/** One open trade opened up (`GET /api/earnings/position/:id`). */
export interface EarningsPositionDetail {
  orderId: string;
  /** Every session since entry, to its close ("HH:MM" ET). The first is the entry session. */
  sessions: Array<{ day: string; close: string }>;
  enteredAt: string | null;
  priceEntry: number | null;
  /** Each saved price: the share price, and the trade's net after its entry costs. */
  path: Array<{ day: string; time: string; spot: number | null; net: number }>;
  /** After entry costs, over every saved price, those before exits start included. */
  best: { day: string; time: string; net: number } | null;
  worst: { day: string; time: string; net: number } | null;
  /** The net of entry costs at the strategy's target and stop. */
  target: number | null;
  stop: number | null;
  /** The net at entry: what entering cost. */
  start: number | null;
  sold: Array<{ kind: "call" | "put"; strike: number }>;
  /** Each leg's cash at its middle price. `difference` is what the entry was off them: the order is priced on one
   *  read of the quotes and the legs saved from the next, then rounded. Together they add up to the entry. */
  legs: Array<EarningsLegAt & { cash: number | null }>;
  difference: number | null;
  /** `owed`: its time has come, and no pass since could act on it. */
  firstCheck: { day: string; time: string; state: "ahead" | "owed" | "done" } | null;
  ends: {
    sessions: { cap: number; day: string | null } | null;
    pin: { day: string; time: string; dollars: number } | null;
    expiry: { day: string; time: string } | null;
  };
  assignment: boolean;
  /** Each stretch of the same decision, newest first. */
  log: Array<{ day: string; time: string; loop: EarningsLoopSays }>;
}
