/**
 * MEIC's report tab: where the money of the condors picked went, what the worst of them shared, and which
 * groups did better or worse. Every figure but the arm rows is the picked scope's (ledger, symbol, era, arm).
 */
import type { MeicSetApartGroup } from "../meicArms.js";
import type { MeicCut } from "./meicRecord.js";
import type { MeicEnding } from "./modules.js";
import type { TradingMode } from "./status.js";

export type MeicSplitKey = "entry" | "vix" | "gamma" | "trend" | "iv" | "delta" | "width" | "ending";

/** Condors alike in one way, read together. */
export interface MeicGroup extends MeicCut {
  /** The reading they share, `none` where it was never recorded. */
  key: string;
  /** How many of them are in the worst tenth. */
  inWorst: number;
}

export interface MeicSplit {
  key: MeicSplitKey;
  /** The reading exists only once the condor has ended, so no rule could use it. */
  after: boolean;
  /** Why its groups could not be read. */
  error: string | null;
  /** In reading order; they add up to the scope. */
  groups: MeicGroup[];
}

export interface MeicLoss {
  id: string;
  arm: string;
  symbol: string;
  day: string;
  entryTime: string | null;
  ending: MeicEnding | null;
  net: number;
  /** The loss as a multiple of the credit it was sold for. */
  timesCredit: number | null;
}

export interface MeicReport {
  mode: TradingMode;
  /** Every arm in the ledger, symbol and era read, whichever is picked; in live, the arm picked alone. */
  arms: Array<{ arm: string; group: MeicSetApartGroup | null; retired: boolean; condors: number }>;
  /** The condors of every arm that is not set apart. */
  pooled: number;
  /** Fewer condors than this are not split into groups. */
  needed: number;
  own: MeicCut & {
    first: string | null;
    last: string | null;
    /** Rules that changed inside the record read, for the scope picked. */
    changes: Array<{ date: string; key: string; note: string | null }>;
    /** Null with no condors, or while one has no fees recorded and so no place in the order. */
    sorted: {
      won: { condors: number; net: number };
      /** One that lost only its fees is a loss. */
      lost: { condors: number; net: number };
      /** The three largest losses as a share of every loss; null with none. */
      topThree: number | null;
      /** The net had no loss passed the credit it was sold for; null where a loser's credit is not recorded. */
      capped: number | null;
      worst: { condors: number; net: number; share: number | null; sessions: number };
      /** The net of condors along the order, worst first: each stands until the next one's place. */
      curve: Array<[place: number, net: number]>;
      largest: MeicLoss[];
    } | null;
  };
  /** Every split the ledger answers; the trend's comes from core (`MeicReportTrend`). Empty under `needed`. */
  splits: MeicSplit[];
}

export interface MeicReportTrend {
  mode: TradingMode;
  split: MeicSplit;
}

/** The register's studies of a rule on a split's reading. They ran apart from any scope picked here. */
export interface MeicReportStudies {
  error: string | null;
  studies: Array<{ split: MeicSplitKey; id: number; title: string; status: string }>;
}

/** What the module says of its own rules and fills, from the nightly report. */
export interface MeicReportRules {
  mode: TradingMode;
  rules: string[];
  fills: string[];
  caveat: string | null;
  reason: string | null;
}
