/**
 * The daily position-management evaluation (packages/manage), as the Live page's `manage` tab reads
 * it. Every verdict, level and evidence grade here is computed by the package; the console only shows
 * them. Money is whole-position dollars, signed cash flow, and every P&L is a mark P&L GROSS of fees.
 */

import type { ManageTimeSpreads } from "./timeSpreads.js";

export type ManageAction =
  "ROLL_FOR_CREDIT" | "CLOSE" | "TAKE_PROFIT" | "ROLL_OR_CLOSE" | "CLOSE_LEGS" | "REVIEW" | "SETTLES" | "HOLD" | "LADDER";

export interface ManageFired {
  rule: string;
  action: ManageAction;
  confidence: number | null;
  /** The rule's evidence grade (manage's EVIDENCE_GRADES); null on a hold, and on an evaluation
   *  written before grades, which carries `confidence` instead. */
  evidence: string | null;
  reason: string;
  legs: string[] | null;
}

export interface ManageLeg {
  label: string;
  quantity: number;
  expiration: string | null;
  dte: number | null;
  openPrice: number | null;
  mid: number | null;
  /** Short leg: share of its premium given up. Long leg: its return. */
  capture: number | null;
  delta: number | null;
  iv: number | null;
  /** Where the IV came from (packages/manage `_legs`, 2026-10-21): solved from the leg's own `mid`,
   *  the `broker`'s (a wide quote, and only where it reprices inside it), or `unpriceable` (no vol
   *  prices the mid under the model, so the leg is unmodelled). Null: no IV was solved. */
  ivSource: "mid" | "broker" | "unpriceable" | null;
  /** The dividend yield the leg is modelled at (2026-11-07): the name's dividends gone ex in the year
   *  over today's price. Null on a share leg or an evaluation from before it was carried. */
  divYield: number | null;
  /** Where the yield came from: `history` (the snapshot's dividend record) or `none` (no record for
   *  the name, priced at 0). Null as `divYield`. */
  divSource: "history" | "none" | null;
  /** The snapshot's flag for a wide market on this leg; null on an evaluation that did not carry it. */
  wide: boolean | null;
}

export interface ManageOrder {
  legs: Array<{ side: string; quantity: number; leg: string; mid: number | null }>;
  /** Signed cash flow of the close: + received, - paid. */
  net: number | null;
  netPrice: number | null;
  netSide: "cr" | "db" | null;
}

/** One ladder lot, marked at the bid, before fees. */
export interface ManageLadderHoldingLot {
  positionId: string | null;
  bought: string | null;
  shares: number | null;
  cost: number | null;
  target: number | null;
  /** The sell to close working on the lot; null when none is. */
  sell: { limitPrice: number | null; state: string | null } | null;
  pnl: number | null;
  /** (target − bid) ÷ bid. */
  toTarget: number | null;
}

export interface ManageLadderHolding {
  lots: ManageLadderHoldingLot[];
  shares: number | null;
  cost: number | null;
  pnl: number | null;
  mark: number | null;
  /** "bid", or "closing bid" when the leg had none and the last session's closing bid stands in. */
  markSource: string | null;
  /** When the closing bid was recorded; null for a live bid. */
  markAt: string | null;
  nextTarget: number | null;
  toNext: number | null;
  brokerShares: number | null;
  mismatch: string | null;
}

/** One order in a trade's broker order chain: the opening, then every roll or adjustment. */
export interface ManageChainOrder {
  date: string;
  role: "open" | "roll" | "close" | "add" | string;
  /** Signed cash flow: + received. */
  net: number | null;
  netPrice: number | null;
  netSide: "cr" | "db" | null;
  fees: number | null;
  legs: string[];
}

export interface ManageLevel {
  /** The trade's whole-position value at which the rule fires. */
  closeValue: number | null;
  netPrice: number | null;
  netSide: "cr" | "db" | null;
  basis?: string | null;
}

export interface ManageTrade {
  /** The trade's stable ID (packages/manage `tradeids.py`), `<NAME>-<YYMMDD>-<n>`: kept through rolls
   * and other trades on the name. An evaluation written before it carries the old `XYZ#n` label. */
  tradeId: string;
  /** True when the trade has no order chain yet, so its ID (`<NAME>-open-<hash>`) changes once its
   * orders are known. */
  tradeIdProvisional: boolean;
  /** Stable IDs folded into this one (a join made one trade of two); the older ID is kept. */
  mergedIds: string[];
  underlying: string;
  spot: number | null;
  /** `directional`: opened near even money (a super bear or bull, a risk reversal), judged on risk. */
  kind: "credit" | "debit" | "directional" | "risk-judged" | null;
  /** The trade's shape, named by packages/manage (super bear, jade lizard, diagonal, ...). */
  shape: string | null;
  intent: string | null;
  /** The question this trade is asked about its intent, or null where it has none. */
  intentAsk: ManageIntentAsk | null;
  note: string | null;
  cost: number | null;
  value: number | null;
  pnlGross: number | null;
  /** Gross less the chain's recorded fees; null when the basis came from the open legs (no fee record). */
  pnlNet: number | null;
  fees: number | null;
  /** `order_chain`: the broker's chain set the basis. `open_legs`: no reconciled chain, open legs only. */
  basis: "order_chain" | "open_legs" | "ladder" | null;
  chain: { orders: ManageChainOrder[]; cash: number | null; fees: number | null; rolls: number } | null;
  /** The ladder's shares, read lot by lot from its own ledger (manage's ladderlots.py); null otherwise. */
  ladder: ManageLadderHolding | null;
  /** On a shares trade beside a ladder holding of the same name: the broker's count against the ladder's. */
  ladderMismatch: string | null;
  /** Credit trade: share of the credit kept. Debit trade: return on the debit. */
  capture: number | null;
  nearestShortExpiry: string | null;
  nearestShortDte: number | null;
  action: ManageAction;
  confidence: number | null;
  /** The rule's evidence grade (manage's EVIDENCE_GRADES); null on a hold, and on an evaluation
   *  written before grades, which carries `confidence` instead. */
  evidence: string | null;
  rule: string | null;
  reason: string;
  /** The verdict in plain English, written by packages/manage from the same numbers. */
  explanation: string | null;
  agreeing: string[];
  conflicts: string[];
  /** For a credit roll: the close rules it is offered in place of. */
  replaces: string[];
  /** A proposed credit roll (naked short puts). The credit is MODELLED; confirm it on the live quote. */
  roll: { expiration: string; strike: number; credit: number | null; net: number | null; legs: string[] } | null;
  fired: ManageFired[];
  legs: ManageLeg[];
  /** What the trade was opened for: signed cash flow (a credit received is +) and the net price. */
  opening: { net: number | null; netPrice: number | null; netSide: "cr" | "db" | null } | null;
  order: ManageOrder | null;
  takeProfit: ManageLevel | null;
  stop: ManageLevel | null;
  timeExit: string | null;
  /** `days` is null when the evaluation did not count them: never a made-up zero. */
  earnings: { date: string; days: number | null; timeOfDay: string | null; beforeNearestShortExpiry: boolean } | null;
  exDividend: { date: string; days: number | null } | null;
  /** Modelled at the nearest expiry (Black-Scholes at each leg's own IV); never a tradable price. */
  profile: {
    horizon: string | null;
    maxLossFromOpen: number | null;
    downsideFromNow: number | null;
    upsideFromNow: number | null;
    unboundedLow: boolean;
  } | null;
  /** An earnings trade (packages/manage `earnings_trade`): put on to hold through a report. */
  earningsTrade: { report: string; timeOfDay: string | null; leadDays: number | null; passed: boolean } | null;
  /** Before the call, the rules that would have acted and are waiting for it. */
  heldForEarnings: ManageFired[];
  /** The wheel rules' notes, one per wheel cycle holding this trade's legs (`trade.wheel`); null on a
   *  trade no cycle holds, and on an evaluation written before the wheel rules (2026-10-20). */
  wheel: ManageWheelNote[] | null;
  /** The PMCC rules' summary of the PMCC whose short this trade holds (`trade.pmcc`), or the error
   *  that stopped them; null on any other trade and on an evaluation written before the PMCC view. */
  pmcc: ManagePmccNote | null;
}

/* ------------------------------------------------------------------ the PMCC view (pmcc.py) */

/** What the PMCC rules read, as the trade holding the short carries it. */
export interface ManagePmccNote {
  underlying: string | null;
  long: string | null;
  short: string | null;
  recognized: boolean | null;
  recognizedBy: string | null;
  reconciled: boolean | null;
  widthPasses: boolean | null;
  pnlIfAssigned: number | null;
  assignmentExposed: boolean | null;
  rollLong: string[];
  error: string | null;
}

/** The long call standing in for the shares. Prices per share. */
export interface ManagePmccLong {
  symbol: string;
  leg: string;
  strike: number | null;
  expiration: string | null;
  dte: number | null;
  quantity: number | null;
  mid: number | null;
  opened: string | null;
  daysAtEntry: number | null;
  deltaAtEntry: number | null;
  /** Why the delta at entry is unknown, when it is. */
  deltaAtEntryWhy: string | null;
  entryFills: Array<{
    date: string | null;
    price: number | null;
    close: number | null;
    divYield: number | null;
    iv: number | null;
    delta: number | null;
    /** "recorded" (from the first full snapshot after the fill) or "close" (the entry day's close);
     * null on an evaluation written before the record. */
    basis: "recorded" | "close" | null;
    /** A recorded fill's: seconds from the fill to the snapshot, and the delta at a two-standard-
     * deviation move of the underlying over them, either way. */
    gapSeconds: number | null;
    deltaLow: number | null;
    deltaHigh: number | null;
  }>;
  delta: number | null;
  intrinsic: number | null;
  extrinsic: number | null;
  /** Extrinsic as a fraction of the long's mid. */
  extrinsicShare: number | null;
  /** Why manage says roll the long (days left, delta floor); empty when it does not. */
  roll: string[];
  rollDeltaUnknown: boolean | null;
}

/** The short call written against the long. Prices per share. */
export interface ManagePmccShort {
  symbol: string;
  leg: string;
  strike: number | null;
  expiration: string | null;
  dte: number | null;
  quantity: number | null;
  mid: number | null;
  openPrice: number | null;
  tested: boolean | null;
  intrinsic: number | null;
  extrinsic: number | null;
  /** N(d2): the chance of finishing in the money. */
  probItm: number | null;
  band: ManageWheelBand | null;
  bandMissing: string | null;
  beyondBand: { fixed: boolean | null; byExpiry: boolean | null } | null;
  assignment: {
    nearZero: boolean | null;
    dividend: boolean | null;
    exposed: boolean | null;
    why: string | null;
    exDividendDate: string | null;
    dividendAmount: number | null;
  };
  /** `past`: the date is a report already out (the broker lists the last one until the next); null when no date, or on an evaluation from before manage said. */
  earnings: { date: string | null; inside: boolean | null; past: boolean | null; why: string | null };
}

/** The strategy's width check, as manage judged it. Money is whole-position dollars. */
export interface ManagePmccWidth {
  /** Short strike less long strike, per share. */
  width: number | null;
  netCost: number | null;
  netCostPerShare: number | null;
  /** "linked orders", or "open_legs" when the orders do not reconcile. */
  basis: string | null;
  passes: boolean | null;
  /** Net cost per share over the width; null before 2026-11-04 or with no cost to judge. */
  costShare: number | null;
  /** The share over which a passing check is flagged thin (0.75); null before 2026-11-04. */
  warnShare: number | null;
  /** Manage's flag: passes, but the cost is over `warnShare` of the width. Null = not judged. */
  thin: boolean | null;
  pnlIfAssigned: number | null;
  pnlIfAssignedNet: number | null;
  assumes: string | null;
}

/** One call sold against the long, with its cash (signed, + received) and how it ended. */
export interface ManagePmccShortSold {
  symbol: string;
  leg: string;
  sold: string | null;
  soldPrice: number | null;
  cash: number | null;
  fees: number | null;
  status: string | null;
}

/** One roll of the short, priced on a quoted expiry and judged by check-roll. Prices per share. */
export interface ManagePmccRoll {
  expiration: string | null;
  open: ManageWheelQuote | null;
  delta: number | null;
  closePrice: number | null;
  /** Per share, signed: + a net credit. */
  net: number | null;
  legs: string[];
  check: ManageWheelRollCheck | null;
  checkError: string | null;
}

/** One name whose calls have a PMCC's shape, recognised or not (`account.pmcc.positions[]`). */
export interface ManagePmccPosition {
  underlying: string;
  recognized: boolean | null;
  /** Which of the three manage decided: a PMCC, a diagonal, or unknown (not yet decided: the delta at
   * entry could not be solved). Null on an evaluation written before the field. */
  recognition: "pmcc" | "diagonal" | "unknown" | null;
  /** The call time spread's structure: a calendar sells the long's own strike, a diagonal a higher one.
   *  Null on an evaluation written before the field. */
  structure: "calendar" | "diagonal" | null;
  recognizedBy: string | null;
  intent: string | null;
  /** Where the intent came from: set on this long's contract (`trades`) or on the name (`positions`);
   * null when none is set or on an evaluation written before the field. */
  intentSource: "contract" | "symbol" | null;
  /** The `trades` key that would set this PMCC's intent: the long's contract. */
  intentKey: string | null;
  reconciled: boolean | null;
  problems: string[];
  spot: number | null;
  long: ManagePmccLong;
  short: ManagePmccShort;
  width: ManagePmccWidth;
  shorts: ManagePmccShortSold[];
  orders: string[];
  /** The chain's first long's purchase, which its money and shorts run from (earlier than `long.opened`
   * after a roll). */
  chainSince: string | null;
  /** The longs a confirmed two-order roll stitched on (`trades.<LONG>.continues`), newest first. */
  continued: string[];
  /** A long call sold close to this long's purchase that nothing links: possibly a roll in two orders,
   * whose cash the chain leaves out until it is confirmed. */
  possibleRoll: { symbol: string; leg: string; closed: string } | null;
  /** What the position has made, net: every linked order's cash and fees, with both legs at their marks.
   *  Null where the orders do not reconcile or a figure is missing. */
  net: number | null;
  netCash: number | null;
  fees: number | null;
  longCost: number | null;
  premiums: number | null;
  skateYield: { value: number | null; capped: boolean | null; basis: string | null } | null;
  /** Priced only for a recognised, reconciled PMCC whose width fails or whose short is exposed. */
  rolls: {
    candidates: ManagePmccRoll[];
    why: string | null;
    quotedExpiries: string[];
    /** When the income reading was taken (its quotes price any expiry the roll-out chains lack). */
    quotedAt: string | null;
    /** When this session's roll-out chains were read, where the snapshot has them for the name; the
     *  candidates are priced on them first. Null: every candidate is on the income reading. */
    chainsTakenAt: string | null;
  } | null;
  tradeIds: string[];
}

/** The ruleset's PMCC recognition limits (`pmcc.recognize`), from the evaluation's own rules. The
 *  day limits are an evaluation's from before 2026-11-04 only (null since: neither leg's days left
 *  decides a PMCC under the standard definition). */
export interface ManagePmccRecognize {
  entryMinDelta: number | null;
  minLongDays: number | null;
  maxShortDays: number | null;
}

/** The account's PMCC view (`account.pmcc`). */
export interface ManagePmcc {
  positions: ManagePmccPosition[];
  underlyingHistoryError: string | null;
  bandsMissing: string | null;
  /** Why the account has no view (not the designated account, no history, the view failed). */
  error: string | null;
  /** Null where the evaluation embeds no ruleset: the empty state then names no number. */
  recognize: ManagePmccRecognize | null;
}

/* ------------------------------------------------------------------ the wheel view (wheel.py) */

/** One quoted strike on the roll's later expiry, per share. */
export interface ManageWheelQuote {
  strike: number | null;
  bid: number | null;
  ask: number | null;
  mid: number | null;
}

/** check-roll's verdict on one wheel roll (packages/manage `rollcheck.check`). */
export interface ManageWheelRollCheck {
  verdict: string | null;
  /** Whole-position dollars, signed: + received. */
  credit: number | null;
  maxLossBefore: number | null;
  maxLossAfter: number | null;
  shapeBefore: string | null;
  shapeAfter: string | null;
  problems: string[];
  notes: string[];
  after: string[];
}

/** One priced roll: buy the short back at `closePrice`, sell `open` on `expiration`. Prices per share. */
export interface ManageWheelRoll {
  closePrice: number | null;
  open: ManageWheelQuote | null;
  /** Per share, signed: + a net credit. */
  net: number | null;
  expiration: string | null;
  legs: string[];
  check: ManageWheelRollCheck | null;
  checkError: string | null;
}

/** A tested short's two rolls out in time, each null with why when the chain cannot price it. */
export interface ManageWheelRolls {
  leg: string;
  expiration: string | null;
  /** When the quotes the roll is priced on were taken: the roll-out chains' read, or the income reading's. */
  quotedAt: string | null;
  /** `roll-out chains` when priced on this session's chains for the name; null on the income reading. */
  source: string | null;
  /** The roll-out expiries looked at, nearest first, and whether each priced the net-zero roll. */
  considered: Array<{ expiration: string | null; netZero: boolean | null }>;
  why: string | null;
  netZero: ManageWheelRoll | null;
  netZeroWhy: string | null;
  premiumGambit: ManageWheelRoll | null;
  premiumGambitWhy: string | null;
}

/** After an assignment, the covered call the skate call band names. */
export interface ManageWheelNextLeg {
  strike: number | null;
  band: number | null;
  bandKind: string | null;
  expiration: string | null;
  why: string | null;
  quote: ManageWheelQuote | null;
  /** When the income reading that quotes it was taken; null on an evaluation before 2026-10-21. */
  quotedAt: string | null;
  contracts: number | null;
  belowWheelBasis: boolean | null;
}

/** What the wheel rules read for one cycle on one trade. An unreconciled cycle carries `problems`
 *  and no take profit, rolls or next leg: no wheel rule judged it. */
export interface ManageWheelNote {
  underlying: string;
  start: string | null;
  status: string | null;
  problems: string[] | null;
  takeProfit: Array<{ leg: string; mid: number | null; btcPrice: number | null; source: string | null; hit: boolean | null }> | null;
  rolls: ManageWheelRolls[] | null;
  nextLeg: ManageWheelNextLeg | null;
}

/** The skate band for a short's expiry, moved to today's price. Levels are per share. */
export interface ManageWheelBand {
  day: string | null;
  shift: number | null;
  fixed: number | null;
  byExpiry: number | null;
}

export interface ManageWheelResting {
  orderId: string | null;
  status: string | null;
  price: number | null;
  quantity: number | null;
  timeInForce: string | null;
  legs: number | null;
}

/** Today's check of one short a running cycle holds. `tested` is manage's flag, never re-derived. */
export interface ManageWheelCheck {
  leg: string;
  symbol: string;
  right: string | null;
  strike: number | null;
  expiration: string | null;
  dte: number | null;
  quantity: number | null;
  spot: number | null;
  mid: number | null;
  openPrice: number | null;
  wide: boolean | null;
  tested: boolean | null;
  intrinsic: number | null;
  extrinsic: number | null;
  /** Whole-position dollars of extrinsic value left. */
  extrinsicDollars: number | null;
  band: ManageWheelBand | null;
  bandMissing: string | null;
  beyondBand: { fixed: boolean | null; byExpiry: boolean | null } | null;
  restingBtc: ManageWheelResting[];
  btcPrice: number | null;
  markAtOrUnderBtc: boolean | null;
}

/** One wheel cycle (packages/manage `wheel._accounting`). Cash is whole-position dollars, signed (+
 *  received); bases and breakeven are per share; fees are signed as the broker writes them (−). */
export interface ManageWheelCycle {
  underlying: string;
  /** "waiting" (2026-11-04): flat at a loss, nothing held, until the next put continues it. */
  status: "open" | "waiting" | "complete" | "unreconciled" | string;
  reconciled: boolean | null;
  problems: string[];
  flat: boolean | null;
  start: string | null;
  /** False when shares predate the history: the cycle began earlier than `start`. */
  startKnown: boolean | null;
  end: string | null;
  days: number | null;
  assignments: number | null;
  calledAway: number | null;
  shares: number | null;
  /** False when shares predate the history: no tax basis, no wheel basis, no stock P&L. */
  basisKnown: boolean | null;
  lots: Array<{ date: string | null; shares: number | null; price: number | null; source: string | null }>;
  openOptions: Array<{ symbol: string; leg: string; quantity: number | null }>;
  /** Every option contract the cycle traded, open or closed: what makes a leg a wheel leg. Empty from
   *  an evaluation written before manage listed them. */
  contracts: string[];
  credits: number | null;
  debits: number | null;
  netCash: number | null;
  fees: number | null;
  netPremium: number | null;
  dividends: number | null;
  taxBasis: number | null;
  wheelBasis: number | null;
  breakeven: { price: number | null; basis: string | null } | null;
  optionPnl: { realised: number | null; unrealised: number | null };
  stockPnl: { realised: number | null; unrealised: number | null };
  pnlNet: number | null;
  skateYield: { value: number | null; capped: boolean | null; capital: number | null; basis: string | null } | null;
  events: Array<{ date: string | null; what: string; legs: string[]; cash: number | null; fees: number | null }>;
  today: ManageWheelCheck[];
  /** The evaluated trades holding this cycle's legs (a finished cycle holds none). */
  tradeIds: string[];
}

/** The account's wheel view (`account.wheel`). */
export interface ManageWheel {
  cycles: ManageWheelCycle[];
  /** Deliveries no option explains, and assignments with no share row. */
  flagged: Array<{ underlying: string; date: string | null; kind: string; row: string | null }>;
  /** Per name, history rows that moved outside any cycle. */
  outside: Record<string, string[]>;
  /** Cash-settled index names left out of the view (no shares are delivered); empty before 2026-11-04. */
  leftOut: string[];
  /** The wheel's names, each with a cycle: the wheel tab shows these and no other. Null before 2026-11-05. */
  names: string[] | null;
  bandsDay: string | null;
  bandsMissing: string | null;
  /** Short puts the wheel could hold whose name has no intent yet (manage's `intent_candidates`).
   * Empty before 2026-11-12. */
  intentCandidates: ManageIntentCandidate[];
  /** Why the account has no view (not the designated account, no history, the view failed). */
  error: string | null;
}

/**
 * What a trade is asked about its intent (manage's `intent_ask`), everything a surface needs to put the
 * question and write the answer: the options, the verdict under each (a put only), manage's suggestion
 * and why, and where an answer is written. `scope` says how: "trade" and "contract" are answered on the
 * position (the console's one narrow write); "name" is a put whose ID is still provisional, answered on
 * its name in Config. The console works out none of it.
 */
export interface ManageIntentAsk {
  kind: "wheel" | "pmcc";
  /** No operator intent applies yet. */
  asked: boolean;
  current: string | null;
  options: string[];
  verdicts: Record<string, ManageVerdictBrief>;
  suggested: string | null;
  evidence: string[];
  note: string | null;
  /** The config key an answer is written at, e.g. "trades.XYZ-261001-1.intent". */
  key: string;
  scope: "trade" | "name" | "contract";
}

/** A verdict as manage stated it. */
export interface ManageVerdictBrief {
  action: string | null;
  rule: string | null;
  reason: string | null;
}

/**
 * One "is this a wheel?" row: a trade of short puts alone that carries no intent (its own, or a name's
 * that describes it). `asWheel` is the same trade judged again as a wheel, so the console shows both
 * verdicts and works out neither.
 */
export interface ManageIntentCandidate {
  tradeId: string | null;
  underlying: string;
  legs: string[];
  contracts: number | null;
  strikes: number[];
  expiration: string | null;
  dte: number | null;
  cashSecured: number | null;
  /** The price a share an assignment would cost, net of the premium kept; null with several strikes. */
  netIfAssigned: number | null;
  /** A report inside the put, else null. */
  earnings: string | null;
  history: { cyclesComplete: number; assignments: number };
  /** False while no reconciled cycle holds the put: marking it changes nothing yet. */
  wheelPath: boolean;
  now: ManageVerdictBrief;
  asWheel: ManageVerdictBrief;
  changes: boolean;
  /** "wheel" when a wheel cycle on the name reconciles to the account: manage's suggestion, never
   * applied. Null when it has none, and on an evaluation written before the field. */
  suggested: string | null;
  /** Why manage suggests it: the name's wheel cycles. Empty when it suggests nothing. */
  evidence: string[];
  /** Set when the name's own intent is for another trade on the name (so this put is asked about). */
  note: string | null;
  /** The config key a choice sets: the trade's own ("trades.XYZ-261001-1.intent"), or the name's
   * ("positions.XYZ.intent") while the trade's ID is still provisional, and on an older evaluation. */
  key: string;
}

/**
 * A band and the reading's place in it, as packages/manage stated them (`portfolio.bands`). The
 * console draws these and never works out a band or "inside" itself; `inside` is null where there
 * was no figure to place.
 */
export interface ManageBand {
  low: number | null;
  high: number | null;
  value: number | null;
  inside: boolean | null;
}

/**
 * What a guidance driver's figure measures, so the page states it in its own unit: `bwd` in benchmark
 * shares, `theta` in dollars a day, and the two shares of the book as fractions (0.30 = 30%).
 */
export type ManageDriverKind = "bwd" | "theta" | "bwd_share" | "theta_share" | "vega_30" | "pnl";

export interface ManageGuidanceFigure {
  kind: ManageDriverKind;
  value: number | null;
}

export interface ManageGuidance {
  rule: string;
  confidence: number | null;
  /** The rule's evidence grade (manage's EVIDENCE_GRADES); null on a hold, and on an evaluation
   *  written before grades, which carries `confidence` instead. */
  evidence: string | null;
  reason: string;
  /** What drives it, largest first: an underlying and its figures, each with its kind. A
   *  concentration driver carries both shares, since either one can be what breached the cap. */
  drivers: Array<{ underlying: string; figures: ManageGuidanceFigure[] }>;
}

export interface ManagePortfolioUnderlying {
  underlying: string;
  beta: number | null;
  bwd: number | null;
  theta: number | null;
  vega30: number | null;
  bwdShare: number | null;
  thetaShare: number | null;
  betaDoubt: string | null;
  /** The name moved one ordinary day (one sigma of its own implied move) the way that hurts it, alone;
   *  null with no IV to read, and absent on an evaluation from before it existed. */
  normalDay?: ManageNormalDay | null;
}

export interface ManageNormalDay {
  movePct: number | null;
  /** The way that hurts it; null where neither does. */
  side: "up" | "down" | null;
  /** The loss, as a positive figure. */
  dollars: number | null;
  pctNetLiq: number | null;
  /** Legs on the name were left out of the figure. */
  partial: boolean;
}

/** One trade's part of the stress loss. */
export interface ManageStressTrade {
  tradeId: string;
  underlying: string;
  shape: string | null;
  expiration: string | null;
  pnl: number | null;
  /** Priced at the broker's mark-implied volatility, since our own model could not price it whole. */
  estimated: boolean;
  /** Legs no model priced: the trade's figure leaves them out. */
  notPriced: string[];
}

/** A cash account's stress: P&L as a share of net liq (signed, `low` the cap) at a benchmark `move`
 *  with IVs up `ivShift`, split by trade. */
export type ManageStressBand = ManageBand & {
  move: number | null;
  ivShift: number | null;
  pnl: number | null;
  leftOut: string[];
  /** The part our model priced and the part estimated; null on an evaluation from before the split. */
  modelled: number | null;
  estimated: number | null;
  /** Worst first; empty on an evaluation from before the split. */
  trades: ManageStressTrade[];
  /** Trades holding a leg nothing priced, by id. */
  notPriced: string[];
  /** The same stress once each of the next expiries' trades is gone and nothing replaces them. */
  after: Array<{ expiration: string; pnl: number | null; value: number | null; trades: number | null; inside: boolean | null }>;
};

export interface ManageHedgeLeg {
  label: string;
  quantity: number;
  bid: number | null;
  ask: number | null;
  mid: number | null;
  delta: number | null;
}

export interface ManageHedgeSuggestion {
  kind: string;
  structure: string | null;
  error: string | null;
  units: number | null;
  legs: ManageHedgeLeg[];
  priceLabel: string | null;
  natural: number | null;
  cash: number | null;
  maxLoss: number | null;
  bwdChange: number | null;
  thetaChange: number | null;
  /** A debit hedge offered past the buying-power cap, which it is exempt from. */
  pastCap: boolean;
  after: {
    bwd: number | null;
    inBand: boolean | null;
    theta: number | null;
    thetaPctNetLiq: number | null;
    breakevenPct: number | null;
    buyingPowerUsedPct: number | null;
  } | null;
}

/** One way to move delta without closing anything (packages/manage `deltaideas.py`). */
export interface ManageDeltaIdea {
  kind: "front_roll" | "untested_side" | "pmcc_roll" | "new_spread" | string;
  /** Null for a new spread, which no held trade owns. */
  tradeId: string | null;
  underlying: string;
  shape: string | null;
  header: string;
  explanation: string;
  /** The order, in sequence: BTC / STC the held legs, then STO / BTO the new ones. */
  legs: Array<{
    action: string;
    quantity: number;
    label: string;
    mid: number | null;
    bid: number | null;
    ask: number | null;
    delta: number | null;
  }>;
  /** Per share, signed: + a credit received. */
  price: number | null;
  natural: number | null;
  /** Whole-position cash, signed. */
  cash: number | null;
  bwdChange: number | null;
  afterBwd: number | null;
  inBandAfter: boolean | null;
  thetaChange: number | null;
  /** Buying power the change ties up (+) or frees (−); null where it is not modelled. */
  buyingPowerChange: number | null;
  /** A front roll's same-strike roll, for comparison: the delta it would move. */
  plainBwdChange: number | null;
  newExpiry: string | null;
  flags: Array<{ key: string; text: string }>;
}

export interface ManageDeltaIdeas {
  bwd: number | null;
  benchmark: string | null;
  band: [number, number] | null;
  inside: boolean;
  /** `pmcc`: a recognised PMCC, whose long delta is what it is held for. */
  drivers: Array<{ tradeId: string | null; underlying: string; shape: string | null; bwd: number | null; pmcc: boolean; reason: string }>;
  add: ManageDeltaIdea[];
  cut: ManageDeltaIdea[];
  /** Every roll in one direction summed; null when there is none. */
  together: Record<"add" | "cut", { ideas: number; bwdChange: number | null; afterBwd: number | null; cash: number | null } | null>;
  unquoted: Array<{ tradeId: string | null; underlying: string; why: string }>;
  error: string | null;
}

export interface ManageHedges {
  target: number | null;
  need: number | null;
  root: string | null;
  expiration: string | null;
  dte: number | null;
  error: string | null;
  suggestions: ManageHedgeSuggestion[];
}

/**
 * Beta-weighted delta and theta summed on our model and on the broker's own greeks, over the same legs
 * with the same betas (`portfolio.broker_check`, snapshot v9). A gap is ours less the broker's.
 */
export interface ManageBrokerCheck {
  legsCompared: number;
  /** Legs only one model priced, left out of both sums. */
  legsLeftOut: string[];
  bwdOurs: number | null;
  bwdBroker: number | null;
  bwdGap: number | null;
  thetaOurs: number | null;
  thetaBroker: number | null;
  thetaGap: number | null;
  underlyings: Array<{ underlying: string; legs: number; bwdGap: number | null; thetaGap: number | null }>;
  /** Legs priced on the broker's IV (a wide quote); null on an evaluation from before the count. */
  legsOnBrokerIv: number | null;
  /** Legs expiring today, summed apart and out of every figure above; null when there are none. */
  expiring: {
    legs: string[];
    bwdOurs: number | null;
    bwdBroker: number | null;
    bwdGap: number | null;
    thetaOurs: number | null;
    thetaBroker: number | null;
    thetaGap: number | null;
  } | null;
}

/** The account read as one book (packages/manage `portfolio.py`). Every figure is modelled. */
export interface ManagePortfolio {
  benchmark: string | null;
  benchmarkSpot: number | null;
  complete: boolean;
  unmodelledLegs: string[];
  noBeta: string[];
  accountKind: { marginOrCash: string | null; typeName: string | null };
  netLiq: number | null;
  bwd: number | null;
  bwdDollarsPer1pct: number | null;
  /** Beta-weighted delta as a multiple of the account (bwd x benchmark spot / net liq), signed: 1.0
   *  moves like an account all in the benchmark. Null on an evaluation from before it existed. */
  leverage: number | null;
  theta: number | null;
  thetaPctNetLiq: number | null;
  /** Theta without the option legs `frontDte` days or less from expiry: what the band, concentration
   *  and the candidates read. Null on an evaluation from before the split (the band then read `theta`). */
  thetaExFront: number | null;
  frontDte: number | null;
  vega30: number | null;
  breakeven: { kind: "short_gamma" | "long_gamma"; points: number | null; pct: number | null } | null;
  expectedMovePct: number | null;
  realisedMove: number | null;
  expectedMove: number | null;
  buyingPowerUsed: number | null;
  buyingPowerUsedPct: number | null;
  stress: Array<{ shock: number; pnl: number | null; pctNetLiq: number | null; leftOut: string[] }>;
  /** The book repriced at a benchmark move with IVs up (time held still); null before it was read. */
  volExpansion: { move: number | null; ivShift: number | null; pnl: number | null; pctNetLiq: number | null } | null;
  /** Every name moved against its own position at once by `sigmas` of its own implied move over
   *  `horizonDays`, not by beta; `names` worst first. Null on an evaluation from before it existed. */
  dispersion: {
    sigmas: number | null;
    horizonDays: number | null;
    pnl: number | null;
    pctNetLiq: number | null;
    names: Array<{ underlying: string; movePct: number | null; side: "up" | "down" | null; pnl: number | null }>;
    leftOut: string[];
  } | null;
  bands: {
    /** `leverage*`: the band and its reading as multiples of the account, null before they existed. */
    delta: ManageBand & { basis: string | null; leverage: number | null; leverageLow: number | null; leverageHigh: number | null };
    /** The dispersion loss against its cap, as signed shares of net liq; null before it existed. */
    dispersion: ManageBand | null;
    theta: ManageBand;
    /** Buying power used against its cap: set by VIX on margin (`basis` "vix"), a flat total on a cash
     *  account or IRA (`basis` "cash"); null on an evaluation from before it existed. `basis` is null
     *  on an evaluation from before the cash caps (the cap was then always VIX's). */
    buyingPower: (ManageBand & { vix: number | null; basis: "cash" | "vix" | null }) | null;
    /** A cash account's short puts at their strikes plus shares held, as a share of net liq; null on
     *  margin. `puts` and `shares` in dollars. */
    stockExposure: (ManageBand & { puts: number | null; shares: number | null }) | null;
    /** A cash account's buying power held by everything but the short puts (their most they can lose);
     *  null on margin. `dollars` in dollars. */
    spreadRisk: (ManageBand & { dollars: number | null }) | null;
    /** Null on margin. */
    cashStress: ManageStressBand | null;
    /** The largest name's normal day against its line, a warning only; null or absent before it existed. */
    nameDay?: (ManageBand & { underlying: string | null; over: string[]; leftOut: string[] }) | null;
  } | null;
  guidance: ManageGuidance[];
  /** The lowest and highest confidence the evaluation's ruleset gives the portfolio rules (theta,
   *  delta, break-even, buying power, concentration); null where the evaluation embeds no ruleset. */
  ruleConfidence: { low: number; high: number } | null;
  /** The evidence grades the evaluation's ruleset gives the portfolio rules, each once; empty
   *  before grades (the caption then falls back to `ruleConfidence`). */
  ruleEvidence: string[];
  underlyings: ManagePortfolioUnderlying[];
  hedges: ManageHedges | null;
  /** The direction card's ideas; null on an evaluation from before them or with them turned off. */
  deltaIdeas: ManageDeltaIdeas | null;
  vix: number | null;
  scenarios: ManageScenarios | null;
  /** Ideas for reshaping the book (packages/manage `ideas.py`), shown under the risk matrix; empty on
   *  an evaluation from before them. */
  ideas: ManageIdea[];
  ladder: ManageLadder | null;
  candidates: ManageCandidates | null;
  /** The time-spread scanner's rows sized to the account; null on an evaluation from before them. */
  timeSpreads: ManageTimeSpreads | null;
  /** Null on an evaluation from before snapshot v9, which carried no broker greeks. */
  brokerCheck: ManageBrokerCheck | null;
}

/** One sized income trade (packages/manage `candidates.py`). Every figure is the package's. */
export interface ManageCandidate {
  underlying: string;
  kind: string;
  /** Set on a narrowed version: the structure it was narrowed from. */
  alternativeTo: string | null;
  expiry: string | null;
  dte: number | null;
  legs: Array<{ strike: number; right: string; quantity: number; bid: number | null; ask: number | null; delta: number | null }>;
  units: number;
  /** The cap the next unit breaks; null when the unit count itself is the limit. */
  binding: string | null;
  /** The per-trade risk cap this row was sized under (its shape's own, or the shared one), as a share
   *  of net liq. Absent from an evaluation written before the per-shape caps. */
  riskCapPct?: number | null;
  perUnit: {
    credit: number | null;
    natural: number | null;
    cash: number | null;
    maxLoss: number | null;
    buyingPower: number | null;
    stressLoss: number | null;
    theta: number | null;
    bwd: number | null;
  };
  thetaPerBp: number | null;
  earningsDate: string | null;
  earningsUnknown: boolean;
  alternative: ManageCandidate | null;
  /** A waiting candidate's size once the book has room (buying power and the theta ceiling set
   *  aside), and where taking it today would leave the account. Null on every other row. */
  ifRoom: ManageCandidateRoom | null;
  /** `leveraged`, `inverse` or `volatility` when the underlying is a declared daily-reset fund (from the
   *  session's income lists); null otherwise. */
  leveraged: string | null;
  /** The account already holds an option on this name with this expiry (they settle together, and
   *  can make one structure no rule judged). False on an evaluation from before the badge. */
  heldSameExpiry: boolean;
  /** The account's stress as a share of net liq (signed) with this trade added; null where it was not
   *  read (a margin account, or an evaluation from before it). */
  stressAfterPct?: number | null;
  /** A credit spread's odds at entry (`candidates.spread_odds`): the chance of any loss and of the max
   *  loss, read from the legs' deltas, the break-even, and what getting in costs over the mid. Null
   *  for anything but a spread, and on an evaluation from before 2026-10-22. */
  odds: {
    pLoss: number | null;
    pMaxLoss: number | null;
    breakEven: number | null;
    entryCost: number | null;
    entryCostShare: number | null;
  } | null;
}

/** `ok`: under the VIX-scaled buying-power cap; `over`: within `bpWarnOver` of it; `far_over`: past that. */
export type ManageBpLevel = "ok" | "over" | "far_over";

export interface ManageCandidateRoom {
  units: number;
  /** The cap the next unit breaks once there is room (a cap on the trade, never on the book). */
  binding: string | null;
  bpAfterPct: number | null;
  bpCapPct: number | null;
  bpLevel: ManageBpLevel | null;
  thetaAfterPct: number | null;
  thetaCeilingPct: number | null;
  thetaOver: boolean;
}

export interface ManageCandidates {
  sourceSession: string | null;
  takenAt: string | null;
  accountBasis: string | null;
  names: number | null;
  excluded: Record<string, number>;
  /** The account is over its stress limit, so every new idea is held back. */
  stressHold?: boolean;
  fits: ManageCandidate[];
  fitsTotal: number;
  tooBig: ManageCandidate[];
  tooBigTotal: number;
  /** Stopped only by how full the book is (buying power, the theta ceiling), best first, each with
   *  its `ifRoom`. Empty from an evaluation written before the list existed. */
  waiting: ManageCandidate[];
  waitingTotal: number;
  bpUsedPct: number | null;
  bpCapPct: number | null;
  bpWarnOver: number | null;
  error: string | null;
  /** The sizing caps from the evaluation's ruleset (`portfolio.candidates`), as fractions of net liq
   *  (the theta share of the theta the account may carry). The notional cap is the one `size` applies
   *  to this account's basis. Null where the evaluation embeds no ruleset. */
  caps: {
    perTradeRiskPct: number | null;
    /** The shapes the ruleset gives their own per-trade cap, by name; empty when none has one. */
    riskByShape?: Record<string, number>;
    notionalPerNamePct: number | null;
    maxNameThetaShare: number | null;
  } | null;
  /** The same list sized as if the earnings trades' buying power were already free (they close after
   *  the call). Null when the account holds no earnings trade, and on an evaluation from before it. */
  exEarnings: ManageExEarnings | null;
}

export interface ManageExEarnings {
  /** The earnings trades set aside, by trade id. */
  trades: string[];
  /** Earnings trades with no bounded max loss; any one makes `dollars` null and `list` absent. */
  unpriced: string[];
  /** Their buying power: each one's defined-risk max loss from open (modelled for a diagonal). */
  dollars: number | null;
  error: string | null;
  list: ManageCandidates | null;
}

/** The book repriced across benchmark moves (packages/manage `portfolio.scenarios`). */
export interface ManageScenarios {
  moves: number[];
  ivShiftWeighting: string | null;
  /** One row per IV shift (vol points as a fraction, 0.05 = five points), a P&L per move. */
  matrix: Array<{ ivShift: number; pnl: Array<number | null> }>;
  graph: { moves: number[]; curves: Array<{ horizonDays: number; pnl: Array<number | null> }> };
  leftOut: string[];
  /** The matrix at each horizon (days on, nothing done meanwhile), the first being `matrix` itself;
   *  empty on an evaluation from before them. */
  horizons: ManageMatrixHorizon[];
  /** Where the realistic rows come from; null on an evaluation from before them. */
  realistic: {
    enabled: boolean;
    source: string | null;
    since: string | null;
    through: string | null;
    vix: number | null;
    /** Why there is no realistic row; null when there is one (or it is turned off). */
    error: string | null;
  } | null;
}

export interface ManageMatrixHorizon {
  horizonDays: number;
  /** The trading days of the history windows its realistic row reads. */
  windowDays: number | null;
  matrix: Array<{ ivShift: number; pnl: Array<number | null> }>;
  /** IV moved as VIX has when SPX moved this much (per move): null with no history or no VIX. */
  realistic: {
    ivShift: Array<number | null>;
    vixMultiple: Array<number | null>;
    windows: Array<number | null>;
    pnl: Array<number | null>;
  } | null;
}

/** One idea for reshaping the book. Every word and figure is packages/manage's. */
export interface ManageIdea {
  key: string;
  header: string;
  subheader: string;
  explanation: string;
  trades: string[];
  /** The matrix's row now before and after the change, and theta; null where the change is where the
   *  next trades go, which the book cannot be repriced under. */
  effect: {
    change: string;
    /** "realistic": the realistic row; "iv_held": IV unchanged. */
    basis: string;
    moves: number[];
    before: Array<number | null>;
    after: Array<number | null>;
    worstBefore: number | null;
    worstAfter: number | null;
    thetaBefore: number | null;
    thetaAfter: number | null;
  } | null;
}

export interface ManageLadder {
  expiries: Array<{ expiration: string; trades: string[]; downside: number | null; downsideUnknown: number; theta: number | null }>;
  earnings: {
    trades: string[];
    theta: number | null;
    thetaShare: number | null;
    downside: number | null;
    /** The same trades by report date; empty on an evaluation from before it was split out. */
    byDate: Array<{ date: string; trades: string[]; downside: number | null }>;
    /** The same trades one by one, soonest report first; empty before it existed. */
    reports?: Array<{
      tradeId: string;
      underlying: string;
      date: string;
      /** `BTO` before the open, `AMC` after the close, null unknown. */
      timeOfDay: string | null;
      expiration: string | null;
      downside: number | null;
    }>;
  };
}

/** Net = gross − fees − settlement, each in its own column. */
export interface ManageMoney {
  gross: number;
  fees: number;
  settlement: number;
  net: number;
}

/** One stretch of the account's P&L by source (packages/manage `pnlsource.py`): positions, same-day
 *  0DTE, and what is left of the net liq change once deposits and income are set apart. */
export interface ManagePnlPeriod {
  /** `week`, `month` or `quarter`; a listed month is `YYYY-MM`. */
  id: string;
  /** The stored history starts after the period does. */
  partial: boolean;
  from: string | null;
  to: string | null;
  positions: ManageMoney | null;
  zeroDte: ManageMoney | null;
  /** The positions by name (worst first) and the 0DTE by expiry day (newest first); each sums to its side. */
  byName: Array<ManageMoney & { underlying: string }>;
  byDay: Array<ManageMoney & { day: string; underlying: string }>;
  netLiqChange: number | null;
  deposits: number | null;
  /** Dividends, interest and other cash that is no trade's. */
  income: number | null;
  /** The net liq change the rows above do not account for. */
  unexplained: number | null;
  error: string | null;
}

export interface ManagePnlSource {
  periods: ManagePnlPeriod[];
  months: ManagePnlPeriod[];
  zeroDteUnderlyings: string[];
  error: string | null;
}

export interface ManageAccount {
  /** How every page names and keys the account: `****1234`, or `<login> ****1234` on another
   *  broker login (`readers/accountName.ts`). */
  account: string | null;
  /** The broker login it sits on (`main` before named logins), that login's label (`broker.logins`),
   *  `<login>-<last4>`, and its role: live (designated), managed (a `manage` login), paper-only. */
  login?: string;
  loginLabel?: string | null;
  accountKey?: string | null;
  role?: string | null;
  /** Why the account could not be read (its login's token, the broker), when it could not. */
  error?: string | null;
  netLiq: number | null;
  maintenance: number | null;
  buyingPower: number | null;
  riskBudget: number | null;
  pnlGross: number | null;
  counts: Partial<Record<ManageAction, number>>;
  trades: ManageTrade[];
  /** Legs the ruleset leaves out entirely (SPX and XSP 0DTE by default), per underlying. `expired`: how
   *  many of them are past their expiry, waiting on settlement; absent before they were told apart. */
  excluded: Array<{ underlying: string; legs: number; reason: string; expired?: number }>;
  /** Where the P&L came from; null or absent before it existed and on an account that is not the
   *  designated one (its history is that account's). */
  pnlSource?: ManagePnlSource | null;
  /** Null on an evaluation written before the portfolio reading existed (before 2026-10-18). */
  portfolio: ManagePortfolio | null;
  /** The wheel view; null on an evaluation written before it existed (no `wheel` key). */
  wheel: ManageWheel | null;
  /** The PMCC view; null on an evaluation written before it existed (no `pmcc` key). */
  pmcc: ManagePmcc | null;
  /** The premium pace; null before it existed (2026-10-30) and on an account that is not the broker
   *  tool's designated one (its history is that account's). */
  premium: ManagePremium | null;
  /** The ledger (2026-11-04); null before it existed and on an account that is not the designated one. */
  ledger: ManageLedger | null;
  /** Needs a look (2026-11-04); null on an evaluation from before it. */
  attention: ManageAttention | null;
  /** Each held name's payoff (2026-11-04); null on an evaluation from before it. */
  payoff: ManagePayoff | null;
  /** Your limits beside the book (2026-11-04); null on an evaluation from before them. */
  limits: ManageLimits | null;
}

/** One measure against its limit (packages/manage `limits.py`). `source` says whose limit it is:
 *  "yours", "guidance band", "candidate cap", "share of net liq" or "none". */
export interface ManageLimitRow {
  id: string;
  label: string;
  /** "shares", "$" or "share" (of net liq). */
  unit: string;
  value: number | null;
  low: number | null;
  high: number | null;
  source: string;
  /** "within", "near", "over", "under" (below a floor above zero), "unknown" or "no limit". */
  state: string;
}

export interface ManageLimits {
  rows: ManageLimitRow[];
  unknownNames: string[];
  dayLoss: { pnl: number | null; alert: number | null; crossed: boolean | null; why: string | null };
}

/** One P&L curve across the grid: today, a later date, or the nearest expiry. Null P&L: a leg no
 *  vol prices, so the dated curve is not drawn. */
export interface ManagePayoffCurve {
  label: string;
  date: string;
  days: number;
  expiry: boolean;
  pnl: number[] | null;
}

/** One held name's payoff (packages/manage `payoff.py`): whole-position P&L, signed. */
export interface ManagePayoffName {
  underlying: string;
  spot: number | null;
  /** "american" (Bjerksund-Stensland 2002) or "european" (a cash-settled index). */
  model: string;
  divYield: number | null;
  yieldSource: string | null;
  /** Why there is no payoff (no price, no option leg, a leg with no cost); null when there is one. */
  why: string | null;
  rate: number | null;
  cost: number | null;
  pnlNow: number | null;
  grid: number[];
  curves: ManagePayoffCurve[];
  breakevens: number[];
  legs: Array<{ leg: string; quantity: number | null; mid: number | null; iv: number | null }>;
}

export interface ManagePayoff {
  names: ManagePayoffName[];
}

/** Model a trade (packages/manage `model.py`, `python -m cherrypick.manage model`): proposed legs on a
 *  name against the stored snapshot. Advice only: nothing is sent. Whole-position dollars, signed. */
export interface ManageModelResult {
  ok: boolean;
  error: string | null;
  session: string | null;
  underlying: string | null;
  spot: number | null;
  model: string | null;
  legs: Array<{ leg: string; price: number; priceSource: string; iv: number | null; delta: number | null; thetaDay: number | null }>;
  /** + a net credit, − a debit, for the proposed legs alone. */
  net: number | null;
  delta: number | null;
  thetaDay: number | null;
  /** The proposed legs' worst case at their nearest expiry (negative); null when unbounded. */
  worstCase: number | null;
  worstCaseAt: number | null;
  unbounded: boolean;
  accountBasis: string | null;
  caps: Array<{ label: string; value: number | null; cap: number | null; over: boolean | null }>;
  ivIndex: number | null;
  hv30Day: number | null;
  before: ManagePayoffName | null;
  after: ManagePayoffName | null;
}

/** One option leg held, against its strike (packages/manage `attention.py`). */
export interface ManageAttentionLeg {
  underlying: string;
  symbol: string | null;
  leg: string;
  right: string;
  strike: number | null;
  expiration: string;
  dte: number;
  quantity: number;
  spot: number | null;
  /** Out of the money as a share of the strike; negative is in the money. Null without a spot. */
  distance: number | null;
  mid: number | null;
  extrinsic: number | null;
}

/** A short option manage lists, with its level and why, worst first. */
export interface ManageAttentionItem extends ManageAttentionLeg {
  level: "early exercise" | "in the money" | "near" | string;
  why: string;
}

/**
 * One wheel cycle holding assigned shares with no call written, and the call at its cost strike
 * (packages/manage `costcall.py`). `status` is "pays" (the bid is at least `minBidPct` of the stock's
 * price), "below" (quoted, under the bar) or "no quote", which `why` explains; a missing quote is never
 * "below". `bid` is per share; `credit` is the whole position's (bid x 100 x contracts).
 */
export interface ManageCostCallRow {
  underlying: string;
  shares: number;
  contracts: number;
  effectiveCost: number;
  spot: number | null;
  minBidPct: number;
  expiration: string | null;
  dte: number | null;
  /** "standard" (the 30-45 day monthly) or "fallback" (the nearest monthly up to 60 days). */
  window: string | null;
  strike: number | null;
  bid: number | null;
  ask: number | null;
  /** The bid as a share of the stock's price. */
  bidPct: number | null;
  credit: number | null;
  /** "stream cache" or "snapshot chain". */
  source: string | null;
  status: "pays" | "below" | "no quote";
  why: string | null;
}

export interface ManageCostCall {
  enabled: boolean;
  minBidPct: number;
  rows: ManageCostCallRow[];
  takenAt: string | null;
}

/**
 * A trade manage still asks what it is for (`attention.intent`, one per open `intent_ask`): which trade,
 * its legs, what it is asked and where an answer is written, with manage's suggestion and why. The console
 * lists it and links to the position that answers it; it judges and applies nothing.
 */
export interface ManageAttentionIntent {
  tradeId: string | null;
  underlying: string;
  kind: "wheel" | "pmcc";
  shape: string | null;
  legs: string[];
  scope: "trade" | "name" | "contract";
  suggested: string | null;
  evidence: string[];
  note: string | null;
}

export interface ManageAttention {
  nearPct: number | null;
  expiringDays: number | null;
  items: ManageAttentionItem[];
  expiring: ManageAttentionLeg[];
  /** The cost-strike call per wheel cycle holding shares with no call written; absent before it. */
  costCall?: ManageCostCall | null;
  /** The trades still asked what they are for; absent before it. */
  intent?: ManageAttentionIntent[];
}

/** The ledger's windows, counted back from the session by the closing day. */
export type ManageLedgerWindow = "1M" | "3M" | "6M" | "1Y" | "YTD" | "ALL";
export const LEDGER_WINDOWS: ManageLedgerWindow[] = ["1M", "3M", "6M", "1Y", "YTD", "ALL"];

/** What closed in a window (packages/manage `ledger.py`): whole-position dollars, net after fees;
 *  `net` is puts + calls + shares + dividends; `fees` is what those spans paid (negative). */
export interface ManageLedgerBucket {
  puts: number;
  calls: number;
  shares: number;
  dividends: number;
  fees: number;
  net: number;
  legs: number;
}

/** One closed span (an option leg or a stock from flat back to flat) or a dividend. */
export interface ManageLedgerLot {
  underlying: string;
  symbol: string;
  /** "P" put, "C" call, "S" shares, "D" dividend. */
  right: string;
  opened: string | null;
  closed: string;
  how: string;
  net: number;
  fees: number;
}

/** The account's ledger: what each name has earned over the whole history. */
export interface ManageLedger {
  error: string | null;
  /** The names it counts (the wheel's), every total and month over them alone; null: the whole account. */
  scope: string[] | null;
  historyFrom: string | null;
  rows: number | null;
  windows: Partial<Record<ManageLedgerWindow, ManageLedgerBucket>>;
  months: Array<{ month: string; puts: number; calls: number; shares: number; dividends: number; fees: number; net: number }>;
  names: Array<{ underlying: string; windows: Partial<Record<ManageLedgerWindow, ManageLedgerBucket>> }>;
  lots: ManageLedgerLot[];
  /** Legs and shares still held: the cash so far, never counted as kept. */
  open: Array<{ underlying: string; symbol: string; right: string; opened: string | null; quantity: number | null; net: number }>;
  excluded: {
    zeroDte: { legs: number; net: number; underlyings: string[] };
    unmatched: { legs: number; net: number };
    /** Closed option legs on a wheel name that no wheel cycle traded (a PMCC, a spread): not the
     *  wheel's. Optional: a page built before its server restarts reads a payload without it. */
    outsideWheel?: { legs: number; net: number; underlyings: string[] };
  };
}

/** One calendar month of the premium pace (packages/manage `premium.py`). */
export interface ManagePremiumMonth {
  /** `YYYY-MM`. */
  month: string;
  /** Net credit of the orders that opened something and took in a credit, before fees. */
  collected: number | null;
  orders: number;
  /** Net cash, after fees, of the option legs that went flat this month. */
  kept: number | null;
  closed: number;
}

/**
 * The premium pace, as manage read it: theta against its target, and premium collected beside
 * premium kept. Every figure is manage's; the page computes nothing but the share kept.
 */
export interface ManagePremium {
  target: {
    /** The target as a share of net liq a day (`portfolio.theta.target_pct_nlv`). */
    pctNlv: number | null;
    dollars: number | null;
    /** The book's theta in dollars a day, on the band's own figure (without the front legs). */
    theta: number | null;
    ratio: number | null;
  };
  /** Why there are no months: no account-wide history, or the broker read failed. */
  error: string | null;
  historyFrom: string | null;
  /** Oldest first, the session's month last. */
  months: ManagePremiumMonth[];
  week: { from: string | null; collected: number | null; orders: number; kept: number | null; closed: number } | null;
  /** Left out of `kept` over the months shown: legs opened before the history begins. */
  unmatched: { legs: number; net: number | null } | null;
  /** Left out of `kept` and `collected`: the live loops' 0DTE legs. */
  zeroDte: { legs: number; net: number | null; underlyings: string[] } | null;
}

export interface ManagePayload {
  /** The session shown, or null when no evaluation has been written yet. */
  session: string | null;
  sessions: string[];
  snapshotGeneratedAt: string | null;
  ok: boolean;
  error: string | null;
  metricsError: string | null;
  transactionsError: string | null;
  ruleset: string | null;
  rulesSource: string | null;
  ruleWarnings: string[];
  /** The effective ruleset the session was judged on, verbatim. */
  rules: Record<string, unknown> | null;
  accounts: ManageAccount[];
  /** The watchdog's `manage.snapshot_version` WARN, verbatim, while the newest snapshot is older than
   *  the installed code (views needing the newer fields read empty until the next run); null when it
   *  is current, unchecked, or the session shown is not the newest. */
  snapshotStale: string | null;
  /** Set when the snapshot was taken before 09:30 New York time on its own session (manage's
   *  `pre_open`): spot and marks are the last session's, and today's expiring legs are unpriced. */
  preOpen: { takenAt: string | null; expiringUnpriced: string[] } | null;
  /** Set when the marks were taken between the open and `early.verdicts_from` (manage's `early`,
   *  2026-11-04): prices, P&L and needs-a-look stand, the verdicts are held until then. */
  early: { takenAt: string | null; verdictsFrom: string | null } | null;
}

/* ------------------------------------------------------------------ live marks (2026-10-22) */

/** One trade re-marked from the stream cache: the newest evaluation's legs and basis, today's mids.
 *  Display only: the evaluation stays the record, and no verdict is re-judged here. Every figure is
 *  null unless EVERY leg has a fresh quote, so a part-marked trade never reads as a whole one. */
export interface ManageLiveTrade {
  tradeId: string;
  value: number | null;
  pnlGross: number | null;
  /** Gross less the evaluation's recorded fees; null where the evaluation had no fee record. */
  pnlNet: number | null;
  /** On the evaluation's own basis (credit kept, return on debit, or share of the risk taken). */
  capture: number | null;
  /** The live value is at or past the evaluation's take-profit / stop level. */
  atTakeProfit: boolean;
  atStop: boolean;
  legsQuoted: number;
  legsTotal: number;
}

/** One account's book greeks from the streamed greeks, beta-weighted with the evaluation's betas. */
export interface ManageLiveAccount {
  account: string | null;
  /** Beta-weighted delta in benchmark shares; null unless every option leg has fresh greeks. */
  bwd: number | null;
  /** Dollars a day, whole book. */
  theta: number | null;
  legsWithGreeks: number;
  legsTotal: number;
  /** Legs with a fresh streamed mark (2026-11-04); the rest carry the evaluation's price. */
  legsMarked: number;
  /** Of `legsMarked`, the legs on a quote older than `maxAgeSeconds` that still stands: from today's
   *  session, its greeks still updating. `quotedAt` is the quote's own time, epoch ms. Optional: a
   *  server older than the page sends none. */
  quietLegs?: { contract: string; quotedAt: number }[];
  /** The day's P&L on the live marks: each leg's mark less the broker's previous close, whole
   *  position. Null unless every leg is marked and has a previous close. A leg opened today counts
   *  from its previous close, not its fill. */
  dayPl: number | null;
  /** The evaluation's net liq moved by the evaluated legs' live marks: an ESTIMATE (cash is the
   *  snapshot's; the legs the ruleset leaves out are not moved). Null unless every leg is marked. */
  netLiqEstimate: number | null;
  /** Legs the ruleset left out of the evaluation (the live loops' 0DTE), which the estimate does not move. */
  legsLeftOut: number;
  /** Each PMCC's net on live marks, keyed by its long's and short's contracts ("LONG/SHORT", padding
   *  collapsed). Only those with both legs quoted. Optional: a server older than the page sends none. */
  pmccNets?: Record<string, number>;
}

export interface ManageLivePayload {
  /** The evaluation re-marked, always the newest; null when none is written. */
  session: string | null;
  /** The oldest quote used, epoch ms; null when nothing was fresh. */
  oldestQuoteAt: number | null;
  /** A quote older than this is not used, seconds, except an option's whose greeks are within it (`quietLegs`). */
  maxAgeSeconds: number;
  /** Out of the session (a fresh watchdog's word): each leg's last quote is its closing mark, used up to
   *  `maxAgeSeconds` (four days) old. In the session a mark is at most two minutes old, or a quiet leg's (`quietLegs`). */
  closedMarks: boolean;
  trades: ManageLiveTrade[];
  accounts: ManageLiveAccount[];
  /** Each held underlying's (and the benchmark's) streamed price. */
  spots: Record<string, number>;
  /** Each held option leg's streamed mid, a share, keyed by its contract symbol with the padding
   *  collapsed ("XYZ 261120P00050000"). Optional: a server older than the page sends none. */
  marks?: Record<string, number>;
}

/**
 * One stored evaluation's bands for one account, as that day's reading stated them. A band moves
 * with the book (the delta band is scaled by theta, the buying-power cap by the VIX), so each
 * session carries its own bounds, never today's.
 */
export interface ManageBandsSession {
  session: string;
  netLiq: number | null;
  /** Dollars a day: the figure the theta band is judged on (without the legs about to expire). */
  theta: number | null;
  delta: ManageBand | null;
  thetaPct: ManageBand | null;
  buyingPower: ManageBand | null;
  /** The cash account's stress (signed, `low` the cap); null on margin and before it existed. */
  stress?: ManageBand | null;
}

/** Every stored evaluation that carried bands, oldest first, per masked account. */
export interface ManageBandsHistoryPayload {
  accounts: Array<{ account: string; sessions: ManageBandsSession[] }>;
}
