import type { MeasurementBreak, TradeMoney, TradeTotals } from "./modules.js";

/**
 * The ladder's read surface (packages/ladder): a paper-only share dip ladder on leveraged index
 * funds. A position is one LOT, bought once at a limit under the previous close and sold once at its
 * target; each arm keeps its own book. Money is the module's own, whole-position signed cash flow
 * (`entry_value` the purchase, `exit_value` the sale), so a lot adds up as it is stored. The
 * per-arm summary and the next buy levels are the module's own (`ladder summary` / `ladder status`)
 * through `services/ladderBridge.ts`; `readers/ladder.ts` reads the ledger for the lots.
 */

/** The group's "hospital": an open lot older than this many calendar days. Mirrors the module's
 *  `analytics.HOSPITAL_DAYS`, which counts the lots in the summary; a test pins the two together. */
export const LADDER_HOSPITAL_DAYS = 18;

/** A lot still held, with the bid the loop last marked it at. */
export interface LadderOpenLot {
  positionId: string;
  arm: string;
  symbol: string;
  quantity: number;
  buyPrice: number;
  /** The session the lot was bought in, and the time (ISO, with the ET offset the module wrote). */
  buySession: string;
  buyTime: string;
  /** Whole-position cash paid, negative. */
  entryValue: number;
  targetPrice: number | null;
  /** `gain`, or for the `decay` target `breakeven` / `floor` once it has stepped down. */
  targetStage: string | null;
  lastBid: number | null;
  lastMarkTime: string | null;
  /** `session` for the bid the loop recorded; the page swaps in the module's `summary` mark, which off the
   *  loop's session may be the fund's `overnight` bid. Null before the first mark. */
  markSource: LadderMarkSource | null;
  /** quantity x last bid, whole position; null before the first mark. */
  valueAtBid: number | null;
  /** Value at the bid less the cost, before fees on the sale; null before the first mark. */
  unrealisedAtBid: number | null;
  /** Calendar days from the buy session to today (ET). */
  daysHeld: number;
  /** Held past `LADDER_HOSPITAL_DAYS`. */
  hospital: boolean;
}

/** A sold lot in the trade table standard: entry (the purchase, -) + exit (the sale, +) = gross. */
export interface LadderHistoryRow extends TradeMoney {
  positionId: string;
  arm: string;
  symbol: string;
  buySession: string;
  buyTime: string;
  buyPrice: number;
  /** The level the rule asked for; the fill can be under it only on a gap. */
  buyLevel: number;
  refClose: number | null;
  sellSession: string | null;
  sellTime: string | null;
  sellPrice: number | null;
  targetPrice: number | null;
  /** `target_gain`, `target_breakeven` or `target_floor`. */
  exitReason: string | null;
  holdDays: number | null;
  /** Net over the cost of the lot, as a percentage the way the module stores it (4.01 = +4.01%). */
  netPct: number | null;
}

/** One arm's part in a sold lot: its own position and net. */
export interface LadderLotHolder {
  arm: string;
  positionId: string;
  netPnl: number | null;
}

/**
 * One sold lot (#1740): a fill (fund, buy time, price, shares) sold at one time and price. The arms
 * share fills and the ledger keeps a position per arm, so the arms that sold it together are its
 * holders, each with its own net; an arm that sold the same buy at another time is a lot of its own.
 */
export interface LadderLot {
  key: string;
  /** The first holder's row, for the lot's fund, times, prices and its trade card ("each"). */
  row: LadderHistoryRow;
  holders: LadderLotHolder[];
}

export interface LadderHistory {
  rows: LadderHistoryRow[];
  /** The rows folded into lots, newest sale first. */
  lots: LadderLot[];
  counts: { lots: number; armLots: number };
  /** One arm's totals when an arm is picked; null across arms, where a lot would count once per arm. */
  totals: TradeTotals | null;
}

/** One arm as the ladder's config declares it (or the ledger names it), with its own `_summary`. */
export interface LadderArmDecl {
  arm: string;
  summary: string | null;
  entry: string | null;
  target: string | null;
  /** False where the config switches it off; an arm only the ledger names is not declared at all. */
  enabled: boolean | null;
}

export interface LadderPayload {
  /** The arms: the config's `arms` block (this machine's, else the shipped example), then any the ledger names beyond it. */
  arms: LadderArmDecl[];
  /** The session the loop last ran in. */
  session: string | null;
  dbPresent: boolean;
  /** Today's date in New York, the day `daysHeld` counts to. */
  today: string;
  openLots: LadderOpenLot[];
  measurementBreaks: MeasurementBreak[];
  lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
}

/** One arm as `ladder status` names it: how it enters and how it sets the target. */
export interface LadderArmRule {
  entry: string;
  target: string;
}

/** One fund in `ladder status`: the latest quote, the previous close and each arm's next buy level. */
export interface LadderFund {
  bid: number | null;
  ask: number | null;
  refClose: number | null;
  /** Arm to the level its next lot would be bought at; null where it has none (a cap, no close). */
  nextBuy: Record<string, number | null>;
}

/** `ladder status`: files only, no broker. */
export interface LadderStatus {
  ok: boolean;
  error: string | null;
  date: string | null;
  hours: string | null;
  inHours: boolean | null;
  arms: Record<string, LadderArmRule>;
  funds: Record<string, LadderFund>;
}

/** One arm in `ladder summary`, in the group's terms as well as the ledger's. */
export interface LadderArmSummary {
  lots: number;
  closed: number;
  open: number;
  /** Realised, after fees: the sum of the sold lots' net. */
  netPnl: number;
  grossPnl: number;
  fees: number;
  /** Open lots valued at the last bid, less their cost. */
  unrealisedAtBid: number;
  soldWithin18d: number;
  inHospital: number;
  medianHoldDays: number | null;
  longestClosedHoldDays: number | null;
  oldestOpenDays: number | null;
  symbols: string[];
}

export interface LadderSummary {
  ok: boolean;
  error: string | null;
  arms: Record<string, LadderArmSummary>;
  /** Each held lot's mark, by position id; the arm's `unrealisedAtBid` is their sum. */
  openLots: Record<string, LadderLotMark>;
}

/** The live arm in `ladder summary --live`: held lots marked at paper's latest recorded bid (the live
 *  loop stores none). Null where a held lot's fund has no recorded bid: unmarked, never zero. */
export interface LadderLiveArmSummary extends Omit<LadderArmSummary, "unrealisedAtBid"> {
  unrealisedAtBid: number | null;
  /** Held lots with no recorded bid for their fund. */
  unmarked: number;
}

/** Where a held lot's bid comes from: the paper loop's record (`session`), or off the loop's session the
 *  stream cache's overnight bid when it is fresher (`overnight`). Display only: nothing trades on it. */
export type LadderMarkSource = "session" | "overnight";

/** One held lot's mark, gross: shares times its bid; null with none. */
export interface LadderLotMark {
  symbol: string | null;
  bid: number | null;
  /** When the paper loop recorded that bid, or the overnight quote's time. */
  at: string | null;
  /** Null with no mark. */
  source: LadderMarkSource | null;
  valueAtBid: number | null;
  /** Value at the bid less the cost. */
  changeAtBid: number | null;
}

export interface LadderLiveSummary {
  ok: boolean;
  error: string | null;
  /** `live.arm`: the arm the live block runs, named before its first lot. */
  liveArm: string | null;
  arms: Record<string, LadderLiveArmSummary>;
  /** By position id. */
  openLots: Record<string, LadderLotMark>;
}

/** One session of one arm in `ladder equity`. */
export interface LadderEquityPoint {
  session: string;
  /** Cumulative net of the lots sold by this session's close. */
  realised: number;
  /** What the lots open at the close would net if sold at the session's last bid, both fills' fees
   *  included; null where an open lot's fund had no bid that session (a gap, never a carried price). */
  unrealised: number | null;
  /** Realised plus unrealised; null with it. */
  marked: number | null;
  openLots: number;
  openCost: number;
  /** Open lots with no bid this session. */
  unmarked: number;
}

/** `ladder equity`: each arm's book by session, paper only (the live ledger keeps no marks). */
export interface LadderEquity {
  ok: boolean;
  error: string | null;
  arms: Record<string, LadderEquityPoint[]>;
}
