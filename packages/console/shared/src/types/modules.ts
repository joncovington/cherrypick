import type { MeicSetApartGroup } from "../meicArms.js";
import type { ArmMoneyRow, EntryOutcomes } from "./costs.js";
import type { SummaryShape } from "./summary.js";
import type { TradingMode } from "./status.js";

/**
 * One page of a larger result. `total` counts every row matching the scope and
 * filters, not the ones returned — a table that reports its page size as its
 * count reads like an answer while hiding the rest.
 */
export interface Paged<T> {
  rows: T[];
  total: number;
  offset: number;
  limit: number;
}

// ---- MEIC ----

/**
 * How a closed condor ended, one word a condor. `settled`: a side held to the bell finished in the money
 * (the other may have stopped). `stopped`: a side was bought back at its stop. `early`: the loop closed it
 * before the bell without a stop. `part`: one side is over and the other still held. Else it `expired`
 * worthless.
 */
export type MeicEnding = "expired" | "stopped" | "settled" | "early" | "part";

/** The closed trades' own totals, over every row the scope and filters match. */
export interface MeicClosedTotals {
  /** Entry cash as the rows show it, so the column foots; null when a row has none on record. */
  entry: number | null;
  exit: number | null;
  /** Condors whose net is above zero. A row without fees has no net and is not one. */
  wins: number;
  /** One line an ending that happened. Its net is null (n/r) when a row in it has no fees recorded. */
  endings: Array<{ ending: MeicEnding; trades: number; net: number | null }>;
  best: MeicTradeRef | null;
  worst: MeicTradeRef | null;
}

export interface MeicTradeRef {
  icOrderId: string | null;
  tradeDate: string;
  entryTime: string | null;
  arm: string | null;
  net: number;
}

export interface MeicTradeRow {
  mode: TradingMode;
  id: number;
  /** The ledger's own id for the condor: the key the excursion, trace and attribution reads take. Paper history rows carry it. */
  icOrderId?: string | null;
  tradeDate: string;
  entryTime: string | null;
  symbol: string;
  putStrike: number | null;
  callStrike: number | null;
  wingWidth: number | null;
  /** Net entry price per share, signed: credit +. */
  netCredit: number | null;
  quantity: number | null;
  status: string;
  /** The trade table standard (docs/conventions/money-layout.md): whole-position dollars, signed cash flow.
   *  entry + exit = gross; gross − fees − settlement = net. Slippage sits inside the fill prices,
   *  so it is a measure beside gross and never subtracted. */
  entryCash: number | null;
  exitCash: number | null;
  exitKind: "closed" | "settled" | "expired" | null;
  gross: number | null;
  /** Trading fees; the fee TOTAL where the settlement split was never recorded. */
  fees: number | null;
  settlementFees: number | null;
  slippage: number | null;
  net: number | null;
  /** True on a live row whose fee is the schedule's until the broker's is recorded (#1858). */
  feeEstimated: boolean;
  exitReason: string | null;
  ivRankAtEntry: number | null;
  /** The arm that made the trade; null where none was recorded. */
  arm?: string | null;
  /** How it ended; null while nothing of it has closed. */
  ending?: MeicEnding | null;
  /** The sides bought back at their stop. Empty on an old row that never split its stop by side. */
  stoppedSides?: Array<"put" | "call">;
}

/** Totals over every row the trade query matches — never the rendered page. */
export interface MeicTradeTotals {
  trades: number;
  sessions: number;
  gross: number;
  /** Trading fees: the fee total less the settlement that was recorded. A row that never recorded
   *  its split keeps its settlement in here (the standard's rule). Null (n/r) when any row never
   *  recorded its fees at all -- never a partial sum shown as the total. */
  fees: number | null;
  /** Settlement over every row, or null (n/r) when any row never recorded it -- never a partial sum
   *  shown as the total. */
  settlementFees: number | null;
  /** Settlement summed over the rows that did record it, so gross − fees − this = net always holds. */
  settlementRecorded: number;
  /** Rows that recorded settlement, of `trades`. */
  settlementTrades: number;
  /** Conceded inside the modelled fill, so inside gross; a measure, never subtracted. */
  slippage: number;
  /** Rows that recorded slippage, of `trades` -- `slippage` covers only these. */
  slippageTrades: number;
  /** Null (n/r) when any row never recorded its fees: its net is unknown, so the total is too. */
  net: number | null;
  /** Rows that recorded their fees, of `trades`; `feesRecorded` and `netRecorded` cover only these. */
  feesTrades: number;
  feesRecorded: number;
  netRecorded: number;
  /** Premium collected — the sum of entry cash over these rows, the denominator of fee drag. */
  credit: number;
  /** The history view's own figures; absent on the positions view. */
  closed?: MeicClosedTotals;
  /** The same totals, one row per arm, recorded net descending. */
  byArm: Array<{
    arm: string;
    trades: number;
    gross: number;
    fees: number | null;
    settlementFees: number | null;
    settlementRecorded: number;
    settlementTrades: number;
    net: number | null;
    feesTrades: number;
    feesRecorded: number;
    netRecorded: number;
    credit: number;
  }>;
}

export interface MeicSummaryRow {
  mode: TradingMode;
  summaryDate: string;
  symbol: string | null;
  totalEntries: number | null;
  entriesFilled: number | null;
  entriesStopped: number | null;
  netPnl: number | null;
  winRatePct: number | null;
}

/**
 * One session's closed condors under the page scope (`GET /api/meic/sessions`). gross − fees −
 * settlement = net on every row that has a net.
 */
export interface MeicSessionRow {
  date: string;
  condors: number;
  /** Condors whose net is above zero; null with `net`. */
  won: number | null;
  /** The endings that happened, in `MEIC_ENDINGS` order. */
  endings: Array<{ ending: MeicEnding; trades: number }>;
  gross: number;
  /** Trading fees; with `settlementFees` null, settlement is in here too. Null with `net`. */
  fees: number | null;
  /** Null (n/r) when a condor never recorded its settlement apart from its fees. */
  settlementFees: number | null;
  /** Null (n/r) when a condor has no fees recorded. */
  net: number | null;
  /** Condors with no fees recorded. */
  feesMissing: number;
}

export interface MeicSessions {
  mode: TradingMode;
  /** Every session of the scope with a close, newest first. */
  sessions: MeicSessionRow[];
}

/**
 * One journaled measurement break. Results either side of the date must not be pooled.
 *
 * `scope` is present on the modules whose ledger records one (meic and flies scope a break to an
 * arm, or `*` for the whole arm); the LedgerStore shape the newer modules use has no scope, and
 * those simply omit it.
 */
export interface MeasurementBreak {
  date: string;
  key: string;
  note: string | null;
  scope?: string | null;
}

/** What bounds how far a module page's numbers can be trusted. */
export interface ModuleIntegrity {
  measurementBreaks: MeasurementBreak[];
  /** Columns the ledger has that this build does not know — a stale-checkout signal. */
  schemaDrift: string[];
}

export interface MeicPayload {
  mode: TradingMode;
  /** The trade log, newest first — one page of it. */
  trades: Paged<MeicTradeRow>;
  totals: MeicTradeTotals;
  summaries: MeicSummaryRow[];
  integrity: ModuleIntegrity;
  /** The session the log is scoped to: the requested day, else the loop's last session (which can
   *  be a day with no trades). Null under a date range, or with no ledger. */
  session: string | null;
}

// ---- Flies ----

export interface FliesBookRow {
  mode: TradingMode;
  bookId: string;
  tradeDate: string;
  arm: string | null;
  symbol: string;
  /** The trade table standard (packages/console/docs/tables.md): whole-book dollars, signed cash flow.
   *  entry + exit = gross; gross − fees − settlement = net (`pnl`). */
  entryCash: number | null;
  exitCash: number | null;
  gross: number | null;
  /** Trading fees; the fee TOTAL when the settlement split was never recorded. */
  fees: number | null;
  settlementFees: number | null;
  /** Informational — already inside gross. Null unless every held position recorded it. */
  slippage: number | null;
  floorHolds: boolean | null;
  bandLow: number | null;
  bandHigh: number | null;
  pnl: number | null;
  status: string;
}

export interface FliesPositionRow {
  mode: TradingMode;
  positionId: string;
  tradeDate: string;
  symbol: string;
  arm: string | null;
  entryMode: string | null;
  kind: string | null;
  side: string | null;
  center: number | null;
  wingWidth: number | null;
  /** Far wing, only when the structure is broken. */
  farWidth: number | null;
  quantity: number | null;
  /** Net entry price per share, signed: credit +, debit −. */
  net: number | null;
  /** The entry in whole-position dollars, same sign. */
  entryCash: number | null;
  floorDollars: number | null;
  riskFree: boolean;
  status: string;
  pnl: number | null;
  entryTime: string | null;
}

export interface FliesPayload {
  mode: TradingMode;
  /** Two tables, paged independently — a page turn in one leaves the other alone. */
  books: Paged<FliesBookRow>;
  positions: Paged<FliesPositionRow>;
  integrity: ModuleIntegrity;
}

// ---- Earnings ----

/** The strategy arms' paper closes in the summary's window (`GET /api/earnings/closes`): the first
 *  `limit`, newest first, and how many the window holds. The advised twins are not in it. */
export interface EarningsCloses {
  rows: EarningsTradeRow[];
  total: number;
}

export interface EarningsTradeRow {
  mode: TradingMode;
  orderId: string;
  symbol: string;
  strategy: string;
  expiration: string | null;
  /** Net entry price per share, signed: credit +, debit −. */
  entryCredit: number | null;
  quantity: number | null;
  /** The trade table standard (docs/conventions/money-layout.md): whole-position dollars, signed cash flow.
   *  entry + exit = gross; gross − fees − settlement − slippage = net. earnings prices fills at mid
   *  and CHARGES slippage as a cost (inside entry_cost/exit_cost), so it is subtracted here. */
  entryCash: number | null;
  exitCash: number | null;
  exitKind: "closed" | "settled" | "expired" | null;
  exitReason: string | null;
  /** GROSS: this ledger keeps its costs out of `pnl` (earnings' rule, core.ledgers). */
  gross: number | null;
  /** Trading fees: entry_cost + exit_cost less settlement and slippage. */
  fees: number | null;
  settlementFees: number | null;
  slippage: number | null;
  /** gross − entry_cost − exit_cost. */
  net: number | null;
  openedAt: string | null;
  closedAt: string | null;
  /** The book the row belongs to (`strat_test:<strategy>` or an advised twin); the ledger column is
   *  `arm`, once `profile`, resolved per file by `armColumnOf`. */
  arm: string | null;
  /** The earnings verdict's flag rule when this row records a defect rather than a decision
   *  (`verdict.FLAG_RULES`: `entry_tick_close`, `stranded_expiry`), else null. The verdict leaves a
   *  flagged row out of every strategy figure by default; the history still shows it, marked. */
  flag: string | null;
}

/** Totals over every closed trade the history holds — never the rendered page. */
export interface EarningsTradeTotals {
  trades: number;
  gross: number;
  fees: number;
  settlementFees: number;
  slippage: number;
  net: number;
}

export interface EntryReviewRow {
  mode: TradingMode;
  scanDate: string;
  symbol: string;
  timing: string | null;
  winrate: number | null;
  ivRvRatio: number | null;
  expectedMove: number | null;
  selected: boolean;
  reason: string | null;
}

/** Earnings browses both arms at once, like scout does. */
export interface EarningsIntegrity extends ModuleIntegrity {
  /**
   * How many rows in scope come from each arm.
   *
   * earnings is the one module with a live ledger beside a paper one, and these tables span BOTH
   * on purpose while the analytics and strategy detail follow a mode toggle. That split is the
   * page's sharpest way to mislead, so the mix is stated rather than left to the per-row badges.
   *
   * `books` here is the RESERVED sense -- the paper-vs-live ledger designation, not a variant.
   * It keeps the word on purpose; see the vocabulary table in docs/conventions/working-rules.md.
   */
  books: { live: number; paper: number };
  /** `old -> new` per break: this schema records what actually changed, not just that it did. */
  breakDetail: Array<{ key: string; from: string | null; to: string | null }>;
}

export interface EarningsPayload {
  /** The CLOSED trades across both books, newest first -- the history table. Open positions are
   *  the positions page's (`/api/earnings/analytics`, `/api/earnings/live`). */
  trades: Paged<EarningsTradeRow>;
  totals: EarningsTradeTotals;
  /** The strategies with a close in the era and date range, for the history's strategy filter. */
  strategies: string[];
  reviews: Paged<EntryReviewRow>;
  integrity: EarningsIntegrity;
}

// ---- GEX ----

export interface GexRegimeRow {
  symbol: string;
  tradeDate: string;
  ts: string;
  spot: number | null;
  netGex: number | null;
  netGexVol: number | null;
  zeroGamma: number | null;
  callWall: number | null;
  putWall: number | null;
}

/**
 * What bounds a GEX reading. There is no measurement-breaks table here; the things that make these
 * numbers untrustworthy are staleness and truncation instead.
 */
export interface GexIntegrity {
  /** Age of the newest regime row per symbol — a flip read is a claim about NOW. */
  latest: Array<{ symbol: string; ageSeconds: number | null }>;
  /** Regime rows recorded on the latest session, stated without a threshold. */
  sessionDate: string | null;
  sessionRows: number;
  /**
   * `daily_closes` currency per symbol. This is the suite's only multi-year series, and SPX's froze
   * silently for 22 sessions in 2026-07/08 while every other symbol stayed current — nothing on any
   * page would have shown it. `daysBehind` is measured against the FRESHEST series rather than a
   * calendar, so it needs no holiday table to be right.
   */
  closeSeries: Array<{ symbol: string; latest: string | null; daysBehind: number; rows: number }>;
}

export interface GexPayload {
  /** Most recent regime row per symbol. */
  latest: GexRegimeRow[];
  /**
   * The latest day's regime samples, newest first, PAGED.
   *
   * This was a bare array with a hidden `LIMIT 60` in the query. A session records 240-288 rows,
   * so the table showed roughly a fifth of the day and said nothing about the rest -- a silent cap,
   * which reads as "this is the whole day" when it is not.
   */
  recent: Paged<GexRegimeRow>;
  integrity: GexIntegrity;
}

// --------------------------------------------------------------------------- suite review
// Shapes mirror `packages/review`'s fact set (data/review/eod-<day>.json). The console renders that
// artifact and derives nothing from the ledgers, which is what keeps this page, the markdown render
// and the narrative from holding different opinions about a session.

export interface ReviewArm {
  arm: string;
  closed: number;
  net: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
  /** The centring rule when every entry used one — the tell for an arm that collapsed into another. */
  centredBy: string | null;
}

/** A group of arms the module's row leaves out (MEIC's `control` and `advised:*`, fact set v11), on a line of its own. */
export interface ReviewSetApart {
  group: string;
  arms: string[];
  closed: number;
  net: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
}

export interface ReviewModule {
  module: string;
  ok: boolean;
  reason: string | null;
  loopTicked: boolean | null;
  iterations: number | null;
  errors: number | null;
  /** The row's figures, closed through events: the module's, or where it sets arms apart its pooled arms' alone. */
  closed: number;
  net: number;
  gross: number;
  cost: number;
  wins: number;
  capitalAtRisk: number | null;
  onMaxRisk: number | null;
  n: number | null;
  /** Independent (session, symbol) events behind the day's trades -- review's `sample.effective_n`. */
  events: number | null;
  /** The writer's flag: every trade was one market event. */
  singleEvent: boolean;
  /** null = the module tracks no breaks at all, which is weaker than an empty list, not stronger. */
  breaks: string[] | null;
  suspectedBreak: { ratio: number; trades: number; trailingMedian: number } | null;
  expectedBasis: string | null;
  expected: number | null;
  observed: number | null;
  carriedPositions: number;
  carriedCapital: number | null;
  /** Carried positions whose capital was never recorded -- left out of `carriedCapital`, not counted as 0. */
  carriedCapitalUnknown: number;
  arms: ReviewArm[];
  /** What the row leaves out, one line a group that traded; empty where nothing was set apart. */
  setApart: ReviewSetApart[];
}

export interface ReviewSession {
  session: string;
  status: string;
  factVersion: number | null;
  generatedAt: string | null;
  modules: ReviewModule[];
  note: string | null;
}

export interface ReviewPayload {
  sessions: string[];
  current: ReviewSession | null;
  /**
   * Era totals: fact sets summed from the suite's declared era (`data_epoch`) onward. Was
   * `allTime` until the 2026-08-21 advisor-era cutover — a total pooled across that boundary reads
   * as one experiment when it is really two incomparable ones. Null `eraFrom` = no declared era =
   * everything, labeled accordingly.
   */
  era: {
    eraFrom: string | null;
    eraNote: string | null;
    sessions: number;
    from: string | null;
    to: string | null;
    netByModule: Record<string, number>;
    closedByModule: Record<string, number>;
    /** Per-module per-session nets in session order — the sparkline series, collected in the same
     *  pass as the totals so a line and the tile above it cannot disagree. */
    trendByModule: Record<string, Array<{ session: string; net: number }>>;
    /** Suite net per session (every readable module summed) — the Overview calendar strip's
     *  series. A session with no readable module is ABSENT, never a zero day. */
    suiteDaily: Array<{ session: string; net: number; closed: number }>;
  };
}

/**
 * The experiment guide: what each of a module's arms/profiles is, what distinguishes it, and how it
 * got here. One shape for flies' arms and MEIC's risk profiles, because the question is the same and
 * a second copy of the answer is a second copy that can drift.
 *
 * Every field is derived from what the module actually runs off — its config's own notes, the
 * settings themselves, and the ledger — rather than being written out a second time in the UI. A
 * description that lives only in the console goes stale the first time someone retunes an arm and
 * not the page, and a stale description is worse than none because it gets trusted.
 */
export interface GuideNote {
  /** The config key the text came from (`_note`, `_history_note`, …), minus the leading underscore. */
  key: string;
  text: string;
}

export interface GuideOverride {
  key: string;
  value: unknown;
  /** The base value this replaces, or null when the key has no entry in the module's defaults. */
  fallback: unknown;
  inDefaults: boolean;
  /** Stated but equal to the base value — it changes nothing. */
  matchesDefault: boolean;
  /**
   * Most siblings state this key at this same value. It may differ from the base while separating
   * this one from almost nothing — eleven of flies' twelve arms share one `entry_windows` — so it is
   * a house convention rather than a distinguisher, which is the question this view answers. The one
   * that departs from the convention still gets it as a difference, which is right: that departure
   * is exactly what the arm is testing.
   */
  sharedByMostArms: boolean;
}

/** A fact the config cannot show on its own, derived the way the engine derives it. */
export interface GuideDerived {
  label: string;
  value: string;
  detail: string | null;
}

export interface ExperimentGuideEntry {
  name: string;
  enabled: boolean;
  /** Disabled but present in the ledger — a finished experiment, not a typo. */
  retired: boolean;
  /** In the ledger but gone from the config entirely — explains rows the History tab still shows. */
  removed: boolean;
  /** The arm's one line, plain English, from its config `_summary`; null where none is written. */
  summary: string | null;
  /** When it started measuring (`_since`, or pmcc's `from`), ISO date. */
  since: string | null;
  /** When it stopped (`_retired`), ISO date. */
  retiredOn: string | null;
  notes: GuideNote[];
  overrides: GuideOverride[];
  derived: GuideDerived[];
  firstSession: string | null;
  lastSession: string | null;
  positions: number;
}

export interface ExperimentGuide {
  module: "flies" | "meic" | "calendars" | "pmcc" | "curve" | "contango" | "bwb";
  mode: TradingMode;
  /** What the module calls these — "arm" or "risk profile". */
  unit: string;
  /** Notes attached to the block as a whole (e.g. a retired width sweep). */
  groupNotes: GuideNote[];
  /** Dates either side of which sessions must not be pooled, from the module's own record. */
  breaks: Array<{ date: string; scope: string; kind: string; reason: string }>;
  entries: ExperimentGuideEntry[];
  /** True when the config could not be read — the page says so rather than showing none. */
  configMissing: boolean;
}

// ---- PMCC ----
//
// Paper-only: there is no live DB and no live loop, so nothing here carries a `mode`. Offering a
// mode toggle over an arm that cannot exist would be a lie the type system can prevent.
//
// Nulls are load-bearing throughout. `analytics.py` states the rule the whole module keeps: `None`
// never means zero, because "not recorded" and "was zero" are different facts. Every nullable field
// below is one the reader must leave null rather than defaulting.
//
// 2026-08-23 redesign (measurement break, see packages/pmcc/CLAUDE.md): TQQQ (American, physical
// settlement), single-arm (`control` + one synthetic `advised:<experiment>` arm per advisor experiment), with XSP (Mini-SPX,
// European, cash-settled) added the same day as a second symbol run as a separate population under
// the identical rule set. The old `keltner`/`roll` arms,
// the Keltner-channel gate and the roll chain are RETIRED going forward — there is no more keltner
// readiness/series to mirror, and `pmcc_management_events` will never again record `roll_short`.
// `rollCount`/`PmccRoll` stay in this file only because the columns/rows are additive history: a
// pre-redesign row can carry a nonzero `roll_count` or a recorded roll, and the history tab still
// needs to render that era honestly. Every NEW row will report `rollCount: 0` and an empty
// `rolls` array — read a nonzero value here as pre-2026-08-23 history, not a live behavior.

/** One open position, mirroring `analytics.worksheet()` plus its latest usable short mark. */
export interface PmccOpenPosition {
  positionId: string;
  symbol: string;
  arm: string;
  /** `open`, or `short_settled` — the short expired ITM and its shares await next-session disposal. */
  status: string;
  longStrike: number | null;
  longExpiration: string | null;
  shortStrike: number | null;
  shortExpiration: string | null;
  entrySpot: number | null;
  netDebit: number | null;
  /** Contracts of the structure -- what a per-share debit or max loss is multiplied by (x100). */
  quantity: number | null;
  /** The opening debit in whole-position dollars, signed (negative: paid). The standard's `entry`. */
  entryCash: number | null;
  entryNetTv: number | null;
  entryWeeklyYieldPct: number | null;
  downsideProtectionPct: number | null;
  breakeven: number | null;
  /** Shorts rolled so far. A held-long position rolls every week; a weekly (control) position never
   *  rolls after the 2026-08-23 redesign, and a pre-redesign row may carry a historical value. */
  rollCount: number | null;
  /** `held_long` (a ~1-year long, entered 240-540 days out) or `weekly` (control's ~21-DTE long),
   *  read off the ledger's own `entry_long_dte`, the same rule the review's facts use. */
  lifecycle: "held_long" | "weekly";
  /** Latest usable short-leg mark. Null means no usable mark yet — never render it as 0. */
  currentShortTv: number | null;
  currentSpot: number | null;
  lastMarkAt: number | null;
  /** Per-position early-assignment exposure, from `analytics.exposure()`. */
  exposedTicks: number;
  markedTicks: number;
  /**
   * The widest leg spread AT ENTRY, as a fraction of that leg's mid, and in dollars per share.
   *
   * Sits beside the yield because on deep-ITM legs the two are the same size: a structure quoting a
   * $3.55 spread to capture $0.36 of time value is not a thin edge, it is a negative one, and the
   * yield alone cannot say so.
   */
  entryMaxSpreadPct: number | null;
  entryMaxSpreadAbs: number | null;
  entrySession: string;
  /** Mark-to-market, module convention: gross is mid-priced and cost-free, net is gross - fees. */
  unrealisedGross: number | null;
  unrealisedNet: number | null;
  /** Costs INCURRED so far. No settlement fee is in it -- settlement has not happened. */
  feesToDate: number | null;
}

/** Per-arm, per-symbol results over CLOSED positions — `analytics.headline()`. */
export interface PmccArmCell {
  arm: string;
  /** Pmcc's config no longer holds this arm (`core.registry`); false where it cannot say. */
  history: boolean;
  symbol: string;
  positions: number;
  grossPnl: number | null;
  /** The ledger's TOTAL cost (fees + slippage + settlement), NOT trading fees: never show it under a
   *  "fees" header -- split it through the module's trade-cash function (calendars, 2026-10-06). */
  fees: number | null;
  /** `gross_pnl - fees`, the suite's one net convention. Null if either side is unrecorded. */
  netPnl: number | null;
  winRate: number | null;
  rolls: number | null;
}

/** A symbol's declared ex-dividend calendar. A lapsed table refuses entries loudly, by design. */
export interface PmccDividendRow {
  symbol: string;
  declaredThrough: string | null;
  exDates: string[];
  /** Within 14 days of lapsing (or already lapsed) — a ~9DTE short can span past it before then. */
  refreshDue: boolean;
}

/** The honesty surface: everything that bounds how far the paper net can be trusted. */
export interface PmccIntegrity {
  exposure: { positionsWithExposure: number; exposedTicks: number; markedTicks: number };
  dividends: PmccDividendRow[];
  markCoverage: {
    session: string | null;
    marks: number;
    refused: number;
    refusalShare: number | null;
    refusals: Array<{ reason: string; n: number }>;
  };
  /** Columns the ledger has that this console build does not know — the writer is newer than this page. */
  schemaDrift: string[];
  measurementBreaks: Array<{ date: string; key: string; note: string | null }>;
}

export interface PmccPayload {
  /** The resolved session every card on the page names. Null when the module has never run. */
  session: string | null;
  /** False when the store is absent — "has not run here", which is not an error. */
  dbPresent: boolean;
  openPositions: PmccOpenPosition[];
  openCount: number;
  /** Closed results per (arm, symbol), scoped to `eraScope`. */
  arms: PmccArmCell[];
  /** Every era on file with its closed-position count, newest first; rows with no era stamp are
   *  `pre-redesign`. */
  eras: Array<{ era: string; trades: number; label?: string }>;
  /** The module's own `CURRENT_ERA`. */
  currentEra: string;
  /** What `arms` is scoped to: an era key, or "ALL". */
  eraScope: string;
  integrity: PmccIntegrity;
  today: {
    attempts: Array<{
      symbol: string;
      arm: string;
      outcome: string;
      n: number;
      blockDetail: string | null;
      bestYield: number | null;
    }>;
    /** `symbol` is null for an event whose position row could not be joined (e.g. the position was
     *  since purged) -- rendered as "every symbol" rather than dropped. */
    events: Array<{ symbol: string | null; action: string; reason: string; executed: boolean; gate: string | null; n: number }>;
    lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
  };
  /** The declared knobs the cards render against — thresholds, not preferences. */
  params: {
    tvCloseThreshold: number | null;
    /**
     * Whether the pre-redesign early-tv-exhaustion exit is live. Config-level `defaults` reads
     * false/off by default; the only place it can be true in practice is a frozen
     * `advised:<experiment>` row's `advice_params` overlay, since control itself always holds to
     * `short_expiration`. Rendered so the page can say WHICH exit rule a arm is running under.
     */
    tvManagedExit: boolean | null;
    assignmentExposureTv: number | null;
    longDeltaMin: number | null;
    longDeltaMax: number | null;
    symbols: string[];
    /** Per-symbol settlement style ("physical" | "cash"), read straight through from the module's
     *  own `settlement_style` config map. A symbol absent here means config doesn't declare one for
     *  it either. Cash-settled symbols (XSP) are European-exercise: no early-assignment exposure to
     *  measure and no ex-dividend refusal check — see `assignment_exposed`/`_entry_guards` in the
     *  module. Physical symbols (TQQQ) carry both. */
    settlementStyle: Record<string, string>;
  };
}

/** One short leg in a cycle's chain. Rolls append, so a cycle can hold several. */
export interface PmccShortLeg {
  legRole: string;
  strike: number | null;
  expiration: string | null;
  /** traded | rolled | expired | assigned | cash_settled */
  closeKind: string | null;
  closeValue: number | null;
}

/** Historical only since the 2026-08-23 redesign retired the roll arm — a cycle opened after that
 *  date will never have one of these. Kept so pre-redesign history renders honestly. */
export interface PmccRoll {
  session: string | null;
  oldStrike: number | null;
  newStrike: number | null;
  oldExpiration: string | null;
  newExpiration: string | null;
  netRollCredit: number | null;
}

/** Shares delivered by a physically-settled ITM short, booked at the SETTLEMENT SPOT, not the strike. */
export interface PmccAssignment {
  legRole: string;
  direction: string;
  shares: number | null;
  basis: number | null;
  strike: number | null;
  status: string;
  disposedSession: string | null;
  disposalPrice: number | null;
  sharePnl: number | null;
}

/** One completed cycle: entry through exit, with the whole short chain it took to get there. */
export interface PmccCycleRow extends TradeMoney {
  /** The fee TOTAL (`fees` in the ledger) -- what the cycle detail's breakdown splits. The standard's
   *  `fees` column is trading fees only, beside settlement and slippage. */
  feesTotal: number | null;
  positionId: string;
  symbol: string;
  arm: string;
  entrySession: string;
  closedSession: string | null;
  status: string;
  exitReason: string | null;
  longStrike: number | null;
  longExpiration: string | null;
  entrySpot: number | null;
  settlementSpot: number | null;
  netDebit: number | null;
  entryNetTv: number | null;
  entryWeeklyYieldPct: number | null;
  rollCount: number | null;
  itmSettlements: number | null;
  grossPnl: number | null;
  fees: number | null;
  netPnl: number | null;
  /**
   * The fee stack, split.
   *
   * `fees` is the total and stays the one number net subtracts, but a total hides which half did the
   * damage. On this module's first session 98% of it was slippage — the commissions were $2.48
   * against $123.12 of crossing deep-ITM spreads — and a single figure cannot show that.
   */
  entryCost: number | null;
  exitCost: number | null;
  entrySlippage: number | null;
  exitSlippage: number | null;
  /** Widest leg spread at entry — see PmccOpenPosition for why it rides beside the yield. */
  entryMaxSpreadPct: number | null;
  entryMaxSpreadAbs: number | null;
  shorts: PmccShortLeg[];
  rolls: PmccRoll[];
  assignments: PmccAssignment[];
}

export type PmccHistory = Paged<PmccCycleRow> & { totals: TradeTotals };

export interface PmccMeta {
  arms: string[];
  symbols: string[];
  sessions: string[];
}

// ---- PMCC: the position tracker and the arms' weekly A/B (2026-10-04) ----
//
// Bridged, not mirrored (console CLAUDE.md: "mirror a query, bridge a derivation"): the module's
// own `tracker.value_at` values a position as of any instant, and these are its JSON with keys
// camelised by `services/pmccTrackerBridge.ts`. Money is the suite's layout: signed whole-position
// dollars, net after every cost, null for "not recorded" or "not priceable" -- never zero.

/** Costs booked by an instant, split the suite's way. `basis` says where they were read from. */
export interface PmccTrackerCosts {
  basis: "legs" | "position";
  fees: number | null;
  slippage: number | null;
  settlement: number | null;
  total: number | null;
}

export interface PmccTrackerHeader {
  longCost: number | null;
  longValue: number | null;
  longGain: number | null;
  shortRealised: number | null;
  shortOpen: number | null;
  shares: number | null;
  gross: number | null;
  costs: PmccTrackerCosts | null;
  net: number | null;
  returnOnLongCost: number | null;
  returnOnNotional: number | null;
  underlyingSinceOpen: number | null;
  daysInTrade: number | null;
  netDelta: number | null;
  extrinsicCaptured: number | null;
  longExtrinsicDecay: number | null;
  netExtrinsic: number | null;
  shortsSold: number;
  notional: number | null;
  /** The two exits that close a held-long position, from its own effective params; null for a
   *  weekly position. `stopNetAt` is null for an arm with no stop. */
  exits: PmccTrackerExits | null;
}

export interface PmccTrackerExits {
  /** Net to date at which the stop closes everything: -stop_loss_frac x the long's cost. */
  stopNetAt: number | null;
  /** Net to date less `stopNetAt`: how far the position is from its stop, in dollars. */
  stopRoom: number | null;
  /** The session the long reaches long_close_dte and the position closes for a new one. */
  longCloseOn: string;
  longDte: number;
}

export interface PmccTrackerLot {
  opened: string;
  expiration: string;
  spotOpen: number | null;
  strike: number;
  quantity: number;
  cost: number | null;
  priceNow: number | null;
  valueNow: number | null;
  gain: number | null;
  extrinsicPaid: number | null;
  extrinsicNow: number | null;
  deltaNow: number | null;
  status: string;
}

export interface PmccTrackerCurrentShort {
  stockAtSale: number | null;
  strike: number;
  expiration: string;
  premium: number | null;
  intrinsicAtSale: number | null;
  extrinsicAtSale: number | null;
  extrinsicNow: number | null;
  decayedPct: number | null;
  extrinsicOnLongCostPct: number | null;
  projected: number | null;
  breakeven: number | null;
  dte: number;
  next: { expiryRollAt: string; decayRollBelow: number | null; breachAt: number | null };
}

/** One short call the position sold, in the trade standard's order: entry + exit = gross; gross -
 *  fees - slippage = net. An open short's `exit` is its mark, not a trade. */
export interface PmccTrackerShort {
  n: number;
  legRole: string;
  status: string;
  opened: string | null;
  closed: string | null;
  daysHeld: number | null;
  spotOpen: number | null;
  spotClose: number | null;
  strike: number;
  expiration: string;
  sold: number | null;
  bought: number | null;
  entry: number | null;
  exit: number | null;
  how: string | null;
  why: string | null;
  gross: number | null;
  fees: number | null;
  slippage: number | null;
  net: number | null;
  extrinsicSold: number | null;
  extrinsicLeft: number | null;
  extrinsicCaptured: number | null;
}

/** A week valued at its own close (the last row at "now", or at the position's close). */
export interface PmccTrackerWeek {
  week: string;
  weekEnd: string;
  priced: boolean;
  spot: number | null;
  longMark: number | null;
  shortOpen: number | null;
  shortRealised: number | null;
  costs: number | null;
  net: number | null;
  change: number | null;
  returnOnLongCost: number | null;
  returnOnNotional: number | null;
  netDelta: number | null;
}

export interface PmccTracker {
  position: {
    positionId: string;
    symbol: string;
    arm: string;
    era: string | null;
    status: string;
    exitReason: string | null;
    entrySession: string;
    closedSession: string | null;
    quantity: number;
    entrySpot: number | null;
    rollCount: number | null;
    exposureTicks: number | null;
    lifecycle: string;
  };
  header: PmccTrackerHeader;
  longLots: PmccTrackerLot[];
  currentShort: PmccTrackerCurrentShort | null;
  shorts: PmccTrackerShort[];
  weeks: PmccTrackerWeek[];
  integrity: {
    exposureTicks: number | null;
    unpricedWeeks: number;
    weeksWithoutAShort: string[];
    costsBasis: string | null;
  };
  asOf: number;
}

export interface PmccTrackerIndexRow {
  positionId: string;
  symbol: string;
  arm: string;
  era: string | null;
  lifecycle: string;
  status: string;
  entrySession: string;
  closedSession: string | null;
  shorts: number;
  net: number | null;
}

/** Per (arm, symbol, ISO week): the change in net P&L over that week, and its running total. */
export interface PmccWeeklyRow {
  arm: string;
  symbol: string;
  week: string;
  weekEnd: string;
  change: number;
  cumulative: number;
  positions: number;
  unpriced: number;
}

/** A bridged read: the module's answer, or the reason it could not give one. */
export interface PmccBridged<T> {
  ok: boolean;
  data: T | null;
  error: string | null;
}

// --------------------------------------------------------------------------- calendars (dc_week)
//
// The weekly double-calendar module is a forward EXIT-PARAMETER EXPERIMENT, so its read model is
// shaped around two questions rather than a P&L: did this week enter, and what does the derived
// policy table say — beside the validation that says whether to believe it.

/** The week's computed anchors. Comes from `clock.week_plan`, never re-derived here. */
export interface CalendarsWeekPlan {
  weekOf: string;
  entrySession: string;
  frontExpiration: string;
  backExpiration: string;
  /** `dc_4_7` for the ordinary week, `dc_3_6` after a Monday holiday. Tags never pool. */
  structure: string;
}

export interface CalendarsLeg {
  legRole: string;
  occSymbol: string;
  expiration: string;
  strike: number | null;
  optionType: string;
  action: string;
  entryMid: number | null;
  status: string;
  /** `traded` or `cash_settled` — a sold leg and an expired one are different exits. */
  closeKind: string | null;
  closeValue: number | null;
}

/** One side (put or call) of one arm's double calendar. Two of these make a week's structure. */
export interface CalendarsPosition {
  positionId: string;
  weekOf: string;
  entrySession: string;
  arm: string;
  side: string;
  symbol: string;
  structure: string;
  frontExpiration: string;
  backExpiration: string;
  strike: number | null;
  quantity: number | null;
  entryDebit: number | null;
  /** The opening debit in whole-position dollars, signed (negative: paid). The standard's `entry`. */
  entryCash: number | null;
  entrySpot: number | null;
  entryEm: number | null;
  entryEmPct: number | null;
  entryFrontIv: number | null;
  entryBackIv: number | null;
  entryTermStructure: number | null;
  status: string;
  exitReason: string | null;
  closedSession: string | null;
  settlementSpot: number | null;
  itmSettlements: number | null;
  grossPnl: number | null;
  fees: number | null;
  /** `gross - fees`. Null if either side is unrecorded — an open week has no net, not a zero one. */
  netPnl: number | null;
  legs: CalendarsLeg[];
  /** Mark-to-market while open; `grossPnl`/`netPnl` stay null until the week settles. */
  unrealisedGross: number | null;
  unrealisedNet: number | null;
  /** Costs INCURRED so far. No settlement fee is in it -- settlement has not happened. */
  feesToDate: number | null;
}

/** Per-arm, per-structure results over CLOSED positions — `analytics.headline()`. */
export interface CalendarsArmCell {
  arm: string;
  structure: string;
  positions: number;
  weeks: number;
  grossPnl: number | null;
  /** Trading fees only. Until 2026-10-06 this was the ledger's TOTAL cost, shown under "fees". */
  fees: number | null;
  settlementFees: number | null;
  slippage: number | null;
  /** gross - fees - settlement - slippage. */
  netPnl: number | null;
  winRate: number | null;
}

/**
 * What the entry day did with its one window.
 *
 * Entry is unconditional by design, so a week with no position is never "no setup" — it is a
 * refusal, and the refusal has a name. This is the card that has to answer it.
 */
export interface CalendarsEntryWindow {
  session: string | null;
  windowStart: string | null;
  windowEnd: string | null;
  attempts: Array<{
    outcome: string;
    n: number;
    firstTs: string | null;
    lastTs: string | null;
    spot: number | null;
    em: number | null;
    putStrike: number | null;
    callStrike: number | null;
    putDebit: number | null;
    callDebit: number | null;
  }>;
  /** True when the session actually opened positions, not merely when it attempted. */
  entered: boolean;
  /** The collapsed journal's word for why the week went untraded, with its occurrence count. */
  skipReason: string | null;
  skipOccurrences: number;
  /**
   * The feed ledger for the entry session (`dc_snapshots`), summed.
   *
   * A stretch of refused rows is a feed problem and a stretch with NO rows is the loop not running
   * — without these counts those two silences look identical, which is the whole reason the module
   * keeps the table.
   */
  feed: { ticks: number; fresh: number; stale: number; spotTicks: number } | null;
}

/** Per settled week: the expected move measured at entry against the move actually realized. */
export interface CalendarsEmRow {
  weekOf: string;
  structure: string;
  expectedMove: number | null;
  realizedMove: number | null;
  ratio: number | null;
}

export interface CalendarsIntegrity {
  markCoverage: {
    session: string | null;
    marks: number;
    refused: number;
    refusalShare: number | null;
    refusals: Array<{ reason: string; n: number }>;
  };
  schemaDrift: string[];
  measurementBreaks: Array<{ date: string; key: string; note: string | null }>;
  /** `tick_cadence.json` — the mark path's resolution, which bounds how precisely a trigger replays. */
  tickCadence: { seconds: number | null; since: string | null } | null;
  dividends: Array<{ symbol: string; declaredThrough: string | null; exDates: string[]; refreshDue: boolean }>;
  /** Declared per symbol. A symbol declared as neither style is refused at entry. */
  settlement: Array<{ symbol: string; style: string | null }>;
  /** Delivered shares still held — the weekend exposure a cash-settled leg never has. */
  openShareAssignments: number;
}

export interface CalendarsPayload {
  session: string | null;
  dbPresent: boolean;
  /** The next entry's week anchors, from the module's own clock. Null if the bridge could not run. */
  plan: CalendarsWeekPlan | null;
  planError: string | null;
  currentWeek: { weekOf: string | null; positions: CalendarsPosition[] };
  entryWindow: CalendarsEntryWindow;
  openPositions: CalendarsPosition[];
  arms: CalendarsArmCell[];
  emVsRealized: CalendarsEmRow[];
  integrity: CalendarsIntegrity;
  today: {
    lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
    decisions: Array<{ arm: string; reason: string; accepted: boolean; occurrences: number; lastTs: string | null }>;
  };
  params: {
    symbols: string[];
    quantity: number | null;
    emFactor: number | null;
    entryWindowStart: string | null;
    entryWindowEnd: string | null;
    exitWindowStart: string | null;
    exitWindowEnd: string | null;
    maxQuoteAgeSeconds: number | null;
    maxLegSpreadPct: number | null;
    arms: Array<{ name: string; enabled: boolean }>;
  };
}

/** One policy's result inside one structure tag. Tags are separate buckets and never pool. */
export interface CalendarsPolicyBucket {
  structure: string;
  weeks: number;
  /** Weeks whose recorded path could answer this policy. A hole is excluded, never scored zero. */
  derivable: number;
  totalNet: number | null;
  avgNet: number | null;
  winRate: number | null;
  worst: { weekOf: string; netPnl: number } | null;
}

export interface CalendarsPolicyRow {
  policy: string;
  buckets: CalendarsPolicyBucket[];
}

/**
 * The exit-policy table and the validation it travels with.
 *
 * The module's seventh honesty rule is that no surface shows the ranking without the reason to
 * believe it, so these arrive from one call and are rendered together or not at all.
 */
export interface CalendarsPoliciesPayload {
  ok: boolean;
  error: string | null;
  weeksConsidered: number;
  caveat: string | null;
  policies: CalendarsPolicyRow[];
  validation: {
    compared: number;
    ok: boolean;
    mismatches: Array<{
      weekOf: string;
      arm: string;
      derivedNet: number | null;
      realNet: number | null;
      diff: number | null;
      reason: string | null;
    }>;
  } | null;
}

/** One row per week in the ledger, per arm — the history tab's index. */
/**
 * One week of one arm: its call and put calendars, in the trade table standard (`TradeMoney`).
 * `quantity` is the contracts per structure (null if they differ), `price` the week's combined
 * debit per share (signed negative); exit and net stay null until every position -- delivered shares
 * included -- has closed, so a partial week never reads as a finished one.
 */
export interface CalendarsWeekRow extends TradeMoney {
  weekOf: string;
  structure: string;
  entrySession: string;
  arm: string;
  positions: number;
  closed: number;
  entryDebit: number | null;
  entrySpot: number | null;
  settlementSpot: number | null;
}

export interface CalendarsWeeks {
  rows: CalendarsWeekRow[];
  /** Over FINISHED weeks only: an open week's result is not a result yet. */
  totals: TradeTotals;
}

// ---- curve (VXX term-structure roll-yield harvest) ----
//
// Paper-only, credential-free, three arms (`control`/`noflip`/`hook`) plus the advisor's synthetic
// twin. `curve_regime` is the module's second product -- one row per session, written whether or
// not any arm trades -- so the payload carries it as its own series, not merely as context for a
// position. `None` never means zero, the same rule every other module's analytics layer states.

/** One open position, mirroring `analytics.worksheet()` plus its latest usable close-cost mark. */
export interface CurveOpenPosition {
  positionId: string;
  symbol: string;
  arm: string;
  status: string;
  shortStrike: number | null;
  longStrike: number | null;
  expiration: string | null;
  entrySpot: number | null;
  entryCredit: number | null;
  entryWidth: number | null;
  entryMaxLoss: number | null;
  /** Contracts of the structure -- what a per-share debit or max loss is multiplied by (x100). */
  quantity: number | null;
  /** The opening credit in whole-position dollars, signed. The standard's `entry`. */
  entryCash: number | null;
  entryCreditPctOfWidth: number | null;
  entryRatio: number | null;
  entryRegime: string | null;
  entryHook: boolean;
  exposureTicks: number | null;
  /** Latest usable close-cost mark. Null means no usable mark yet -- never render it as 0. */
  currentCloseCost: number | null;
  currentSpot: number | null;
  entrySession: string;
  /** Mark-to-market, module convention: gross is mid-priced and cost-free, net is gross - fees. */
  unrealisedGross: number | null;
  unrealisedNet: number | null;
  /** Costs INCURRED so far. No settlement fee is in it -- settlement has not happened. */
  feesToDate: number | null;
}

/** The curve names for the shared costs shapes (`types/costs.ts`), kept so existing imports read. */
export type CurveArmCell = ArmMoneyRow;
export type CurveEntryOutcomes = EntryOutcomes;

export interface CurveAssignmentRow {
  positionId: string;
  legRole: string;
  symbol: string;
  assignedSession: string;
  direction: string;
  shares: number;
  basis: number | null;
  strike: number | null;
  status: string;
  disposedSession: string | null;
  disposalPrice: number | null;
  sharePnl: number | null;
  fees: number | null;
}

/** One session's regime row -- `curve_regime`, written every session, traded or not. */
export interface CurveRegimeRow {
  tradeDate: string;
  ratio: number | null;
  regime: string | null;
  hook: boolean | null;
  vix: number | null;
  vix3m: number | null;
  usable: boolean;
  refusal: string | null;
}

/** `analytics.flip_divergence()` -- the noflip comparison's real, effective sample. */
export interface CurveFlipDivergence {
  flipDivergenceCount: number;
  controlFlipExits: number;
  note: string;
}

export interface CurveIntegrity {
  exposure: { positionsWithExposure: number; exposedTicks: number; markedTicks: number };
  markCoverage: {
    session: string | null;
    marks: number;
    refused: number;
    refusalShare: number | null;
    refusals: Array<{ reason: string; n: number }>;
  };
  /** Whether today's `curve_regime` row exists and is usable -- the series' own continuity check. */
  regimeToday: { present: boolean; usable: boolean; refusal: string | null };
  schemaDrift: string[];
  measurementBreaks: Array<{ date: string; key: string; note: string | null }>;
}

export interface CurvePayload {
  /** The resolved session every card on the page names. Null when the module has never run. */
  session: string | null;
  /** False when the store is absent -- "has not run here", which is not an error. */
  dbPresent: boolean;
  openPositions: CurveOpenPosition[];
  openCount: number;
  arms: CurveArmCell[];
  /** Entry outcomes per arm since `outcomesSince` (the latest measurement break, else all time). */
  entryOutcomes: CurveEntryOutcomes[];
  outcomesSince: string | null;
  /** The same count over every session on file, the structures before the boundary included. */
  entryOutcomesAll: CurveEntryOutcomes[];
  assignments: CurveAssignmentRow[];
  flipDivergence: CurveFlipDivergence;
  /** The regime series, oldest first -- `analytics.regime_series()`. */
  regimeSeries: CurveRegimeRow[];
  integrity: CurveIntegrity;
  today: {
    lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
  };
  params: {
    contangoMax: number | null;
    hookThreshold: number | null;
    profitTakePct: number | null;
    closeDte: number | null;
    assignmentExposureTv: number | null;
  };
}

/** One completed cycle: entry through exit. */
export interface CurveCycleRow extends TradeMoney {
  positionId: string;
  symbol: string;
  arm: string;
  entrySession: string;
  closedSession: string | null;
  status: string;
  exitReason: string | null;
  shortStrike: number | null;
  longStrike: number | null;
  expiration: string | null;
  entrySpot: number | null;
  settlementSpot: number | null;
  entryCredit: number | null;
  entryWidth: number | null;
  entryRatio: number | null;
  entryRegime: string | null;
  entryHook: boolean;
}

export type CurveHistory = Paged<CurveCycleRow> & { totals: TradeTotals };

export interface CurveMeta {
  arms: string[];
  symbols: string[];
  sessions: string[];
}

// --------------------------------------------------------------------------------------------
// bwb (SPX daily-laddered put broken-wing butterfly, the 1-3-2 add-on trigger experiment).
// `None` never means zero, the same rule every other module's analytics layer states -- the
// module's own worksheet()/headline()/fire_counts()/trigger_coverage() are what each type mirrors.

/** One open position, mirroring `analytics.worksheet()`. */
export interface BwbOpenPosition {
  positionId: string;
  symbol: string;
  arm: string;
  status: string;
  bodyStrike: number | null;
  nearStrike: number | null;
  farStrike: number | null;
  expiration: string | null;
  entrySpot: number | null;
  entryCredit: number | null;
  entryMaxLoss: number | null;
  /** Contracts of the structure -- what a per-share debit or max loss is multiplied by (x100). */
  quantity: number | null;
  /** The fly's opening credit in whole-position dollars, signed (credit +). */
  entryCash: number | null;
  /** The add-on's credit, whole position, once its trigger has fired; null until then. */
  addOnCash: number | null;
  /** Persisted trigger latches -- never held only in loop memory (a supervisor restart mid-session
   * must not amnesia a morning touch). */
  peakAbsDelta: number | null;
  belowFlipSeen: boolean;
  armedAt: string | null;
  addonFiredAt: string | null;
  /** The add-on put credit spread's strikes: short the higher, long the lower. Both null until it
   *  fires. They are what turns the fly into a 1-3-2, so once it has fired they are the shape of
   *  the position now -- not a detail of how it got here. */
  addonShortStrike: number | null;
  addonLongStrike: number | null;
  addonCredit: number | null;
  /** Latest usable close-cost mark. Null means no usable mark yet -- never render it as 0. */
  currentCloseCost: number | null;
  currentSpot: number | null;
  entrySession: string;
  /** Mark-to-market, module convention: gross is mid-priced and cost-free, net is gross - fees. */
  unrealisedGross: number | null;
  unrealisedNet: number | null;
  /** Costs INCURRED so far (entry + any add-on entry). The settlement fee is not in it yet. */
  feesToDate: number | null;
}

/** Per-arm, per-symbol results over CLOSED positions -- `analytics.headline()`. */
export interface BwbArmCell {
  arm: string;
  symbol: string;
  positions: number;
  grossPnl: number | null;
  /** The ledger's TOTAL cost (fees + slippage + settlement), NOT trading fees: never show it under a
   *  "fees" header -- split it through the module's trade-cash function (calendars, 2026-10-06). */
  fees: number | null;
  netPnl: number | null;
  winRate: number | null;
}

/** Per-arm add-on fire counts -- `analytics.fire_counts()`. The plan's own honesty rule: the
 * real effective sample for an arm-vs-control comparison is the fire count, not the trade count --
 * until an arm's add-on fires its rows are byte-identical to control's by construction. */
export interface BwbFireCount {
  arm: string;
  positions: number;
  fired: number;
  fireRate: number | null;
}

export interface BwbIntegrity {
  triggerCoverage: {
    session: string | null;
    ticks: number;
    refused: number;
    refusalShare: number | null;
    /** The two halves of `measured`, separately — see the module's `trigger_coverage()`. */
    noSpot: number;
    noFlip: number;
    /** Refusal text -> count, so the page names the input that failed. */
    reasons: Record<string, number>;
    /** Ticks recorded and NONE measured: a defect, not thin data. */
    totalFailure: boolean;
  };
  markCoverage: {
    session: string | null;
    marks: number;
    refused: number;
    refusalShare: number | null;
  };
  schemaDrift: string[];
  measurementBreaks: Array<{ date: string; key: string; note: string | null }>;
}

export interface BwbEntryAttempt {
  ts: string;
  symbol: string;
  arm: string;
  outcome: string;
  credit: number | null;
}

export interface BwbManagementEvent {
  positionId: string;
  occurredAt: number;
  action: string;
  reason: string;
  executed: boolean;
  gate: string | null;
}

export interface BwbPayload {
  /** Which book this came from: `paper_trades.db` or the live pilot's `live_trades.db`. */
  mode: TradingMode;
  /** The resolved session every card on the page names. Null when the module has never run. */
  session: string | null;
  /** False when the store is absent -- "has not run here", which is not an error. */
  dbPresent: boolean;
  openPositions: BwbOpenPosition[];
  openCount: number;
  arms: BwbArmCell[];
  fireCounts: BwbFireCount[];
  /** The daily-ladder correlation caveat, surfaced beside the counts per the module's own honesty
   * rule -- concurrent positions share regime context, so rows are not independent samples. */
  correlationCaveat: string;
  entryAttemptsToday: BwbEntryAttempt[];
  managementEventsToday: BwbManagementEvent[];
  integrity: BwbIntegrity;
  today: {
    lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
  };
}

/** One completed position: entry through settlement. */
export interface BwbCycleRow {
  positionId: string;
  symbol: string;
  arm: string;
  entrySession: string;
  closedSession: string | null;
  status: string;
  exitReason: string | null;
  bodyStrike: number | null;
  nearStrike: number | null;
  farStrike: number | null;
  expiration: string | null;
  entrySpot: number | null;
  entryCredit: number | null;
  armedAt: string | null;
  addonFiredAt: string | null;
  /** The add-on put credit spread's strikes; null where it never fired (2026-09-26). */
  addonShortStrike: number | null;
  addonLongStrike: number | null;
  addonCredit: number | null;
  quantity: number | null;
  /** The trade table standard (docs/conventions/money-layout.md): whole-position dollars, signed cash flow.
   *  entry + add-on + exit = gross; gross − fees − settlement − slippage = net. bwb prices fills at
   *  mid and CHARGES slippage as a cost, so here it is subtracted -- except on a broker-reconciled
   *  row, whose real fills already carry it (`slippage` null there). */
  entryCash: number | null;
  /** The add-on's credit, whole position, when it fired; null when it never did (2026-09-26). */
  addOnCash: number | null;
  exitCash: number | null;
  exitKind: "closed" | "settled" | "expired" | null;
  grossPnl: number | null;
  /** Trading fees; with settlement folded in where the split was never recorded. */
  fees: number | null;
  settlementFees: number | null;
  slippage: number | null;
  netPnl: number | null;
}

/**
 * The trade table standard's money columns (docs/conventions/money-layout.md), shared
 * by the position modules whose ledgers keep one accounting (calendars, pmcc, curve): whole-position
 * dollars, signed cash flow, entry + exit = gross, gross − fees − settlement − slippage = net.
 */
export interface TradeMoney {
  quantity: number | null;
  /** Net entry price per share, signed: credit +, debit −. The one per-share column. */
  price: number | null;
  entryCash: number | null;
  exitCash: number | null;
  exitKind: "closed" | "settled" | "expired" | "assigned" | null;
  grossPnl: number | null;
  /** Trading fees; with settlement folded in where the split was never recorded. */
  fees: number | null;
  settlementFees: number | null;
  /** Charged as a cost in these modules, and subtracted. */
  slippage: number | null;
  netPnl: number | null;
}

/** Totals over every row a history matches — never the rendered page. */
export interface TradeTotals {
  positions: number;
  gross: number;
  fees: number;
  settlementFees: number;
  slippage: number;
  net: number;
}

/** Totals over every completed position the history filter matches — never the rendered page. */
export interface BwbHistoryTotals {
  positions: number;
  gross: number;
  fees: number;
  settlementFees: number;
  slippage: number;
  net: number;
}

/** `totals` is null when no completed position matched -- an empty book has no net, not a zero one. */
export type BwbHistory = Paged<BwbCycleRow> & { mode: TradingMode; totals: BwbHistoryTotals | null };

export interface BwbMeta {
  mode: TradingMode;
  arms: string[];
  symbols: string[];
  sessions: string[];
}

/** How often MEIC's arms reached the SAME entry decision on the same tick. */
export interface MeicDivergence {
  date: string | null;
  /** Ticks where at least two arms both evaluated, so agreement is defined. */
  ticks: number;
  /** Share of those ticks where every evaluating arm reached the same outcome. */
  allAgreeRatePct: number | null;
  /** One row per arm pair, `arms` reading "a vs b". */
  pairs: Array<{ arms: string; ticks: number; agreementRatePct: number | null }>;
  /** The outcomes seen, most common first — what the arms were agreeing or disagreeing ABOUT. */
  outcomes: Array<{ outcome: string; count: number }>;
}

// ---- MEIC summary slide (the one-read payload) ----
// Declared in @console/shared so the server reader and the slide cannot drift apart: the server
// builds it, the slide renders it, and this file is the contract between them. Money follows the
// suite's one layout (net = gross − fees, settlement its own column, signed cash flow).

/** A signal breakdown row — the module's own bucket and measures (`readMeicDeepAnalytics`). */
export interface MeicSummaryBreakdown {
  bucket: string;
  trades: number;
  winPct: number | null;
  avgNet: number | null;
}

export interface MeicSummarySlice {
  mode: TradingMode;
  /** The window the numbers answer for: ISO bounds, null = open, with the label the toolbar shows. */
  window: { from: string | null; to: string | null; label: string };
  /** The era bound in force — null means "ALL". */
  era: string | null;
  hero: {
    trades: number;
    sessions: number;
    gross: number;
    /** Trading fees; the fee TOTAL when `settlement` is n/r (the split was never recorded). */
    fees: number;
    /** Null (n/r) when any settled row in the window never recorded its settlement split. */
    settlement: number | null;
    slippage: number;
    /** Null (n/r) while any settled row in the window never recorded its fees (`feesMissing`). */
    net: number | null;
    credit: number;
    /** The window's settled trades, fee-adjusted — the one rate covering everything realised. */
    winPct: number | null;
    wins: number;
    /** Sessions whose net was positive / negative over the window — the rings' session arc. */
    daysWon: number | null;
    daysLost: number | null;
    openTrades: number;
    /** The held condors marked at the stream cache's mid, as the Live page marks MEIC's (`meicOpenMark`):
     *  entry credit plus the close at the mark, less fees to date, before closing costs. Null where the
     *  window does not reach today's session or nothing is held. `value` is n/r while any held condor
     *  could not be marked (a partly filled entry, a leg without a fresh quote, a past session's row
     *  left open, no fees recorded); `unmarked` says how many. A condor with one side stopped is marked
     *  whole, and its stopped side is in `net` too: `booked` is that part, taken off once when the two are
     *  added. Optional for an older server. */
    openMark?: { value: number | null; at: string | null; unmarked: number; basis: string; booked?: number } | null;
    /** Capital at risk over open rows: the module's own formula, mirrored (readMeicOpenExposure). */
    openRisk: number;
    /** Settled trades that never recorded their fees; while above zero `net` is null. */
    feesMissing: number;
    /** Per-trade nets' shape (summary.ts). Optional so an older server's payload still renders. */
    shape?: SummaryShape;
  };
  /** Net kept of premium sold, clamped −50..+50 for the gauge needle; `captureRawPct` unclamped
   *  for the label. Null when no premium was collected. */
  capturePct: number | null;
  captureRawPct: number | null;
  /** Return on risk — the review fact set's `on_max_risk`, mirrored: net ÷ the window's capital
   *  at risk, capital = (wing width − credit) × multiplier × quantity summed over the same settled
   *  rows the hero's money sums (core.ledgers._meic_closed._capital). `rorPct` clamped
   *  −100..+100 for the gauge needle — a defined-risk trade's return lives inside those bounds
   *  up to fee drag — `rorRawPct` unclamped for the label. Null when the window's settled rows
   *  carry no usable capital. `coverage` says how many settled rows could support the
   *  computation ("10/10"), so a partial denominator is never read as a whole one. */
  returnOnRisk: { capitalAtRisk: number | null; rorPct: number | null; rorRawPct: number | null; coverage: string | null };
  /** Leg outcomes per wing: credit SOLD (per-side net is not a ledger fact), leg state counts, and
   *  `stopCost`, the DEBIT paid to close the stopped sides in whole-position dollars (the exit price
   *  × multiplier × quantity; not the stop's net). `other` holds states a newer ledger may add. */
  legs: Array<{
    side: "put" | "call";
    credit: number;
    /** Expired worthless: held to the bell and out of the money. */
    expired: number;
    stopped: number;
    /** Held to the bell and settled in the money, whatever status the ledger gave the leg. */
    settled: number;
    /** Closed before the bell without a stop (a half-stopped condor's held side is not counted), or a state a newer ledger added. */
    other: number;
    stopCost: number;
    /** What settling in the money cost, and that plus `stopCost`, whole-position dollars. Optional for an
     *  older server. */
    settleCost?: number;
    paidBack?: number;
  }>;
  /** How the premium became the gross, per closed condor and added up: `premium` − `stops` − `settled` −
   *  `early` = `hero.gross`, to the cent. `settled` is the settle value of sides held to the bell; a
   *  force-closed condor's recorded settle value was never paid, so it is left out, and what closing
   *  early cost (with any old row whose exits were never split by side) is `early`, over `earlyTrades`.
   *  Optional for an older server. */
  exits?: { premium: number; stops: number; settled: number; early: number; earlyTrades: number };
  /** Both sides together, with legs settled in the money told apart from worthless ones: clean = both expired worthless, double-stop
   *  = both stopped, fee bar = avg fee over avg credit sold. Nulls when no legs are recorded. */
  pairs: { trades: number; clean: number; cleanPct: number | null; doubleStopPct: number | null; breakevenBarPct: number | null };
  /** Entry-hour bands (ET), the deep-analytics bucket verbatim, over the window. `net` is the
   *  window's total over the bucket; `avg` the net per trade (the bar the card draws —
   *  opportunity and edge are different questions); `winPct` over the bucket's SETTLED trades,
   *  a number, never a tint — colour carries sign, never a verdict. */
  entryTime: Array<{
    hour: string;
    label: string;
    offSession: boolean;
    net: number | null;
    count: number;
    avg: number | null;
    winPct: number | null;
  }>;
  /** The gate's ledger: one row per outcome, dominant block_detail beside it, and the
   *  market-at-refusal sketch aggregated from exactly the refused rows the outcomes count. */
  evaluations: {
    evaluated: number;
    filled: number;
    refused: number;
    outcomes: Array<{ outcome: string; n: number; dominantDetail: string | null }>;
    market: { gexNegPct: number | null; medianIvRank: number | null; quality: string | null };
  };
  /** By arm over the window: the hero's money per arm plus the arm's own slice of the gate. `net` is
   *  null (n/r) while any of the row's settled condors never recorded its fees, as the hero's is. */
  arms: Array<{
    arm: string;
    symbol: string;
    evaluated: number;
    filled: number;
    refused: number;
    dominant: string | null;
    net: number | null;
  }>;
  /** What the pooled figures above left out (`meicSetApartGroup`): one line per group that traded
   *  in the window, its settled trades and net over the same rows the hero sums. Empty when an arm
   *  is picked, and optional so an older server's payload still renders. `net` is null (n/r) while
   *  any of the group's settled condors never recorded its fees. */
  setApart?: Array<{ group: MeicSetApartGroup; arms: number; trades: number; net: number | null }>;
  /** Era-window signal breakdowns — the module's own buckets and measures. */
  delta: MeicSummaryBreakdown[];
  wing: MeicSummaryBreakdown[];
  weekday: MeicSummaryBreakdown[];
}
