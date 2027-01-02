import type { AutomationDayLeg, AutomationDayNextExit } from "./automationsDay.js";

/**
 * Everything the automations hold now (`python -m cherrypick.automations.cli open`), for the positions page. Every
 * figure is the module's. Money is whole-position dollars, signed; `net` is what a trade has made since it opened less
 * its entry fees and slippage, at the middle price, before the unknown cost of closing. A null is "none", never a zero.
 */

/** The sold strike the price is nearest to passing, or furthest past. */
export interface AutomationOpenNear {
  right: "P" | "C";
  strike: number;
  /** How far, in percent of the price; negative once past. */
  pct: number;
  past: boolean;
}

/** What can end a trade sooner than its dated rule. `at` is a move since it opened, before costs; null for none set. */
export type AutomationOpenEnd =
  { kind: "target" | "stop"; at: number | null; basis: string | null } | { kind: "other"; label: string; said: string };

export interface AutomationOpenPath {
  openMinute: number;
  /** Longer than this between two marks is a stretch with no prices. */
  gapMinutes: number;
  /** Every trading day from the entry to the last mark, one with no mark too. */
  sessions: Array<{ session: string; closeMinute: number }>;
  /** [place in `sessions`, minute, price, net]; the net is null where the mark was refused. */
  points: Array<[number, number, number | null, number | null]>;
}

export interface AutomationOpenTrade {
  positionId: string;
  automation: string;
  group: string | null;
  symbol: string;
  entrySession: string;
  entryTime: string | null;
  entrySpot: number | null;
  /** It started as a roll: its entry is the long it kept, at its price then, and the new short. */
  rolled: boolean;
  expiration: string;
  quantity: number;
  legs: AutomationDayLeg[];
  entryValue: number;
  /** Costs, as positive figures. */
  entryFees: number;
  entrySlippage: number;
  maxLoss: number | null;
  /** Its last usable mark, whatever session it is from; `older` when it is well behind the newest of them all. */
  mark: { session: string; time: string | null; value: number; older: boolean } | null;
  since: number | null;
  net: number | null;
  best: number | null;
  worst: number | null;
  near: AutomationOpenNear | null;
  /** `overdue`: its time has passed and it is still open. */
  nextExit: AutomationDayNextExit & { overdue: boolean };
  /** A close was asked for by hand and has not filled. */
  closing: boolean;
  ends: AutomationOpenEnd[];
  path: AutomationOpenPath;
}

/** A set of open trades: `net` is over the priced ones, `maxLoss` over all of them. */
export interface AutomationOpenShare {
  open: number;
  unpriced: number;
  maxLoss: number | null;
  net: number | null;
}

export interface AutomationOpenTotal extends AutomationOpenShare {
  rolled: number;
  /** Trades whose price has passed a strike they sold. */
  past: number;
  /** Over the priced trades only, so the rows add up. */
  entryValue: number | null;
  worth: number | null;
  since: number | null;
  entryFees: number | null;
  entrySlippage: number | null;
}

export interface AutomationsOpen {
  ok: boolean;
  error: string | null;
  /** No ledger on this machine yet. */
  absent: boolean;
  today: string;
  /** The newest mark, and how many trades are on a price well behind it. */
  priced: { session: string; time: string | null; older: number } | null;
  /** Soonest to end first. */
  trades: AutomationOpenTrade[];
  /** One price for each symbol, the newest. */
  prices: Record<string, { spot: number; session: string; time: string | null }>;
  total: AutomationOpenTotal;
  /** Most to lose first. */
  byAutomation: Array<AutomationOpenShare & { name: string; maxOpen: number | null }>;
  byDay: Array<AutomationOpenShare & { session: string; hows: AutomationDayNextExit["how"][]; automations: string[] }>;
  /** What its dated rules end or roll in the week that trades next. */
  week: AutomationOpenShare & { next: boolean; hows: AutomationDayNextExit["how"][] };
  /** Past their expiry's close and waiting to settle: in no figure above. */
  expired: Array<{ automation: string; symbol: string; expiration: string }>;
}
