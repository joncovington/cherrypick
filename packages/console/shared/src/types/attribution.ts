/**
 * Greek P&L attribution (`python -m cherrypick.core.attribution`, packages/core/docs/module-map.md):
 * one closed MEIC condor's marked P&L split along its recorded quote path into theta, vega, delta,
 * gamma, vanna + charm and a residual, and the same per arm. The server reads core's JSON through
 * `services/attributionBridge.ts`; these are the shapes the page reads.
 *
 * Money is whole-position dollars. `marked + unmarked = gross`, `gross - fees - settlement = net`;
 * slippage is already inside gross (a measure, never subtracted). `settlement` is null where the
 * ledger records none: never a zero.
 */

/** Why a step's residual is what it is (core's `RESIDUAL_REASONS` codes). */
export type ResidualReason = "quote_gap" | "at_intrinsic" | "model_miss";

/** The money of one trade, or of an arm's trades summed row by row. */
export interface AttributionMoney {
  theta: number;
  vega: number;
  delta: number;
  gamma: number;
  vannaCharm: number;
  residual: number;
  /** The five factors plus the residual: the marked path's change. */
  marked: number;
  /** The part of the ledger's gross off the marked path. */
  unmarked: number;
  gross: number;
  fees: number | null;
  settlement: number | null;
  net: number | null;
  /** One figure the clock does not move. */
  thetaVega: number;
  /** The theta + vega of the steps that cross a close. */
  crossingThetaVega: number;
  slippageInGross: number | null;
}

/** An arm's (or every arm's) totals: the money, and how many trades it is made of. */
export interface AttributionTotals extends AttributionMoney {
  trades: number;
  /** Closed trades the nightly job has not priced yet: counted, never drawn as zero. */
  notPricedYet: number;
  overBound: number;
  /** Trades whose ledger records no settlement; `settlement` sums the rest. */
  settlementNotRecorded: number;
  /** Trades whose quotes span under the coverage floor of the time they were held. */
  lowCoverage: number;
  unpricedLegSteps: number;
  sessions: number;
  firstSession: string | null;
  lastSession: string | null;
  /** Trades core could not read, under their reason. */
  notRead: Record<string, number>;
}

export interface AttributionCause {
  t0: string;
  t1: string;
  residual: number;
  reason: ResidualReason | null;
}

/** A trade whose residual is past the bound. */
export interface AttributionOverBound {
  positionId: string;
  arm: string | null;
  session: string | null;
  entryTime: string | null;
  residual: number;
  marked: number;
  cause: AttributionCause | null;
}

/** The clock's declared convention, stated wherever a figure is. */
export interface AttributionClock {
  clock: string;
  overnightFraction: number | null;
  nonTradingDayFraction: number | null;
}

export interface AttributionArm {
  /** The window it was read over: the header's era as dates. */
  window: { from: string | null; to: string | null };
  clock: AttributionClock;
  residualBound: { fraction: number; floor: number };
  /** A trade under this share of coverage is counted as thinly covered. */
  coverageFloor: number;
  /** Core's one-line cause of each residual reason. */
  reasons: Record<string, string>;
  totals: AttributionTotals;
  overBound: AttributionOverBound[];
  pricedAt: string | null;
}

/**
 * The arm's attribution. `read: false` is an answer: the module is not read (`reason` says so), or
 * the header is on Live (`paperOnly`). `ok: false` is core failing, with `error`.
 */
export interface AttributionArmResult {
  ok: boolean;
  read: boolean;
  paperOnly?: boolean;
  reason: string | null;
  error: string | null;
  data: AttributionArm | null;
}

export interface AttributionStep {
  t0: string;
  t1: string;
  theta: number;
  vega: number;
  delta: number;
  gamma: number;
  vannaCharm: number;
  residual: number;
  net: number;
  thetaVega: number;
  crossesClose: boolean;
  unpricedLegs: number;
  atIntrinsicLegs: number;
}

/** When one side of the condor left the book; `reason` is the ledger's (a stop is `per_side_stop`). */
export interface AttributionExit {
  side: string;
  time: string;
  reason: string | null;
}

export interface AttributionTrade extends AttributionMoney {
  positionId: string;
  arm: string | null;
  session: string | null;
  symbol: string | null;
  clock: AttributionClock;
  samples: number;
  entryTime: string;
  exitTime: string;
  firstMark: string;
  lastMark: string;
  /** The marked path's share of the time between entry and exit, 0 to 1. */
  coverage: number | null;
  overBound: boolean;
  overBoundCause: AttributionCause | null;
  unpricedLegSteps: number;
  /** A trade under this share of coverage is thinly covered. */
  coverageFloor: number;
  /** Core's one-line cause of each residual reason. */
  reasons: Record<string, string>;
  exits: AttributionExit[];
  /** Every step, null where only the row was asked for. */
  steps: AttributionStep[] | null;
}

/** One trade's attribution; `attributed: false` carries core's reason it cannot be read. */
export interface AttributionTradeResult {
  ok: boolean;
  read: boolean;
  paperOnly?: boolean;
  attributed: boolean;
  reason: string | null;
  error: string | null;
  trade: AttributionTrade | null;
}
