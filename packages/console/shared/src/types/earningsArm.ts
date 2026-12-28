import type { EarningsSetApartGroup } from "../setApart.js";
import type { EarningsChange } from "./earningsChanges.js";
import type { EarningsLoopSays } from "./earningsPositions.js";
import type { EarningsRecord, EarningsRecordArm, EarningsShare } from "./earningsRecord.js";

/** One closed trade: what it came to, and how far it went on the way. */
export interface EarningsSwing {
  orderId: string;
  symbol: string;
  entered: string | null;
  reason: string | null;
  net: number;
  /** The best and the worst it was worth at any usable price, after its entry costs. Null: no price was saved. */
  best: number | null;
  worst: number | null;
}

/** An entry reading's trades, split into three equal parts by it. */
export interface EarningsThird {
  lo: number;
  hi: number;
  trades: number;
  net: number;
  /** Net as a percent of the money at risk; null with none recorded. */
  share: number | null;
}

export type EarningsReadingKey = "expected_move_pct" | "implied_vs_avg_actual" | "iv_rv_ratio" | "term_structure" | "winrate";

export interface EarningsReading {
  key: EarningsReadingKey;
  /** Trades that recorded it. */
  trades: number;
  /** Lowest first; for `term_structure`, the least dear first. Empty under six trades. */
  thirds: EarningsThird[];
}

export interface EarningsArmHeld {
  orderId: string;
  symbol: string;
  entered: string | null;
  sessionsHeld: number | null;
  sessionCap: number | null;
  loop: EarningsLoopSays;
  net: number | null;
}

/** One earnings arm's own page (`GET /api/earnings/arm/:name`). The paper ledger only. */
export interface EarningsArm {
  arm: string;
  strategy: string;
  group: EarningsSetApartGroup | null;
  /** The ledger or the settings hold it. A set-apart arm that has opened nothing is known from Changes alone. */
  known: boolean;
  /** Opens nothing new. */
  retired: boolean;
  since: string | null;
  /** Why the module's verdict could not be read; null when it was. */
  error: string | null;
  /** Null with no closed trade in the era. */
  record: EarningsRecordArm | null;
  /** Null for a set-apart arm, and where every trade is flagged and left out. */
  share: EarningsShare | null;
  flagged: { counted: boolean; rules: string[] };
  changes: EarningsRecord["changes"];
  /** The strategy a set-apart arm copies, over the same era; null for a strategy, and with nothing closed. */
  original: { trades: number; net: number } | null;
  /** Its closed trades that lost money, worst first, flagged ones left out unless counted. */
  worst: { trades: EarningsSwing[]; lost: number };
  /** Every closed trade, flagged ones too. */
  swings: {
    trades: EarningsSwing[];
    /** Trades with no saved price: in none of the counts below. */
    unpriced: number;
    lost: number;
    /** Losing trades worth more than they cost to open at some point. */
    lostUpFirst: number;
    won: number;
    /** The middle of how far the winning trades fell, at most 0; null with none. */
    wonMiddleFall: number | null;
  };
  /** Closed trades that ended at the stop. */
  stops: number;
  readings: EarningsReading[];
  held: { trades: EarningsArmHeld[]; net: number | null; oldestMark: string | null };
  /** The strategy's exits as set now. */
  rules: EarningsChange["rules"];
  /** The arms with a closed trade in the era, for the picker. */
  arms: string[];
}

/** Losing trades listed on an arm's page before the rest are asked for on History. */
export const EARNINGS_WORST_SHOWN = 7;
