/** MEIC's exits tab: how each arm's condors ended over a window, and what its stops paid against holding. */
import type { MeicSetApartGroup } from "../meicArms.js";
import type { MeicEnding } from "./modules.js";
import type { TradingMode } from "./status.js";

export interface MeicExitArm {
  arm: string;
  /** Set apart from every pooled figure, or null for an arm of its own. */
  group: MeicSetApartGroup | null;
  /** Condors closed. */
  condors: number;
  endings: Array<{ ending: MeicEnding; trades: number }>;
  /** After every cost; null while one of them has no fees recorded. */
  net: number | null;
}

/** One stopped side. Money is whole-position signed cash, before fees: `diff` = `paidCash` − `heldCash`. */
export interface MeicStop {
  /** The condor's order id. */
  id: string;
  arm: string;
  symbol: string;
  tradeDate: string;
  side: "put" | "call";
  /** When the stop was recorded; null where the ledger has no time for it. */
  at: string | null;
  /** What the stop paid, a share. */
  paid: number;
  /** What the side cost at the settlement, a share: what holding it would have paid. */
  held: number;
  paidCash: number;
  heldCash: number;
  /** Above zero, the stop cost less than holding would have. */
  diff: number;
}

/** Stops added up. `saved` counts the ones that cost less than holding would have. */
export interface MeicStopSum {
  stops: number;
  saved: number;
  sessions: number;
  paid: number;
  held: number;
  diff: number;
}

/** What became of the sides whose short strike the index reached, for one arm. */
export interface MeicTouches {
  arm: string;
  /** The arm buys a side back at a stop. */
  hasStop: boolean;
  worthless: number;
  settled: number;
  stopped: number;
  /** Closed by the loop before the bell. */
  early: number;
  /** First touches by the hour (ET), oldest hour first. */
  hours: Array<{ hour: number; n: number }>;
}

export interface MeicExits {
  mode: TradingMode;
  window: { from: string | null; to: string | null; label: string };
  /** Every arm that closed a condor in the window, whichever is picked: the arms of their own by condors
   *  closed, then the set-apart ones. In live, the picked arm alone. */
  arms: MeicExitArm[];
  /** Condors in the scope still holding a side. */
  open: number;
  /** The scope's stopped sides with a settlement to compare with, the most saved first. */
  stops: MeicStop[];
  total: MeicStopSum;
  /** The mean difference a stop, with its 95% interval by session; null with too few sessions to say. */
  perStop: { mean: number; ci95: [number, number] } | null;
  /** The same sums for each arm that stopped a side, set-apart ones last and in no total. */
  stopArms: Array<MeicStopSum & { arm: string; group: MeicSetApartGroup | null }>;
  /** Stopped sides of the scope left out: today's, whose settlement is still ahead, and those with none on record. */
  waiting: number;
  unsettled: number;
  touches: MeicTouches[];
}
