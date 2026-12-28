/**
 * MEIC's performance tab: whether any arm is clearly making money after every cost, and what the arm picked
 * went through. Every figure but the arm rows is the picked scope's (ledger, symbol, era, arm).
 */
import type { MeicSetApartGroup } from "../meicArms.js";
import type { TradingMode } from "./status.js";

/** What a 90% range says: all above zero, all below, holds zero, or too few sessions to have one. */
export type MeicSign = "up" | "down" | "unclear" | "few";

/** Closed condors read together. */
export interface MeicCut {
  condors: number;
  sessions: number;
  /** After every cost, whole-position dollars; null while one of them has no fees recorded. */
  net: number | null;
  perCondor: number | null;
  /** The 90% range of the net per condor, taken between sessions; null with too few of them. */
  range: [number, number] | null;
  /** Null where there is no net to read. */
  sign: MeicSign | null;
}

export interface MeicRecordArm extends MeicCut {
  arm: string;
  /** Set apart from every pooled figure, or null for an arm of its own. */
  group: MeicSetApartGroup | null;
  /** No longer in the module's config, or turned off there. */
  retired: boolean;
  /** The arm's net per condor less the control arm's over the sessions both closed one in, inside the same
   *  symbol and era; null for control itself, in live, and where they share no session. */
  vsControl: { sessions: number; diff: number; range: [number, number] | null; sign: MeicSign } | null;
}

export interface MeicRecordDay {
  date: string;
  condors: number;
  /** Not rounded, so the days add up to the scope's net. Null on a day holding a condor without recorded fees. */
  net: number | null;
}

export type MeicEntryTime = "early" | "middle" | "late" | "none";

export interface MeicRecord {
  mode: TradingMode;
  /** Every arm in the ledger, symbol and era read, whichever is picked; in live, the arm picked alone. */
  arms: MeicRecordArm[];
  /** The arms that are not set apart, together: what the page reads with none picked. */
  pool: MeicCut;
  /** The first session of any arm the page pools, whichever is picked; in live, of the arm picked. */
  since: string | null;
  /** The scope picked: one arm, or the pool. */
  own: MeicCut & {
    gross: number;
    fees: number | null;
    /** Every one of them a single condor, so a dollar here is one lot's. */
    oneLot: boolean;
    days: MeicRecordDay[];
    /** Null while a condor in scope has no fees recorded. */
    outcomes: {
      wins: number;
      losses: number;
      avgWin: number | null;
      avgLoss: number | null;
      /** The share of condors that must win, at these averages, for the net to be zero. */
      breakEvenPct: number | null;
      profitFactor: number | null;
    } | null;
    ratios: {
      sharpe: number | null;
      sortino: number | null;
      calmar: number | null;
      recovery: number | null;
      sessions: number;
      /** Printed, but on too few sessions to mean much. */
      thin: boolean;
    };
    byEntry: Array<MeicCut & { key: MeicEntryTime }>;
    /** Rules that changed after the first day and by the last, for the scope picked. */
    changes: Array<{ date: string; key: string; note: string | null }>;
    /** The market readings some of these condors were entered without. */
    unread: Array<{ reading: string; condors: number }>;
  };
}

export type MeicTrend = "uptrend" | "range" | "downtrend" | "none";

/** The middle half of a set of figures, and its middle one. */
export interface MeicQuartiles {
  n: number;
  q: [number, number, number];
}

/** The two parts of the tab that core reads: prices from entry to close, and the market's trend. */
export interface MeicRecordMarket {
  mode: TradingMode;
  moves: {
    /** Core's own words where it could not be read. */
    error: string | null;
    priced: number;
    /** Condors in scope with no usable prices from entry to close. */
    unpriced: number;
    /** Winners at their worst and losers at their best, before fees; null with none priced. */
    winners: MeicQuartiles | null;
    losers: MeicQuartiles | null;
    /** Priced losers that were once ahead by half the credit they sold for. */
    losersAhead: number;
  };
  trend: { error: string | null; cuts: Array<MeicCut & { key: MeicTrend }> };
}
