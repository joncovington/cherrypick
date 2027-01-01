/**
 * The time-spread scanner: calendars and diagonals on names whose
 * front week is priced rich to the back month. `scripts/fetch_time_spreads.py` writes one file a
 * session (`time-spreads/<session>.json`) with every name's term-structure row and the shortlist's
 * structures as manage builds them; manage sizes them to the account (`book.time_spreads`). Every
 * figure is the producers'; the readers rename and decide nothing. NO TESTED EDGE: rows are ordered by
 * the front/back IV ratio, an untested hypothesis (item 54).
 */
import type { ExitPlan, PlanAccount } from "./exitPlan.js";

/** One name's term-structure read and its prefilter verdict. */
export interface TimeSpreadTerm {
  symbol: string;
  ratio: number | null;
  ivRank: number | null;
  front: { expiration: string; dte: number; iv: number } | null;
  back: { expiration: string; dte: number; iv: number } | null;
  earningsDate: string | null;
  sector: string | null;
  /** The broker states no market cap, so it reports no earnings. */
  fund: boolean;
  passes: boolean;
  why: string[];
}

/** One leg of a structure: its strike, right and OCC option symbol. */
export interface TimeSpreadLeg {
  strike: number | null;
  right: "C" | "P" | null;
  option: string | null;
}

/** One unit closed on the short's expiry, whole dollars after the fees to open and to close
 *  (manage `timespread_terms.trade_terms`). Modelled: the long is still open that day. */
export interface TimeSpreadTrade {
  feeOpen: number;
  feeClose: number;
  /** The debit and the opening fee, as a size: +. */
  maxLoss: number;
  /** P&L with the share where the scan found it, then the same with the long's volatility `volDrop` lower. */
  flat: number;
  flatVolDown: number;
  /** Decimal points of annual IV: 0.05 is 5 points. */
  volDrop: number;
  best: number;
  bestAt: number;
  /** Null when it never clears its fees; a side is null where it does not lose that way. */
  breakeven: [number | null, number | null] | null;
  /** [share price, P&L, P&L with volatility lower], by price. */
  curve: Array<[number, number, number]>;
}

/** One calendar or diagonal, modelled at each leg's own IV. Per share unless named `pnl*`/`maxLoss`
 *  (whole-position dollars for one unit). The sizing fields are set only on the account's rows. */
export interface TimeSpreadStructure {
  underlying: string;
  kind: string;
  direction: "neutral" | "bullish" | "bearish";
  label: string;
  front: string;
  back: string;
  spot: number | null;
  ratio: number | null;
  ivRank: number | null;
  sector: string | null;
  earningsDate: string | null;
  /** The long (back) and short (front) legs. */
  longLeg: TimeSpreadLeg | null;
  shortLeg: TimeSpreadLeg | null;
  /** [bid, ask] of the long leg, then of the short leg, when the scan read them. */
  entryQuotes: [[number | null, number | null], [number | null, number | null]] | null;
  debitMid: number | null;
  debitNatural: number | null;
  gap: number | null;
  debitShareOfGap: number | null;
  frontIv: number | null;
  backIv: number | null;
  netDelta: number | null;
  thetaDay: number | null;
  pnlFlat: number | null;
  pnlUp5: number | null;
  pnlDown10: number | null;
  losesUnchanged: boolean;
  breakeven: [number | null, number | null] | null;
  priceStop: [number | null, number | null] | null;
  takeProfit: number | null;
  valueStop: number | null;
  rollBy: string | null;
  maxLoss: number | null;
  units: number | null;
  binding: string | null;
  /** The per-trade risk cap this row was sized under, as a share of net liq; absent from an older evaluation. */
  riskCapPct?: number | null;
  heldName: boolean;
  heldSector: boolean;
  bpAfterPct: number | null;
  /** Made by manage for this trade; null on a scan with none. */
  exitPlan?: ExitPlan | null;
  /** The scan's own rows only, and null on a scan from before it was recorded. */
  trade?: TimeSpreadTrade | null;
  /** The kind of daily-reset fund the name is; null when it is none or the scan did not say. */
  leveraged?: string | null;
}

/** The Screeners tab's payload: one session's file. */
export interface TimeSpreadsPayload {
  /** What a plan's risk is read against; null with no evaluation that day. */
  planAccount?: PlanAccount | null;
  day: string | null;
  days: string[];
  takenAt: string | null;
  complete: boolean;
  problem: string | null;
  order: string | null;
  universe: number | null;
  read: number | null;
  passing: number | null;
  shortlist: string[];
  /** Passing names first (by ratio), then the rest by name. */
  terms: TimeSpreadTerm[];
  structures: TimeSpreadStructure[];
  dropped: Record<string, number>;
  /** What the prefilter asked of a name that day. */
  rule: { minRatio: number | null; minIvRank: number | null };
  /** Names with at least one structure on each of the 30 sessions up to this one, oldest first. */
  history: Array<{ day: string; names: number }>;
  /** The account's sizing of these rows, from the same day's evaluation; null when it has none. */
  account: ManageTimeSpreads | null;
  /** Why `account` is null (no evaluation that day, or none carrying time spreads). */
  accountNote: string | null;
  /** Which account `account` sizes to, named as every page names it, when the evaluation carries
   *  more than one (another broker login's); null or absent with one. */
  accountName?: string | null;
  error: string | null;
}

/** The account's rows (`book.time_spreads`), on Live, portfolio. */
export interface ManageTimeSpreads {
  sourceSession: string | null;
  takenAt: string | null;
  order: string | null;
  edge: string | null;
  deltaFilter: { bookBwd: number | null; limit: number | null; bullishHeldBack: boolean } | null;
  bpCapPct: number | null;
  /** The account is over its stress limit, so every idea is held back. */
  stressHold?: boolean;
  fits: TimeSpreadStructure[];
  fitsTotal: number;
  tooBig: TimeSpreadStructure[];
  tooBigTotal: number;
  dropped: Record<string, number>;
  error: string | null;
}
