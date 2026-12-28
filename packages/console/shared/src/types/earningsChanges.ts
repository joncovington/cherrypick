/** Earnings' changes tab: each arm under test against the strategy it copies, and the trials that ended. */

export interface EarningsPairs {
  pairs: number;
  /** The arm's net less the original's. */
  difference: number;
}

export interface EarningsPairSide {
  orderId: string;
  net: number;
  reason: string | null;
  closedOn: string | null;
}

export interface EarningsPair {
  symbol: string;
  /** The session both were entered in. */
  session: string;
  /** Whether the arm's own rule made the difference. */
  changed: boolean;
  original: EarningsPairSide;
  /** Null where the arm left the entry out, which counts at $0. */
  copy: EarningsPairSide | null;
  difference: number;
}

export interface EarningsChange {
  arm: string;
  kind: "filter" | "exit";
  /** The exit it adds, or "filter". */
  rule: string;
  strategy: string;
  /** The first session it counts from. */
  start: string;
  changed: EarningsPairs;
  same: EarningsPairs;
  /** Over every closed pair; null while there is none. */
  difference: number | null;
  /** Each side's net over the same pairs; null while there is none. */
  nets: { original: number; copy: number } | null;
  /** The difference's 90% range, resampled by report. */
  interval: [number, number] | null;
  /** What the originals netted on the changed pairs. */
  originals: number | null;
  /** The changed pairs past the first few, added up. */
  rest: EarningsPairs;
  noCopy: number;
  openPairs: number;
  /** Net on each $100 at risk. */
  perHundred: { original: number | null; copy: number | null };
  /** The module's two readings; null while there is nothing to read. */
  tests: { effect: boolean | null; return: boolean | null };
  /** Reports the original has closed since the start. */
  reports: number;
  status: "pending" | "pass" | "fail";
  pairs: EarningsPair[];
  /** The strategy's own exits as set now; null where the settings do not say. `firstMorning`: a loser closes the first
   *  morning after entry. */
  rules: { targetPct: number | null; stopPct: number | null; widthPct: number | null; sessions: number | null; firstMorning: boolean };
}

export interface EarningsTrial {
  arm: string;
  strategy: string;
  retired: boolean;
  first: string;
  last: string;
  trades: number;
  net: number;
}

export interface EarningsChanges {
  error: string | null;
  /** Reports a change is judged after. */
  needed: number;
  changes: EarningsChange[];
  trials: EarningsTrial[];
}

/** Changed pairs listed before the rest are asked for. */
export const EARNINGS_PAIRS_SHOWN = 6;
