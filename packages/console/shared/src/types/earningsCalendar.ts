/**
 * The earnings calendar (2026-10-17; docs/history/earnings-screener-plan.md (tag archive/docs-2026-11)): every announcement in the next
 * 30 days, as `python -m cherrypick.technicals earnings-calendar` writes it each evening
 * (`technicals/earnings-calendar/<day>.json`). The console reads the file and re-derives nothing.
 */

/** An event expiry more than this many calendar days past the reaction prices more than the
 *  announcement (`earnings_calendar.EARNINGS_WEEK_DAYS`). */
export const EARNINGS_WEEK_DAYS = 7;

/** The direction read's codes, as the security list spells them; `edgeLabel` carries the words. */
export type EarningsEdge = "sb" | "bn" | "bp" | "bi" | "mx" | "br" | "bd" | "brn" | "sbe";

/** The navigator's spread for a strong read: target strikes, not yet snapped to listed ones. */
export interface EarningsSuggestion {
  kind: "debit" | "credit";
  right: "P" | "C";
  long: number;
  short: number;
  /** The trade's expiration (the cycle monthly by default); null when none is listed in range. */
  expiry: string | null;
}

/** One leg of the suggested spread on a listed strike, with its regular-hours quote. */
export interface EarningsTradeLeg {
  role: "long" | "short";
  strike: number;
  bid: number | null;
  ask: number | null;
  openInterest: number | null;
  volume: number | null;
  /** Against the leg bars (10% of mid or a nickel, 100 open); null when unquoted. The spread itself
   *  is judged as one order (its cost to trade against its price), so a leg can fail while it passes. */
  passes: boolean | null;
}

/** The suggested spread as `fetch_screener_greeks.py measure` read it: snapped, quoted, priced. */
export interface EarningsTrade {
  readingAt: string | null;
  /** The session the reading was taken on (its folder), which can be after the announcement. */
  takenOn: string;
  /** True when the reading was taken after the announcement (a session past the entry session):
   *  shown only where no reading before it exists, and marked. Null when the time of day is unknown. */
  afterReport: boolean | null;
  kind: "debit" | "credit";
  right: "P" | "C";
  expiry: string;
  width: number;
  legs: EarningsTradeLeg[];
  /** Per share: at mid, and at the natural fill (pay the ask, sell at the bid). */
  mid: number | null;
  natural: number | null;
  shareOfWidth: number | null;
  /** One spread, dollars. */
  maxLoss: number | null;
  /** Every leg passes the bars; null while a leg is unquoted. */
  passes: boolean | null;
}

export interface EarningsCalendarRow {
  symbol: string;
  company: string | null;
  date: string;
  /** Before or after the open; null when no source says, never assumed. */
  timing: "bmo" | "amc" | null;
  /** Which source gave the time: the broker (with its own date), Nasdaq's calendar, Yahoo's (for a
   *  date Nasdaq did not answer) or Dolt (each for a date within a day). */
  timingSource: "broker" | "nasdaq" | "yahoo" | "dolt" | null;
  /** Where no source gives the time: the name's last timed report's, an ESTIMATE (right 97% of the
   *  time historically). It sets neither the entry session nor the reaction day. */
  usualTiming: "bmo" | "amc" | null;
  dateSource: "broker" | "dolt";
  /** The broker confirmed the date (true), marks it estimated (false), or Dolt's date is shown (null). */
  dateConfirmed: boolean | null;
  /** Days between the broker's date and Dolt's, where both have one. */
  dateGapDays: number | null;
  /** The last close before the news; null when the time of day is unknown. */
  entrySession: string | null;
  reactionDay: string;
  type: string | null;
  /** The vendor's region filter: depository receipts are not US. */
  region: "US" | "intl" | null;
  /** OUR direction read (Bearing, from our bars) -- the vendor's is not shown or used (2026-10-17). */
  edge: EarningsEdge | null;
  edgeLabel: string | null;
  /** OUR 1-10 strength, from the same bars. */
  strength: number | null;
  /** The close our read and strength are as of (the store's last bar). */
  readSession: string | null;
  /** The BROKER's IV rank, 0-100 (it can read above 100): shown, and what picks the spread's side. */
  ivRank: number | null;
  /** 1 very liquid, 2 somewhat, 3 not. */
  liquidityRank: number | null;
  optionable: boolean | null;
  sector: string | null;
  /** Dolt's close, as of the payload's `inputs.closeDate` (which can sit sessions behind the build). */
  price: number | null;
  /** The first listed expiry on or after the reaction day: what the expected move is priced on. */
  eventExpiry: string | null;
  /** Calendar days from the reaction day to `eventExpiry`; over `EARNINGS_WEEK_DAYS` the move is a
   *  fortnight's or a month's, not the announcement's. */
  eventExpiryDays: number | null;
  eventIv: number | null;
  /** One standard deviation to the event expiry, in dollars and as a share of the price (%). */
  sdMove: number | null;
  sdMovePct: number | null;
  /** The expected move the tab shows: the broker's earnings rule, 0.85 x the ATM straddle (~0.68
   *  SD), in dollars and as a share of the price (%). */
  emMove: number | null;
  emMovePct: number | null;
  /** The full ATM straddle as a share of the price (%): `emMovePct` / 0.85, as the broker's platform
   *  shows an expected move. The opened row's reaction chart draws it. */
  straddlePct: number | null;
  suggestion: EarningsSuggestion | null;
  /** The suggestion on listed strikes and its regular-hours reading; null until one is taken. */
  trade: EarningsTrade | null;
  /** The suggestion on listed strikes from the evening's chain listing, no quotes yet: [long,
   *  short]. Null where no listing was read; a regular-hours reading (`trade`) supersedes it. */
  listed: { expiry: string; strikes: number[] } | null;
}

/** One spread's money on one mark, in the suite's layout: signed whole-position cash, costs apart. */
export interface EarningsRecordTrade {
  entry: number;
  exit: number;
  gross: number;
  fees: number;
  slippage: number;
  net: number;
  risk: number;
}

export interface EarningsRecordSpread {
  /** "entered", or why not: "not read on the entry session" / "not listed on the entry session". */
  state: string;
  kind: "debit" | "credit" | null;
  right: "P" | "C" | null;
  expiry: string | null;
  strikes: number[] | null;
  entryMid: number | null;
  liquidAtEntry: boolean | null;
  react: EarningsRecordTrade | null;
  day2: EarningsRecordTrade | null;
}

/** One past announcement: what the calendar showed the session before, and what happened. */
export interface EarningsRecordRow {
  symbol: string;
  company: string | null;
  date: string;
  calendarDay: string;
  timing: "bmo" | "amc" | null;
  reactionDay: string;
  edge: EarningsEdge | null;
  edgeLabel: string | null;
  liquidityRank: number | null;
  region: "US" | "intl" | null;
  movePct: number | null;
  emMovePct: number | null;
  /** The expiry the expected move was priced on, and calendar days from the reaction day to it. */
  eventExpiry: string | null;
  eventExpiryDays: number | null;
  moveOverEm: number | null;
  insideEm: boolean | null;
  directionRight: boolean | null;
  spread: EarningsRecordSpread | null;
}

export interface EarningsRecordTotals {
  n: number;
  net: number;
  won: number | null;
  returnOnRisk: number | null;
}

export interface EarningsRecordPayload {
  /** Null until `technicals earnings-record` has written one. */
  asOf: string | null;
  summary: {
    announcements: number;
    /** Announcements whose one-day move is measured; null on a record older than this field. */
    measuredMoves: number | null;
    /** Of those, the ones with an expected move to compare against: what `insideEm` and the median read. */
    compared: number;
    insideEm: number | null;
    medianMoveOverEm: number | null;
    /** The same two, over only the moves priced on an expiry within `maxDays` of the reaction; null
     *  on an older record. */
    earningsWeek: { maxDays: number; n: number; insideEm: number | null; medianMoveOverEm: number | null } | null;
    strongReads: number;
    directionRight: number | null;
    react: EarningsRecordTotals;
    day2: EarningsRecordTotals;
  } | null;
  rows: EarningsRecordRow[];
}

export interface EarningsCalendarPayload {
  /** The session shown; null when no calendar has been written. */
  day: string | null;
  /** Every saved session, newest first. */
  days: string[];
  /** What the calendar was built from: the security list's, the IVs', the broker dates' and the close's session. */
  inputs: {
    securityList: string | null;
    expiryIv: string | null;
    brokerDates: string | null;
    nasdaqTimes: string | null;
    closeDate: string | null;
  };
  ivRankCut: number | null;
  rows: EarningsCalendarRow[];
}

/** One past report of a calendar name (`scripts/fetch_earnings_history.py`). Percentages run from the
 *  close before the report; `straddlePct` is the full ATM straddle on the first expiry after it, as a
 *  share of that close (the chart's expected move, as the broker shows it). */
export interface EarningsHistoryReport {
  date: string;
  timing: "amc" | "bmo" | null;
  /** Where the date came from: Dolt's calendar, or Yahoo filling a report Dolt lacks. */
  source: "dolt" | "yahoo";
  /** Why the report has no reaction ("timing unknown", "no prices"); null when it has one. */
  skipped: string | null;
  openPct: number | null;
  highPct: number | null;
  lowPct: number | null;
  closePct: number | null;
  straddlePct: number | null;
  expiration: string | null;
}

/** The reports that have both a straddle and a reaction, summed. Null figures when there are none. */
export interface EarningsHistoryStats {
  n: number;
  avgStraddlePct: number | null;
  avgMovePct: number | null;
  /** Shares (0-1) of the `n` reports: the close within the straddle; the high and low both within it. */
  closedInside: number | null;
  tradedInside: number | null;
  /** Median of |close| / straddle. */
  medianRatio: number | null;
}

export interface EarningsHistoryPayload {
  symbol: string;
  /** False when no file is held for the name (it is not on the calendar's window, or the job has not run). */
  present: boolean;
  builtAt: string | null;
  /** "read", or Yahoo's failure for this name's last build. */
  yahoo: string | null;
  reports: EarningsHistoryReport[];
  stats: EarningsHistoryStats;
}
