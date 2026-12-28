/** Earnings' help tab (`GET /api/earnings/guide`): the rules as the settings file has them now. A setting the file
 *  does not give, and that the module has no default for, is null. */

export interface EarningsGuideStrategy {
  strategy: string;
  /** Percent of the credit it closes a gain at; null for one that pays to open. */
  targetPct: number | null;
  /** Percent of the credit it closes a loss at; null where it has no stop. */
  stopPct: number | null;
  /** Percent of its width it closes a gain at, for one that pays to open. */
  widthPct: number | null;
  /** Whether it is held a set number of sessions, and closed on the first morning if it is losing. */
  overnight: boolean;
}

/** Times of day in New York, as `15:20`. */
export interface EarningsGuideDay {
  expiryClose: string;
  /** Null on a half day, which enters nothing. */
  enter: { from: string; to: string } | null;
  lastCheck: string;
  close: string;
}

export interface EarningsGuide {
  /** Whether the settings file could be read. */
  read: boolean;
  /** Whether the live loop is on. It rehearses each order and sends none. */
  live: boolean;
  contracts: number | null;
  strategies: EarningsGuideStrategy[];
  /** Each with the first session it opened nothing. */
  retired: Array<{ strategy: string; from: string }>;
  /** `firstPass` is null where that pass is off. */
  clock: { firstPass: string | null; prices: string; exits: string; normal: EarningsGuideDay; half: EarningsGuideDay };
  ends: { sessions: number; firstMorning: boolean; patience: number; pinDollars: number; pinMinutes: number };
  /** The screen's limits; null where the file gives none, or where the strategies do not share one. */
  screen: { minPrice: number | null; minMovePct: number | null; flyMinDollars: number | null; maxDays: number | null };
}
