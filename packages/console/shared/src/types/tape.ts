/** `/api/tape`: the footer's scrolling ticker tape (`server/src/readers/tape.ts`). */

export interface TapeEntry {
  /** The cache's own symbol: "SPY", "/YMH27:XCBT". */
  symbol: string;
  /** What the tape prints: "SPY", "/YM", or "/VX Jan" when two months of one root stream at once. */
  label: string;
  /** A future's root ("YM"), which sets how its price reads; null for anything else. */
  product: string | null;
  /** A future's contract and expiry, from the broker's contract map; null when the map does not name it. */
  contract: string | null;
  expiration: string | null;
  price: number;
  /** Against the prior close. Both are null unless the last trade is recent, so an old price has no change. */
  change: number | null;
  changePct: number | null;
  /** True while the last trade is recent. A price that is not is drawn muted. */
  fresh: boolean;
}

export interface TapeGroup {
  name: string;
  entries: TapeEntry[];
}

export interface TapePayload {
  /** `tape.speed_px_per_second` in console.json, or its default. */
  speedPxPerSecond: number;
  /** In display order; a group with nothing in it is left out. */
  groups: TapeGroup[];
  /** Why the stream cache could not be read; absent on a healthy read and where there is no cache. */
  degraded?: { reason: string };
}
