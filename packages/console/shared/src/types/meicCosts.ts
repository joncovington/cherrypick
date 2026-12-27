/**
 * MEIC's costs tab: where the credit went, what each arm and each kind of condor paid, whether paper charges
 * what live pays, and how many sessions an arm got into. Slippage is inside `gross`, never subtracted again.
 */
import type { MeicSetApartGroup } from "../meicArms.js";
import type { TradingMode } from "./status.js";

export interface MeicCostSum {
  condors: number;
  sessions: number;
  /** Null while a condor's credit was not recorded. */
  credit: number | null;
  gross: number;
  /** Trading fees, holding the settlement of the `unsplit`; null while a condor has no fees recorded. */
  fees: number | null;
  /** Of the condors that recorded one; null where none did. */
  settlement: number | null;
  /** Condors whose settlement was never split from their fees. */
  unsplit: number;
  net: number | null;
  /** The condors that recorded every cost and their credit, which every share and average is taken over. */
  costed: { condors: number; credit: number; gross: number; fees: number; settlement: number; slippage: number } | null;
}

export type MeicCostSplitKey = "credit" | "ending" | "symbol" | "width" | "entry";

export interface MeicCostSplit {
  key: MeicCostSplitKey;
  /** In reading order; they add up to the scope. `none` is what was never recorded. */
  groups: Array<MeicCostSum & { key: string }>;
}

interface Listed {
  arm: string;
  group: MeicSetApartGroup | null;
  retired: boolean;
}

/** An arm's sessions with an entry check: entered if any check filled, else under its last refusal. */
export interface MeicEntrySessions extends Listed {
  sessions: number;
  entered: number;
  /** Most sessions first. */
  refusals: Array<{ outcome: string; sessions: number }>;
}

export interface MeicCostRecord {
  mode: TradingMode;
  /** Every arm in the ledger, symbol and era read, whichever is picked; in live, the arm picked alone. */
  arms: Array<Listed & MeicCostSum>;
  /** The condors of every arm that is not set apart. */
  pooled: number;
  own: MeicCostSum;
  splits: MeicCostSplit[];
  /** One symbol, from one hour on, in both ledgers: live opens its condors late, and an early one costs more. */
  compare: {
    symbol: string;
    fromHour: number;
    paper: MeicCostSum;
    live: MeicCostSum;
    /** The one live arm read; null with none. */
    liveArm: string | null;
    /** Fewer live condors than this are too few to go by. */
    needed: number;
  };
  /** Every arm checked in the era, or the arm picked. */
  entries: MeicEntrySessions[];
}
