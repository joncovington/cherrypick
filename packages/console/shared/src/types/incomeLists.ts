/**
 * Our own short-put and covered-call lists (`packages/technicals` `income-lists`, 2026-10-19): one row
 * a name, built from the afternoon income chains with the suite's 16-delta rule. Every figure is the
 * builder's; the reader renames and decides nothing.
 */

import type { ExitPlan, PlanAccount } from "./exitPlan.js";
import type { FairValueFields } from "./valuation.js";

export type IncomeList = "short-puts" | "covered-calls";

/** The next announcement against the trade's own expiry; `none` for a fund, which reports none. */
export type IncomeEarnings = "in-trade" | "clear" | "unknown" | "none";

/** A covered call's ex-dividend date against its expiry. Only `after` is clear of the trade. */
export type IncomeExDividend = "in-trade" | "after" | "past" | "unknown";

/** What a tab says about the lists read again during the day (`technicals income-lists --intraday`). Null on a
 *  payload when there is no such list newer than the last recorded day and none is late. Times are "HH:MM" ET. */
export interface ListRefresh {
  /** The refreshed list's day, newer than every day in `days`, which never holds it; null when there is none. */
  day: string | null;
  /** The payload is that list. Manage never judged it, so nothing on it is said to fit an account. */
  shown: boolean;
  /** The day shown is today. */
  current: boolean;
  /** When the lists are read again today; empty while the job is off. */
  times: string[];
  next: string | null;
  /** When today's recorded list is read and built, and whether that time has passed; null where none is
   *  expected, as on an early close. */
  record: { read: string; built: string; overdue: boolean } | null;
  /** The watchdog's word that two refreshes in a row brought nothing; `slots` are their times, where it names them. */
  late: { slots: string[] } | null;
}

/** One contract held to expiry, whole dollars after the opening fee (income-lists version 6). A covered
 *  call counts its 100 shares from the list's own share price, never the holder's cost. */
export interface IncomeTradeTerms {
  feeOpen: number;
  netCredit: number;
  /** `netCredit` over the strike (a put) or the share price (a call), a fraction. */
  netReturn: number | null;
  /** The most it makes: at or above the strike. */
  maxProfit: number;
  breakeven: number;
  /** How far a fall is read at, a fraction, from the strike (a put) or the share price (a call); that
   *  price and the result there. */
  downFraction: number;
  downPrice: number;
  downNet: number;
  /** The share worth nothing: the most it can lose. */
  zeroNet: number;
  /** The model's chance of ending past the strike (N(d2) on the option's own IV), not its delta. */
  probPastStrike: number | null;
}

export interface IncomeListRow {
  symbol: string;
  /** The security list's type (Stock, Exchange Traded Fund, ...), null where it has none. */
  type: string | null;
  spot: number;
  expiry: string;
  dte: number;
  /** Covered calls: "30-45" (the monthly 30-45 days out) or "cycle" (none was listed). */
  window: string | null;
  strike: number;
  /** Black-Scholes on the option's own IV, solved from its mid: negative for a put. */
  delta: number;
  iv: number;
  bid: number | null;
  ask: number | null;
  mid: number;
  /** Per share, the mid less a quarter of the width: what a limit at the mid stepped down fills at. */
  working: number | null;
  /** Whole contract: working × 100. */
  premium: number | null;
  /** Working premium over the cash tied up (the strike for a put, the share price for a call), a fraction. */
  returnFraction: number | null;
  /** returnFraction × 365 ÷ days, simple. */
  annualFraction: number | null;
  /** Strike against the share price, a fraction (negative below it). */
  distanceFraction: number;
  openInterest: number | null;
  volume: number | null;
  /** The reading's own verdict against the leg bars; null when unquoted. */
  passes: boolean | null;
  quiet: boolean | null;
  earnings: IncomeEarnings;
  earningsDate: string | null;
  earningsEstimated: boolean | null;
  /** Covered calls only: an ex-dividend date between today and expiry (early assignment, flagged).
   *  False never meant clear: it was also a past date or none at all. */
  exDividendInTrade: boolean | null;
  /** Covered calls only: the broker's ex-dividend date against the trade -- between today and expiry,
   *  after it, already past (the next not posted) or no date. Null for a put, and on a list built
   *  before the state was recorded (2026-10-21), which carries only `exDividendInTrade`. */
  exDividend: IncomeExDividend | null;
  exDividendDate: string | null;
  /** `leveraged`, `inverse` or `volatility` for a declared daily-reset fund; null otherwise, and on a
   *  list built before the badge existed. */
  leveraged: string | null;
  /** Whether the trade fits the account, as manage judged it for the session (`candidates.screen_fit`):
   *  a short put within the buying power available, a covered call on an uncovered 100-share lot.
   *  null when unjudged -- no evaluation for the session, or a strike manage did not price. */
  fit: boolean | null;
  /** Whole dollars one contract ties up, manage's figure for the account it judged (`screen_fit`): the
   *  strike less the credit on a cash account, the Reg T requirement on margin. Short puts only; null
   *  when unjudged. */
  cashNeeded: number | null;
  /** The trade after its opening fee; null on a list built before version 6, or with no working price. */
  trade: IncomeTradeTerms | null;
  /** Made by manage for this trade; null on a day with none. */
  exitPlan?: ExitPlan | null;
  /** The session's DCF estimate (income-lists version 3, 2026-10-27; `types/valuation.ts`): a model
   *  estimate of value, tested 2018-26 with no edge, shown beside the row and never ordering the list. */
  fair: FairValueFields | null;
}

export interface IncomeListPayload {
  /** What a plan's risk is read against; null with no evaluation that day. */
  planAccount?: PlanAccount | null;
  refresh?: ListRefresh | null;
  list: IncomeList;
  /** The session shown; null when no list has been built. */
  day: string | null;
  /** Every built session, newest first. */
  days: string[];
  builtAt: string | null;
  chainTakenAt: string | null;
  chainComplete: boolean | null;
  chainProblem: string | null;
  /** Names the chain reading held; rows are the ones a strike could be picked for. */
  names: number;
  /** Why a name has no row, by reason. */
  dropped: Record<string, number>;
  /** The deltas the builder picked at, as it recorded them. */
  targetDelta: number | null;
  rows: IncomeListRow[];
  /** What `fit` was judged against: manage's evaluation of the same session; null with none. */
  fitBasis: { session: string; availableBp: number | null; basis: string | null; account: string | null } | null;
}

/**
 * Our own credit-spread list (`technicals` `creditspreads.py`, income-lists version 2, 2026-10-24):
 * the chart setups' fresh entries as spreads on the 30-45 day monthly. NO TESTED EDGE: no
 * setup passed item 17 after costs. Prices are per share at the working price, a credit +.
 */

/** One contract held to expiry, whole dollars after its opening fee (technicals
 *  `creditspreads.trade_terms`); closing early or being assigned is not in it. */
export interface CreditSpreadTerms {
  feeOpen: number;
  netCredit: number;
  /** The most it can lose, as a size: +. */
  maxLoss: number;
  /** The width less the credit, before the fee: what a broker holds. */
  margin: number;
  breakeven: number;
  /** Dollars at risk for each dollar of credit kept; null with none kept. */
  riskPerCredit: number | null;
}

/** One spread: the short against one long. Per share, except `grossCredit`, `grossLoss` and `trade`. */
export interface CreditSpreadPrice {
  long: number;
  longDelta: number;
  width: number;
  /** Working credit: halfway between the mid and the natural fill. */
  credit: number;
  creditMid: number;
  /** credit ÷ width, a fraction. */
  creditWidth: number | null;
  /** width − credit. */
  maxLoss: number;
  /** credit ÷ max loss, a fraction. */
  creditMaxLoss: number | null;
  /** The leg bars' verdict on the spread as one order; null when unjudged. */
  passes: boolean | null;
  /** Whole contract, before fees: what a list built before version 7 has. */
  grossCredit: number;
  grossLoss: number;
  /** After the opening fee; null on a list built before version 7. */
  trade: CreditSpreadTerms | null;
  /** Made by manage for this trade; null on a day with none. */
  exitPlan?: ExitPlan | null;
}

/** The option sold. `probPast` is a model's chance of ending past its strike, not its delta; null on a
 *  list built before version 7. */
export interface CreditSpreadShort {
  strike: number;
  delta: number;
  iv: number;
  bid: number | null;
  ask: number | null;
  probPast: number | null;
}

/** A width the table declares: n listed strikes beyond the short, or a share of the 1-SD move. */
export interface CreditSpreadWidth {
  unit: "strikes" | "move";
  size: number;
  /** Null when the chain does not reach that width, or it does not price. */
  price: CreditSpreadPrice | null;
}

export interface CreditSpreadSignal {
  setup: string;
  /** The close the setup entered on. */
  date: string;
  /** Sessions since that close; 0 is the last. */
  ago: number;
}

export interface CreditSpreadRow {
  symbol: string;
  type: string | null;
  spread: "put" | "call";
  setups: string[];
  signals: CreditSpreadSignal[];
  /** The name signals both sides at once. */
  conflict: boolean;
  spot: number;
  expiry: string;
  dte: number;
  /** One standard deviation to expiry, in dollars; null without a vol. */
  move: number | null;
  short: CreditSpreadShort;
  /** The user's rule: the widest long giving the rule's credit share of the width (30-40% since 2026-11-07); null when none does. */
  pick: CreditSpreadPrice | null;
  /** The fallback when no monthly fell inside the studied 30-45 day window: "28-63" (2026-12-18), or
   * "45-60" in an older file. */
  window: "30-45" | "28-63" | "45-60";
  /** Each selection's pick for this row (2026-10-25): its own short and spread, or null when the row
   *  is not that selection's kind or the chain does not reach. Absent on a list built before them. */
  selections?: Record<string, CreditSpreadSelectionPick | null>;
  widths: CreditSpreadWidth[];
  earnings: IncomeEarnings;
  earningsDate: string | null;
  earningsEstimated: boolean | null;
  /** Call spreads only; null for a put spread. */
  exDividend: IncomeExDividend | null;
  exDividendDate: string | null;
  leveraged: string | null;
  /** The session's DCF estimate (version 3); null on a list built before it. */
  fair: FairValueFields | null;
}

export interface CreditSpreadSelectionPick {
  short: CreditSpreadShort;
  price: CreditSpreadPrice;
}

export interface CreditSpreadSelection {
  id: string;
  label: string;
  rule: string;
}

export interface CreditSpreadPayload {
  /** What a plan's risk is read against; null with no evaluation that day. */
  planAccount?: PlanAccount | null;
  refresh?: ListRefresh | null;
  day: string | null;
  days: string[];
  builtAt: string | null;
  chainTakenAt: string | null;
  chainComplete: boolean | null;
  chainProblem: string | null;
  names: number;
  dropped: Record<string, number>;
  /** False for a session built before the list existed (version 1) or without the history store. */
  built: boolean;
  rule: {
    shortDelta: number | null;
    creditShare: [number, number] | null;
    recentSessions: number | null;
    tested: string | null;
    /** The most one spread may lose before the page hides it, dollars; null when the file names none. */
    maxLoss: number | null;
    /** The rules the tab can read the rows by, in the builder's order. */
    selections: CreditSpreadSelection[];
  };
  rows: CreditSpreadRow[];
}

/** One jade lizard form (technicals `jadelizards.py`): per share at the working price unless noted;
 *  max loss and cash secured are whole-position dollars for one contract. */
export interface JadeLizardLeg {
  option: string | null;
  strike: number;
  right: "P" | "C";
  /** Signed quantity per unit: -1 sold, +1 bought. */
  qty: number;
  bid: number | null;
  ask: number | null;
}

/** One contract held to expiry, whole dollars after its opening fee (technicals
 *  `jadelizards.trade_terms`); closing early or being assigned is not in it. */
export interface JadeLizardTerms {
  feeOpen: number;
  netCredit: number;
  /** The most it can lose, as a size: +. */
  maxLoss: number;
  /** The buying power it uses, before the fee. */
  hold: number;
  /** The P&L with the share over both calls, signed: under zero where the credit does not cover width and fee. */
  keptAbove: number;
  breakeven: number;
  /** Null unless it loses above the calls. */
  breakevenHigh: number | null;
  /** [share price, P&L] where the line turns, lowest first. */
  points: Array<[number, number]>;
}

export interface JadeLizardForm {
  /** Null for the cash-secured form. */
  putLong: number | null;
  putWidth: number | null;
  callShort: number;
  callLong: number;
  callWidth: number;
  credit: number;
  creditMid: number | null;
  creditNatural: number | null;
  maxLoss: number;
  /** The put's strike x 100; null for the put-spread form. */
  cashSecured: number | null;
  /** The cash-secured form's hold: (strike - credit + call width) x 100, as the broker holds it in
   *  an IRA; null for the put-spread form, whose hold is its max loss. */
  cashRequired: number | null;
  breakevenLow: number;
  /** Always null: before fees the credit covers the call width. `trade` has the one after them. */
  breakevenHigh: number | null;
  passes: boolean | null;
  legs: JadeLizardLeg[];
  /** Whole contract, before fees: what a list built before version 8 has. */
  grossCredit: number;
  grossAbove: number;
  /** After the opening fee; null on a list built before version 8. */
  trade: JadeLizardTerms | null;
  /** Made by manage for this trade; null on a day with none. */
  exitPlan?: ExitPlan | null;
}

export type JadeLizardFormName = "classic" | "defined";

export interface JadeLizardRow {
  symbol: string;
  type: string | null;
  spot: number;
  expiry: string;
  dte: number;
  window: string | null;
  shortPut: {
    strike: number;
    option: string | null;
    delta: number;
    bid: number | null;
    ask: number | null;
    /** From version 8: its own volatility, and the model's chance of ending under the strike. */
    iv: number | null;
    probPast: number | null;
  };
  classic: JadeLizardForm;
  defined: JadeLizardForm | null;
  earnings: IncomeEarnings;
  earningsDate: string | null;
  earningsEstimated: boolean | null;
  fair: FairValueFields | null;
  leveraged: string | null;
  /** manage's choice for the sized account; null when no evaluation judged the row. */
  accountForm: JadeLizardFormName | null;
  /** The cash-secured hold manage judged the account against; null unjudged or on margin. */
  accountBp: number | null;
}

export interface JadeLizardPayload {
  /** What a plan's risk is read against; null with no evaluation that day. */
  planAccount?: PlanAccount | null;
  refresh?: ListRefresh | null;
  day: string | null;
  days: string[];
  builtAt: string | null;
  chainTakenAt: string | null;
  chainComplete: boolean | null;
  chainProblem: string | null;
  names: number;
  dropped: Record<string, number>;
  /** False for a session built before the list existed (before version 4). */
  built: boolean;
  /** The account the rows are sized to: its masked name, basis and available buying power. */
  account: { name: string | null; basis: string | null; availableBp: number | null } | null;
  rule: { putDelta: number | null; maxLoss: number | null; tested: string | null };
  rows: JadeLizardRow[];
}

/** The debit-spread list (`packages/technicals` `debitspreads.py`, list version 5): the chart setups'
 *  fresh entries bought as verticals on names whose own IV rank is low. Debits are per share at the
 *  working price, stored positive; max loss and max profit are whole-position dollars for one contract. */
export interface DebitSpreadLeg {
  strike: number;
  delta: number;
  bid: number | null;
  ask: number | null;
}

/** One contract held to expiry, whole dollars after its opening fee (technicals
 *  `debitspreads.trade_terms`); closing early is not in it. */
export interface DebitSpreadTerms {
  feeOpen: number;
  /** The debit and the fee, the most it can lose, as a size: +. */
  cost: number;
  maxProfit: number;
  /** Dollars it can make for each dollar it costs. */
  profitPerDollar: number;
  breakeven: number;
  /** How far the share must go to break even, a fraction of its price the spread's way. */
  move: number;
  /** The chance of ending past the strike sold, by the option's own price. */
  probPast: number | null;
}

export interface DebitSpreadWidth {
  short: DebitSpreadLeg;
  width: number;
  debit: number;
  debitMid: number | null;
  debitNatural: number | null;
  rewardRisk: number;
  breakeven: number;
  maxLoss: number;
  maxProfitDollars: number;
  passes: boolean | null;
  /** Null on a list built before version 9: the figures above are before the fee. */
  trade: DebitSpreadTerms | null;
  /** Made by manage for this trade; null on a day with none. */
  exitPlan?: ExitPlan | null;
}

export interface DebitSpreadRow {
  symbol: string;
  type: string | null;
  spread: "call" | "put";
  setups: string[];
  signals: CreditSpreadSignal[];
  conflict: boolean;
  spot: number;
  expiry: string;
  dte: number;
  window: string | null;
  ivRank: number;
  ivRankSource: string | null;
  ivRankDate: string | null;
  /** Fractions, shown and never a gate. */
  ivIndex: number | null;
  hv30: number | null;
  long: DebitSpreadLeg;
  /** Every width paying the reward floor, narrowest first. */
  widths: DebitSpreadWidth[];
  earnings: IncomeEarnings;
  earningsDate: string | null;
  earningsEstimated: boolean | null;
  /** Null on a put spread, whose short leg is a put. */
  exDividend: IncomeExDividend | null;
  exDividendDate: string | null;
  leveraged: string | null;
  fair: FairValueFields | null;
}

/** What manage says one debit spread may cost on the account (`debit_spread_budget`). */
export interface DebitSpreadAccount {
  name: string | null;
  capPct: number | null;
  availableBp: number | null;
  /** Null when net liq or buying power is unknown. */
  dollars: number | null;
}

export interface DebitSpreadPayload {
  /** What a plan's risk is read against; null with no evaluation that day. */
  planAccount?: PlanAccount | null;
  refresh?: ListRefresh | null;
  day: string | null;
  days: string[];
  builtAt: string | null;
  chainTakenAt: string | null;
  chainComplete: boolean | null;
  chainProblem: string | null;
  names: number;
  dropped: Record<string, number>;
  /** False for a session built before the list existed (before version 5). */
  built: boolean;
  /** Null when no evaluation judged the session. */
  account: DebitSpreadAccount | null;
  /** Where nothing on this session fits its account: the newest earlier session where something did. */
  lastFit: string | null;
  rule: {
    recentSessions: number | null;
    ivRankMax: number | null;
    longDelta: number | null;
    /** The furthest short the widths run to. */
    shortDelta: number | null;
    minReward: number | null;
    tested: string | null;
  };
  rows: DebitSpreadRow[];
}
