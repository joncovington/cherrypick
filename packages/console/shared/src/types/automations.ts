import type { ModelledCounts, ModelledKind } from "../modelled.js";
import type { MeasurementBreak, TradeMoney, TradeTotals } from "./modules.js";
import type { RegimeCuts } from "./regimeCuts.js";

/**
 * automations' read surface (packages/automations): research item 75's arms in paper. An arm is one
 * configured variant; the set of arms is NOT fixed, so every arm name on this surface comes from the
 * ledger's rows, never from a list here. A position is one structure (any number of legs) entered once
 * a session by one arm and closed by that arm's exit or held to the expiry's posted close.
 *
 * The money is the module's own and adds up on the row: `entryValue + exitValue = grossPnl` and
 * `grossPnl - fees - settlement - slippage = netPnl`, whole-position dollars, signed cash flow. `netPnl`
 * is net at the suite's slippage model (the verdict); `netStress` and `netMid` are context. The console
 * reads them and re-derives only the running sums a curve and a drawdown are made of.
 */

/** How often a Builder run's one held-out part was used, by the tool that used it. */
export interface HeldOutByTool {
  ideas: number;
  grid: number;
  variants: number;
}

/** One leg of a structure: +1 bought, -1 sold. */
export interface AutomationsLeg {
  role: string;
  right: string;
  side: number;
  strike: number;
}

/** The latest usable mark of an open structure. */
export interface AutomationsMark {
  ts: string;
  /** What closing would bring at the mid, whole position, signed. */
  value: number | null;
  spot: number | null;
}

export interface AutomationsPosition {
  positionId: string;
  arm: string;
  symbol: string;
  status: string;
  expiration: string;
  entrySession: string;
  entryTime: string | null;
  quantity: number;
  entrySpot: number | null;
  /** The structure's net price per share at the mid, signed: a credit is +. */
  entryMid: number | null;
  /** Largest loss, whole position (positive); the capital the position ties up. */
  capital: number | null;
  /** Cash taken in (+) or paid (-) at the mid, whole position. */
  entryValue: number;
  entryFees: number;
  entrySlippage: number;
  exitReason: string | null;
  exitSession: string | null;
  exitSpot: number | null;
  exitValue: number | null;
  settlePrice: number | null;
  grossPnl: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  netPnl: number | null;
  netStress: number | null;
  netMid: number | null;
  legs: AutomationsLeg[];
  /** Latest usable mark of an open position, with the newest spot any mark recorded. */
  mark: AutomationsMark | null;
  /** entryValue + mark.value: what the position is worth now before any cost. Open positions only. */
  unrealised: number | null;
}

/** The gate that stopped an arm on a tick: the engine's first failing check and the value it read. */
export interface AutomationsGate {
  reason: string;
  check: string | null;
  value: string | null;
  /** How many ticks it refused the same way today, from the decision journal. */
  occurrences: number | null;
}

/** One arm's session as the register records it. */
export interface AutomationsEntryRow {
  arm: string;
  symbol: string;
  entrySession: string;
  /** pending (its window is not over), entered, or missed (the window closed unacted). */
  outcome: string;
  /** The last reason a tick in the window gave. */
  refusal: string | null;
  positionId: string | null;
  decidedAt: string | null;
  gate: AutomationsGate | null;
}

export interface AutomationsPayload {
  /** The loop's last session, else the newest session the register names. */
  session: string | null;
  dbPresent: boolean;
  /** Every arm the ledger names, sorted. */
  arms: string[];
  positions: AutomationsPosition[];
  /** The register's rows for `session`: each arm that was due, and how it stands. */
  today: AutomationsEntryRow[];
  measurementBreaks: MeasurementBreak[];
  lastIteration: { ranAt: number; phase: string; status: string; ageSeconds: number } | null;
}

/** A closed structure in the trade table standard: entry + exit = gross; gross - fees - settlement - slippage = net. */
export interface AutomationsHistoryRow extends TradeMoney {
  positionId: string;
  arm: string;
  symbol: string;
  expiration: string;
  entrySession: string;
  exitSession: string | null;
  /** The ET date the close was booked (`exit_time`). It differs from `exitSession` for a settlement, which books the morning after its expiry; null on a row with no recorded time. */
  bookedOn: string | null;
  exitReason: string | null;
  netStress: number | null;
  netMid: number | null;
  legs: AutomationsLeg[];
  /** The ways this close was modelled rather than measured (`MODELLED_KINDS`); empty on a measured close. */
  modelled: ModelledKind[];
}

export interface AutomationsHistory {
  rows: AutomationsHistoryRow[];
  totals: TradeTotals;
  /** Of the rows, how many settled at a floor, and the net of the others (null when none is measured). */
  floorSettled: number;
  netPriced: number | null;
  /** Of the rows, how many carry each modelled kind, the floor among them; only the kinds with one. */
  modelled: ModelledCounts;
}

/** One arm's (or all arms') closed trades, net and drawdown. Dollars, whole position. */
export interface AutomationsLine {
  trades: number;
  net: number;
  gross: number;
  fees: number;
  settlement: number;
  slippage: number;
  /** Net with fills halfway from the mid to the natural fill: context. */
  netStress: number;
  /** Net with fills at the mid: context. */
  netMid: number;
  wins: number;
  mean: number | null;
  worst: number | null;
  /** The largest peak-to-trough fall of the running net over closed trades in exit order, positive. */
  drawdown: number;
  /** The running net after each closed trade, in exit order. */
  curve: Array<{ x: string; y: number }>;
  /** The points of `curve` its largest fall runs between, `start` null where it fell from the zero before
   *  the first trade; null where it never fell. Only a group's line carries it. */
  fall?: { start: number | null; end: number } | null;
  /** Closed trades that settled with a far leg at its floor (the ledger's `floor_settled`), counted inside `net`. */
  floorSettled: number;
  /** Net without them: null when every closed trade is one. */
  netPriced: number | null;
  /** Closed trades by modelled kind, the floor among them, only the kinds with one: counted, inside `net`
   *  and (but for the floor) inside `netPriced`. */
  modelled: ModelledCounts;
}

/** What an automation holds open now, at each position's latest usable mark (`entry_value + mark_value`, gross, before closing costs). */
export interface AutomationsOpenMark {
  positions: number;
  /** Null when a held position has no usable mark yet: never a partial sum. */
  marked: number | null;
}

export interface AutomationsPerformance {
  dbPresent: boolean;
  arms: Record<string, AutomationsLine>;
  /** Each automation with a position open: how many, and their mark. Absent for one with none. */
  open: Record<string, AutomationsOpenMark>;
  /** Every arm stacked as sized. */
  combined: AutomationsLine;
}

/** An automation's research verdict, item 75's register label (`passed`, `failed`, `no_verdict`). */
export type AutomationVerdict = "passed" | "failed" | "no_verdict" | null;

export interface AutomationGroupMember {
  name: string;
  enabled: boolean;
  verdict: AutomationVerdict;
}

/** A set of like automations switched as one (`groups` in the automations config). */
export interface AutomationGroup {
  name: string;
  enabled: boolean;
  automations: AutomationGroupMember[];
}

/** What lets an automation enter, or the one thing that stops it (`automations.groupedit`): `on` (its own
 *  switch on, its group on or none, its start come), `waiting` (all but the start, which is `from`),
 *  `off_group` (its own switch on, its group off), `off_own` (its own switch off). */
/** Why an automation does or does not enter: `retired` outranks every switch (it is reinstated on its own
 *  page, then still off until switched on). */
export type AutomationState = "on" | "waiting" | "off_group" | "off_own" | "retired";

/** An automation's generic shape from its rule alone (`sketch.sketch`): the payoff at expiry as [at, value]
 *  points in nominal units (never dollars), spot 0, and whether the spacing is to scale. */
export interface AutomationShape {
  curve: Array<[number, number]>;
  exact: boolean;
}

/** One automation on the Groups pages: its OWN switch beside the state it is in, its own start, its
 *  research verdict, its underlying, whether it ships with the module and whether it has a forward rule. */
export interface GroupsEditMember {
  name: string;
  enabled: boolean;
  start: string | null;
  state: AutomationState;
  /** The date a `waiting` automation starts. */
  from: string | null;
  verdict: AutomationVerdict;
  symbol: string | null;
  /** What it trades in a few words ("Iron condor"); null with no legs. Absent from an older module. */
  structure?: string | null;
  shipped: boolean;
  forward: boolean;
  /** The start switching it on now gives it: today while its entry is more than the stream lead away, else
   *  the next trading day, or a later start it has (its own, with a forward rule). Absent from an older module. */
  on_from?: string | null;
  /** The first date its own start may be set to: today while its entry is still ahead, else the next
   *  trading day. Absent from an older module. */
  earliest?: string;
  /** The date it was retired, or null. Absent from an older module. */
  retired?: string | null;
  /** Its shape, for the icon beside its name; null with no legs. Absent from an older module. */
  shape?: AutomationShape | null;
}

/** The rule that refused a group member's entry (`groupread.REFUSALS`). */
export type GroupRefusedBy = "cap" | "share" | "unknown" | "per_day" | "max_open" | "same_side";

/** A group's limits on what its members hold together (`config.GROUP_LIMIT_KEYS`): the most entries it
 *  makes in a session, the most it holds at once, and one bet per symbol and side (or and expiry). Dated
 *  with the budget once the group has run. */
export interface GroupLimits {
  per_day?: number;
  max_open?: number;
  exclude?: "same_side" | "same_side_expiry";
}

/** A group's budget: the allocation, the cap, each member's share, and its limits. */
export interface GroupBudget extends GroupLimits {
  allocation?: number;
  max_risk?: number;
  shares?: Record<string, number>;
}

/** A group's suggested allocation (`budgets.suggested`): the most its members not retired can have at risk
 *  at once, from their own sizes and strikes; null when one has no bound, each member with why. */
export interface GroupSuggestion {
  allocation: number | null;
  members: Array<{ name: string; risk: number | null; why: string | null }>;
}

/** A group's spec as the module's `groups` block holds it (`config.groups`). */
export interface GroupSpec extends GroupLimits {
  enabled: boolean;
  start?: string;
  allocation?: number;
  max_risk?: number;
  /** Each member's percent of the allocation and the cap, at most 100 in all. */
  shares?: Record<string, number>;
}

/** A group on the Groups pages: its spec with the budget its NEXT session carries (what a change starts
 *  from), the budget today, a change waiting on a date, whether a change is dated (the group has run: a
 *  change then starts at the next session and never rewrites the budget it ran on), and the suggestion. */
export interface GroupsEditGroup extends GroupSpec {
  name: string;
  members: GroupsEditMember[];
  /** The start switching the group on now gives it: today only when every member switched on may start
   *  today. Absent from an older module. */
  on_from?: string;
  /** Absent from an older module. */
  budget?: {
    today: GroupBudget;
    pending: (GroupBudget & { from: string }) | null;
    dated: boolean;
    history: Array<GroupBudget & { from: string | null }>;
  };
  suggested?: GroupSuggestion;
}

/** `GET /api/automations/groups/budget?group=`: a group's budget read from its members' pinned backtest
 *  runs (`groupbudget.read`): the max risk that would have refused nothing the runs entered, each
 *  member's share of it (scaled to fit when their peaks fell on different sessions, with the sessions each
 *  would have been cut), and the group's worst fall in dollars. Null until every member not retired has a
 *  pinned run (`missing` names the rest), or withheld while a licensed run's results are hidden. */
export interface GroupBudgetFromBacktest {
  group: string;
  pinned: Record<string, string>;
  missing: string[];
  withheld: boolean;
  error: string | null;
  reading: {
    ok: boolean;
    why?: string;
    overlap?: [string, string];
    sessions?: number;
    max_risk?: number;
    shares?: Record<string, number>;
    scaled?: boolean;
    /** Members that held nothing in their runs: no share, the group's cap alone. */
    unshared?: string[];
    cut?: Record<string, number>;
    drawdown?: number;
    licensed: boolean;
    members: Array<{ name: string; run: string; first: string | null; last: string | null; trades: number; peak?: number }>;
  } | null;
}

/** `POST /api/automations/retire`: the save of a retire or a reinstate. */
export interface AutomationRetireResult {
  ok: boolean;
  name?: string;
  /** The date it was retired, or false once reinstated. */
  retired?: string | false;
  notes?: string[];
  error?: string;
  problems?: string[];
}

/** `GET /api/automations/groups/edit`: every group and every automation in none (`cli groups-view`). */
export interface GroupsEditView {
  today: string;
  /** The first session not yet open: where a budget change starts. */
  next_session: string;
  counts: Record<AutomationState, number>;
  groups: GroupsEditGroup[];
  ungrouped: GroupsEditMember[];
}

/** A change to the groups: every group that will have members, each spec whole, the automations that
 *  move (`null`: into no group) and the automations whose own switch flips. */
export interface GroupsChange {
  groups: Record<string, GroupSpec>;
  members: Record<string, string | null>;
  switches: Record<string, boolean>;
  /** Each automation whose own start is set, to that date; the module checks it. */
  starts?: Record<string, string>;
}

/** `POST /api/automations/groups/check`: the module's problems, what a save would write, and the view as
 *  it would be after it. */
export interface GroupsCheckResult {
  ok: boolean;
  error?: string;
  problems?: string[];
  moves?: Record<string, string | null>;
  switches?: Record<string, { enabled: boolean; start?: string }>;
  notes?: string[];
  /** What each move carries beyond the move, in the module's words: shown beside the save, as they are. */
  cautions?: string[];
  after?: GroupsEditView | null;
}

/** `GET /api/automations/groups`: every group, or the reason the package could not be asked. */
export interface AutomationGroupsResult {
  groups: AutomationGroup[];
  error: string | null;
}

/** A block's backtest label: judged as it stands, changed since, or never judged (`enrollment.labels`). */
export type BuilderBlockState = "backtested" | "changed" | "not_backtested";

export interface BuilderBlock {
  block: string;
  state: BuilderBlockState;
  /** The automation's own keys in this block, as its config resolves them. */
  keys: Record<string, unknown>;
}

/** One data need of a backtest and whether our stores cover it (`enrollment.suggestion`): our own
 *  first, a licensed (vendor) store only where they fall short and the licence allows new work. */
export interface BuilderNeed {
  field: string;
  expiry?: string;
  cadence: string;
  covered: boolean;
  source: string | null;
  /** The covering store is the vendor's: the run's result is licensed. */
  licensed: boolean;
  nearest?: { source: string; first: string | null; last: string | null; why: string | null };
  /** A covered need: the last session its store holds, where the run ends when that is before the window's. */
  through?: string;
  /** Why no store is even a candidate (none holds this expiry class at this cadence). */
  why?: string;
  /** A need for every expiry our stores miss, which they would cover for monthlies only. */
  monthly?: { source: string; first: string | null; through: string | null };
}

/** A window a Builder run may take: a span one store holds for every need (`enrollment.windows`). */
export interface BuilderWindow {
  /** What a run names; the orchestrator refuses one the module does not offer. */
  key: string;
  start: string;
  end: string;
  source: string;
  licensed: boolean;
  /** The chain store's share of the trading days in the window, when it is counted. */
  density: number | null;
  /** Under the registry's dense mark: Dolt's early years, about three days a week. */
  thin: boolean;
  /** What the store holds, in the registry's words. */
  holds: string;
}

export interface BuilderSuggestion {
  blocks: string[];
  window: [string, string];
  needs: BuilderNeed[];
  possible: boolean;
  /** Some need is covered by a licensed store. */
  licensed: boolean;
  /** One of the full set's own seven underlyings; another can be added to it. */
  full_set?: boolean;
  /** Every window our stores can replay, our own first. Absent from an older module. */
  windows?: BuilderWindow[];
}

export interface BuilderStrategyMatch {
  strategy: string;
  settings: Record<string, string | number>;
  exact: boolean;
}

export interface BuilderAutomation {
  name: string;
  group: string | null;
  symbol: string;
  /** What it trades in a few words ("Iron condor"); null where it has no legs or the module is older. */
  structure?: string | null;
  /** The strategy whose settings write its legs, or null. `exact`: they write its expiry too, so the form
   *  may change it by its settings. */
  strategy?: BuilderStrategyMatch | null;
  /** Off too while its group is off; `state` says which. */
  enabled: boolean;
  /** The state the Groups page gives it; null from an older module. */
  state?: AutomationState | null;
  note: string | null;
  start: string | null;
  register: { item: number; verdict: string } | null;
  summary: string;
  blocks: BuilderBlock[];
  forward: Record<string, unknown> | null;
  suggestion: BuilderSuggestion | null;
  /** The Builder run pinned as its backtest reference (`builder-<name>-<YYMMDDHHMM>`), or none. */
  reference: string | null;
}

/** `POST /api/automations/builder/reference`: the pin written (`run` null: unpinned). */
export interface BuilderReferenceResult {
  ok: boolean;
  name?: string;
  run?: string | null;
  error?: string;
  problems?: string[];
}

/** `GET /api/automations/builder`: every automation block by block, or why the package could not answer. */
export interface BuilderResult {
  date: string | null;
  automations: BuilderAutomation[];
  error: string | null;
}

/**
 * `POST /api/automations/builder/draft`: the module's check of one automation, or (asked by name alone)
 * the automation as the editor starts from it. `problems` empty means it can be saved. `view` is the
 * Builder row the save would show, in the CLI's shape (block labels included). Writes nothing.
 */
export interface BuilderDraftResult {
  ok: boolean;
  name?: string;
  automation?: Record<string, unknown> | null;
  problems?: string[];
  view?: Record<string, unknown> | null;
  new?: boolean;
  error?: string;
}

/** `POST /api/automations/builder/save`: the entry written, always off, or why nothing was. */
export interface BuilderSaveResult {
  ok: boolean;
  name?: string;
  added?: boolean;
  enabled?: false;
  backup?: string | null;
  problems?: string[];
  error?: string;
  code?: string;
}

/** `POST /api/automations/builder/backtest`: the explore run queued, or why it was not. */
export interface BuilderBacktestResult {
  ok: boolean;
  name?: string;
  run?: string;
  task?: number | null;
  window?: [string, string];
  source?: string | null;
  /** The window key the run took, or null for the last year. */
  key?: string | null;
  /** Replayed at one contract, the group's caps set aside. */
  one_contract?: boolean;
  /** Replayed even where the pre-flight finds the store cannot price most entries. */
  go_on?: boolean;
  error?: string;
  code?: string;
}

/** One queue row of a Builder backtest. */
export interface BuilderRunTask {
  id: number | null;
  run: string;
  status: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  exit_code: number | null;
  note: string | null;
}

/** One arm's figures as the run wrote them. */
export interface BuilderRunArm {
  sessions: number | null;
  trades: number | null;
  net: number | null;
  mean_net: number | null;
}

/** One finished Builder backtest, in brief. */
export interface BuilderRunResult {
  run: string;
  symbol: string;
  source: string;
  licensed: boolean;
  cadence: string | null;
  sessions: [string, string] | null;
  session_count: number | null;
  summary: Record<string, BuilderRunArm>;
  still_open: number | null;
  generated_at: string | null;
  /** The cumulative net by closed trade, thinned for a sparkline. */
  spark: number[];
  net: number;
  /** What this run's stored automation changed from the run before. */
  changes: BuilderRunChange[];
  /** `one_contract` for a run made at one contract; absent on a list read by an older backtest package. */
  sizing?: BuilderRunSizing;
  /** The driver's warning when the run entered under the floor of the sessions open to it. */
  entry_warning?: string | null;
}

/** How a run was sized: at one contract whatever the saved rule, or as saved. */
export type BuilderRunSizing = "one_contract" | "as_saved";

/** Sessions entered against those open to the automation, as the run's summary states them (#1702). */
export interface BuilderRunEntries {
  entered: number;
  /** Every decided session less those the automation's own rules passed over. */
  available: number;
  passed_over: number;
  /** Entered over available; null when no session was open to it. */
  share: number | null;
  floor: number;
  /** The other sessions by the step that lost them, most first. */
  lost: Array<{ step: string; sessions: number; causes: Array<{ reason: string; sessions: number }> }>;
  warning: string | null;
}

/** One exit kind's closes and how each was read (#1705). */
export interface BuilderRunCloses {
  kind: string;
  trades: number;
  net: number;
  /** Read from the store's quotes. */
  quoted: number;
  /** A near leg read at its intrinsic value. */
  estimated: number;
  /** Held to expiry with a far leg at its floor. */
  floor_settled: number;
  /** Held to expiry and settled at its print. */
  settled: number;
}

/** One automation's pre-flight: each check over the sampled sessions (#1703). */
export interface BuilderPreflightReport {
  arm: string;
  sessions: string[];
  checks: Record<
    string,
    { passed: number; failed: number; unread: number; fail_share: number | null; reasons: Record<string, number>; failed_on: string[] }
  >;
  refuse: string[];
}

/** One key that differs between two runs' stored automations. */
export interface BuilderRunChange {
  key: string;
  before: unknown;
  after: unknown;
}

/** One year (or All) of a run, by exit session: gross - fees - settlement - slippage = net. */
export interface BuilderRunYear {
  period: string;
  trades: number;
  gross: number;
  fees: number;
  settlement: number;
  slippage: number;
  net: number;
  /** Gross - fees - settlement at mid, before slippage. */
  net_mid?: number;
  /** Trades that settled with a far leg at its floor; absent on a card read by an older backtest package. */
  floor_settled?: number;
  /** P&L without those trades; null when there are none left. Absent as `floor_settled` is. */
  net_priced?: number | null;
  max_dd: number;
}

/** One exit quarter of a run; `counted` once it has enough sessions to count. */
export interface BuilderRunQuarter {
  quarter: string;
  trades: number;
  sessions: number;
  net: number;
  counted: boolean;
}

/**
 * The study kit's robustness reads over one run's trades (`automationcards.robustness_reads`):
 * in-sample, one run, never a verdict.
 */
export interface BuilderRunRobustness {
  best_sessions:
    | { k: number; n: number; insufficient: true }
    | {
        k: number;
        n: number;
        sessions: string[];
        best_net: number;
        total_net: number;
        /** The best sessions' part of a positive total; null when the total is zero or below. */
        share: number | null;
        rest_mean: number;
        rests_on_best: boolean;
      };
  /** Mean net per trade with fees and slippage scaled; settlement does not scale. */
  cost_stress: { rows: Array<{ multiplier: number; mean_net: number | null }>; pass_stress: number; survives: boolean } | null;
  /** Losses as positive dollars. Under the evidence floor only `insufficient` and the counts. */
  drawdown: {
    actual: number;
    insufficient?: true;
    evidence_trades: number;
    min_evidence?: number;
    horizon?: number;
    resamples?: number;
    drawdown_reduce?: number;
    drawdown_block?: number;
    streak_reduce?: number;
    streak_block?: number;
  };
  quarters: { rows: BuilderRunQuarter[]; min_sessions: number; counted: number; profitable: number };
}

/** One closed trade as the run recorded it. */
export interface BuilderRunTrade {
  session: string | null;
  entry_minute: string | number | null;
  exit_session: string | null;
  exit_minute: string | number | null;
  exit_kind: string | null;
  /** Settled with a far leg at its floor, not a measured close; absent on an older card. */
  floor_settled?: boolean;
  expiry: string | null;
  legs: Array<{ name?: string; right?: string; side?: number; strike?: number }>;
  quantity: number | null;
  entry_mid: number | null;
  exit_mid: number | null;
  gross: number;
  fees: number;
  settlement: number;
  slippage: number;
  net: number;
}

/** `GET /api/automations/builder/run?name=&run=`: one run's whole card. */
export interface BuilderRunCard {
  run: string;
  automation: string;
  symbol: string;
  source: string;
  store: string | null;
  cadence: string | null;
  sessions: [string, string] | null;
  session_count: number | null;
  still_open: number | null;
  generated_at: string | null;
  licensed: boolean;
  /** Absent on a card read by an older backtest package. */
  sizing?: BuilderRunSizing;
  /** The automation's saved size rule, on a one-contract run. */
  saved_size?: Record<string, unknown> | null;
  /** What the pre-flight found; null on a run made before it. */
  preflight?: { reports: BuilderPreflightReport[]; refused: string[]; went_on: boolean } | null;
  /** Null on a run whose summary did not carry them. */
  entries?: BuilderRunEntries | null;
  /** The net at each fill kind side by side, and the closes by exit kind. */
  fill_model?: { net: { mid: number; verdict: number; stress: number }; closes: BuilderRunCloses[] };
  /** The exit rules the automation ran with (its stored `exit`). */
  exit_rules?: Record<string, unknown> | null;
  /** The whole automation as the run ran it (Compare › settings); absent on a card read before #1733. */
  spec?: Record<string, unknown> | null;
  tiles: {
    net: number;
    /** The same trades at mid: gross - fees - settlement, before slippage (P&L + slippage). */
    net_mid?: number;
    gross: number;
    trades: number;
    sessions: number | null;
    per_trade: number | null;
    win_rate: number | null;
    max_dd: number;
    net_over_dd: number | null;
    /** Trades that settled with a far leg at its floor, counted inside `net`; absent on an older card. */
    floor_settled?: number;
    /** P&L without them (null when every trade is one), the figure beside the whole `net`. */
    net_priced?: number | null;
    /** The largest fall of the running P&L without them. */
    max_dd_priced?: number;
  };
  curve: Array<{ i: number; session: string | null; net: number; net_priced?: number; gross: number; dd: number }>;
  years: BuilderRunYear[];
  /** Absent on a card read by an older backtest package. */
  robustness?: BuilderRunRobustness;
  skips: Array<{ reason: string; sessions: number }>;
  previous: string | null;
  changes: BuilderRunChange[];
  trades: BuilderRunTrade[];
}

/** `GET /api/automations/builder/runs?name=`: the explore-runs list. */
export interface BuilderRuns {
  name: string;
  tasks: BuilderRunTask[];
  runs: BuilderRunResult[];
  /** Licensed results left out while the licensed-results gate is shut. */
  withheld: number;
  results_unavailable: boolean;
}

/** The idea search (#1294): entry filters for one saved automation, scored on the part of one Builder
 *  run before its split. Hypotheses only; a surviving idea is declared, then tested once. */
export type IdeaGate = "loses" | "beats_menu" | "plateau" | "stable" | "adds" | "pays_at_1_5x";

export interface IdeaHeldOutRead {
  idea: string;
  at: string;
  use: number;
  sessions: number;
  skipped: number;
  skipped_mean: number | null;
  uplift: number;
  ci: [number, number] | null;
  verdict: "passed" | "failed" | "no_verdict";
}

export interface IdeaRow {
  id: string;
  idea: string;
  conditions: string[];
  skipped: number;
  skipped_share: number;
  skipped_mean: number | null;
  skipped_ci: [number, number] | null;
  uplift: number;
  uplift_shrunk: number;
  z: number;
  p: number;
  p_menu: number;
  holm: boolean;
  bh: boolean;
  plateau: { verdict: "plateau" | "lone_peak" | "no_neighbours"; axes: Array<{ condition: string; verdict: string }> };
  stability: { folds_negative: number; stable: boolean };
  adds: { adds: boolean } | null;
  cost: { mean_by_multiplier: Record<string, number | null>; survives: boolean } | null;
  held_out: { planned_sessions: number; mde: number | null; testable: boolean };
  gates: Record<IdeaGate, boolean>;
  survives: boolean;
  /** The register row drafted when it was declared, or null. */
  declaration: Record<string, unknown> | null;
  /** Its one held-out test, once read. */
  held_out_read: IdeaHeldOutRead | null;
}

export interface IdeaSearchBrief {
  name: string;
  automation: string;
  run: string;
  symbol: string;
  source: string | null;
  sessions: [string, string];
  split: string;
  base: { sessions: number; trades: number; net: number; mean_session: number; held_out_sessions: number };
  tried: number;
  survivors: number;
  holm_survivors: number;
  bh_survivors: number;
  generated_at: string;
  licensed: boolean;
  declared: string[];
  /** How often the run's held-out part has been spent, by every idea search and grid on that run. */
  held_out_used: number;
  /** How often this result spent it. */
  held_out_used_here: number;
  held_out_by_tool: HeldOutByTool;
  /** Result files that could not be read; while above 0 the count is a floor. */
  held_out_unreadable: number;
}

export interface IdeaSearch extends IdeaSearchBrief {
  /** The register's item number of each item declared from this result, by item id (#1772). */
  items?: Record<string, number>;
  draws: number;
  null_min_median: number | null;
  rules: Record<string, number>;
  rows: IdeaRow[];
  held_out_uses: IdeaHeldOutRead[];
}

export interface IdeaSearchTask {
  id: number | null;
  search: string;
  status: string;
  queued_at: string | null;
  finished_at: string | null;
  note: string | null;
}

export interface IdeaSearches {
  name: string;
  tasks: IdeaSearchTask[];
  searches: IdeaSearchBrief[];
  withheld: number;
  results_unavailable: boolean;
}

/** The settings grid (#1294): exit and width settings for one saved automation, each a replay beside
 *  the automation's own over one Builder run's span, scored on the part before its split. Hypotheses
 *  only; a surviving setting is declared, then tested once. */
export type GridGate = "gains" | "beats_menu" | "plateau" | "stable" | "pays_at_1_5x";

export interface GridHeldOutRead {
  setting: string;
  at: string;
  use: number;
  sessions: number;
  moved: number;
  mean_change: number | null;
  gain: number;
  ci: [number, number] | null;
  verdict: "passed" | "failed" | "no_verdict";
}

export interface GridRow {
  id: string;
  axis: string;
  setting: string;
  moved: number;
  /** False for a setting that changed too few sessions to be scored (`why`). */
  scored: boolean;
  why?: string;
  mean_change?: number | null;
  change_ci?: [number, number] | null;
  gain?: number;
  gain_shrunk?: number;
  z?: number;
  p?: number;
  p_menu?: number;
  holm?: boolean;
  bh?: boolean;
  plateau?: { verdict: "plateau" | "lone_peak" | "no_neighbours" | "unmeasured" };
  stability?: { folds_positive: number; stable: boolean };
  cost?: { mean_change_at_1_5x: number | null };
  held_out?: { planned_sessions: number; mde: number | null; testable: boolean };
  gates?: Record<GridGate, boolean>;
  survives: boolean;
  declaration: Record<string, unknown> | null;
  held_out_read: GridHeldOutRead | null;
}

/** Where a replay of the automation parted from its Builder run's trades, each session once. */
export interface BaseMismatch {
  only_run: string[];
  only_replay: string[];
  differs: string[];
  /** Those of them that are half days, where the engine now makes no entry. */
  half_days: string[];
}

export interface GridBrief {
  name: string;
  automation: string;
  run: string;
  symbol: string;
  source: string | null;
  sessions: [string, string];
  split: string;
  base: { sessions: number; trades: number; net: number; held_out_sessions: number };
  tried: number;
  survivors: number;
  holm_survivors: number;
  bh_survivors: number;
  /** Whether replaying the automation gave the run's own trades again. */
  base_matches_run: boolean;
  /** Where it did not, by session; absent on a result written before it was recorded. */
  base_mismatch?: BaseMismatch | null;
  generated_at: string;
  licensed: boolean;
  declared: string[];
  /** How often the run's held-out part has been spent, by every idea search and grid on that run. */
  held_out_used: number;
  /** How often this result spent it. */
  held_out_used_here: number;
  held_out_by_tool: HeldOutByTool;
  /** Result files that could not be read; while above 0 the count is a floor. */
  held_out_unreadable: number;
}

export interface GridResult extends GridBrief {
  /** The register's item number of each item declared from this result, by item id (#1772). */
  items?: Record<string, number>;
  draws: number;
  null_max_median: number | null;
  /** Settings the module's check refused, each with its first problem; never replayed. */
  refused: Record<string, string>;
  rows: GridRow[];
  held_out_uses: GridHeldOutRead[];
}

export interface GridTask {
  id: number | null;
  grid: string;
  status: string;
  queued_at: string | null;
  finished_at: string | null;
  note: string | null;
}

export interface Grids {
  name: string;
  tasks: GridTask[];
  grids: GridBrief[];
  withheld: number;
  results_unavailable: boolean;
}

export interface GridActionResult {
  ok: boolean;
  error?: string;
  code?: string;
  grid?: string;
  task?: number | null;
  split?: string;
  row?: Record<string, unknown>;
  verdict?: GridHeldOutRead["verdict"];
}

/** The advisor's variants (#1548): up to five changes to one saved automation a model proposed from its
 *  rules alone, each replayed beside the automation over one Builder run and scored by the grid's own
 *  rules, every earlier variant on the run in the count. Hypotheses only; a survivor is declared, then
 *  tested once, and a pass is a reason to paper-test it, never a verdict. */
export interface VariantHeldOutRead extends Omit<GridHeldOutRead, "setting"> {
  variant: string;
}

/** One proposed change: the model's name for it, the change (a merge patch over the automation's
 *  settings) and its one-line hypothesis. Words and settings, never a figure from a run. */
export interface VariantWords {
  name: string | null;
  diff: Record<string, unknown> | null;
  /** The change in words, the backtest's (`variantgrid.change_words`): the page prints it as it is. */
  change_words: string;
  hypothesis: string | null;
}

export interface VariantRow extends Omit<GridRow, "held_out_read">, VariantWords {
  held_out_read: VariantHeldOutRead | null;
}

export interface VariantRefusal extends VariantWords {
  id: string;
  reason: string;
}

export interface VariantBrief extends Omit<GridBrief, "base_matches_run"> {
  /** Null when nothing was replayed (every variant refused). */
  base_matches_run: boolean | null;
  /** Earlier variants on this run counted with this batch's. */
  family: number;
  model_id: string | null;
  proposed_at: string | null;
  /** Variants refused before the replay. */
  refused: number;
}

export interface VariantBatch extends Omit<VariantBrief, "refused"> {
  /** The register's item number of each item declared from this result, by item id (#1772). */
  items?: Record<string, number>;
  draws: number;
  null_max_median: number | null;
  refused: VariantRefusal[];
  /** Changes the schema cannot express, kept as text for a person; never tested. */
  ideas: { title: string; text: string }[];
  rows: VariantRow[];
  held_out_uses: VariantHeldOutRead[];
}

export interface VariantTask {
  id: number | null;
  batch: string;
  /** The model's call (`ask`) or the replay after it. */
  part: "ask" | "replay";
  status: string;
  queued_at: string | null;
  finished_at: string | null;
  note: string | null;
}

export interface VariantBatches {
  name: string;
  tasks: VariantTask[];
  batches: VariantBrief[];
  withheld: number;
  results_unavailable: boolean;
}

export interface VariantActionResult {
  ok: boolean;
  error?: string;
  code?: string;
  batch?: string;
  tasks?: (number | null)[];
  split?: string;
  row?: Record<string, unknown>;
  verdict?: VariantHeldOutRead["verdict"];
}

export interface IdeaActionResult {
  ok: boolean;
  error?: string;
  code?: string;
  search?: string;
  task?: number | null;
  split?: string;
  row?: Record<string, unknown>;
  verdict?: IdeaHeldOutRead["verdict"];
}

/** The 10th, 50th and 90th percentile of the running net after `k` trades of the pinned run. */
export interface ReferenceBandPoint {
  k: number;
  p10: number;
  p50: number;
  p90: number;
}

/** An automation's backtest reference, from its pinned Builder run (`backtest read automation-reading`). */
export interface AutomationReference {
  run: string;
  automation: string;
  symbol: string | null;
  first: string | null;
  last: string | null;
  trades: number;
  sessions: number | null;
  /** Each last reason's count over the run's sessions (`entered` among them). */
  reasons?: Record<string, number>;
  insufficient: boolean;
  min_trades?: number;
  mean?: number;
  /** Trades that settled with a far leg at its floor (`core.floortotals`), and the mean without them (null when all are). */
  floor_settled?: number;
  mean_priced?: number | null;
  sd?: number;
  /** p10, p25, p50, p75, p90 of a trade's net: the usual range is p10 to p90. */
  percentiles?: Record<string, number>;
  entry_rate?: number | null;
  missed?: Record<string, number>;
  exits?: Record<string, number>;
  band?: ReferenceBandPoint[];
  sample_computed?: number | null;
}

export type ReadingPlace = "below" | "inside" | "above";

/** One exit kind: paper's trades that ended so, their share and net, and the run's share of the kind. */
export interface ReadingExit {
  kind: string;
  trades: number;
  share: number | null;
  net: number;
  run_share: number;
}

/** One paper trade against the reference. */
export interface ReadingRow {
  i: number;
  session: string | null;
  net: number;
  place: ReadingPlace;
  /** Where the trade falls among the run's trades, 0 to 100. */
  percentile: number;
  running: number;
  /** Settled with a far leg at its floor: a floor, not a measured close. */
  floor_settled?: boolean;
}

/**
 * `GET /api/automations/automation/reading?name=`: the automation's paper record set against its pinned
 * Builder run, computed by the backtest package. `pinned` null: no run pinned. `withheld`: the run is
 * licensed and licensed results are not shown now.
 */
export interface AutomationReading {
  name: string;
  pinned: string | null;
  withheld: boolean;
  error: string | null;
  reading: {
    state: "no_reference" | "no_trades" | "too_few" | ReadingPlace;
    licensed: boolean;
    reference: AutomationReference;
    paper: {
      trades: number;
      rows?: ReadingRow[];
      counts?: Record<ReadingPlace, number>;
      net?: number;
      mean?: number | null;
      /** Paper's floor closes, and its net and mean without them (null when every trade is one). */
      floor_settled?: number;
      net_priced?: number | null;
      mean_priced?: number | null;
      running_place?: ReadingPlace | null;
      band_at?: ReferenceBandPoint | null;
      entry: { entered: number; missed: number; rate: number | null };
      /** How paper's trades ended, each exit kind beside the run's share of it (the run's commonest first). */
      exits?: ReadingExit[];
      /** The run's band of the next trades, started from paper's running net now; empty before a trade. */
      ahead?: ReferenceBandPoint[];
    };
    sample?: { needed: number | null; basis: "declared" | "computed" | "beyond_run" | null; have: number };
  } | null;
}

/** One automation's reading, cut to a row of the vs-backtest tab (`backtest read automation-readings`). */
export interface AutomationReadingRow {
  name: string;
  group: string | null;
  /** The pinned run, or none: nothing to set paper against. */
  pinned: string | null;
  /** The pinned run is licensed and licensed results are not shown now. */
  withheld: boolean;
  error: string | null;
  state: NonNullable<AutomationReading["reading"]>["state"] | null;
  paper: {
    trades: number;
    counts: Record<ReadingPlace, number> | null;
    net: number | null;
    mean: number | null;
    /** Floor closes, and the mean without them; absent from an older backtest package: none. */
    floor_settled?: number | null;
    mean_priced?: number | null;
    entry_rate: number | null;
  } | null;
  sample: { needed: number | null; basis: "declared" | "computed" | "beyond_run" | null; have: number } | null;
  reference: {
    trades: number;
    mean: number | null;
    floor_settled?: number | null;
    mean_priced?: number | null;
    entry_rate: number | null;
    min_trades: number | null;
  } | null;
}

/** `GET /api/automations/readings`: every automation with its reading against its pinned run, in the Builder's order. */
export interface AutomationsReadings {
  automations: AutomationReadingRow[];
  error: string | null;
}

/** A step of the automation's decision, in the order the engine takes them (`automations.entries`). */
export type EntryStep = "due" | "data" | "trigger" | "limits" | "gates" | "structure" | "size";

export interface EntryCause {
  reason: string;
  count: number;
  share: number | null;
}

/** One step: the sessions that reached it, those whose last try stopped there by cause, and those past it. */
export interface EntryFunnelStep {
  step: EntryStep;
  label: string;
  reached: number;
  reached_share: number | null;
  stopped: number;
  /** The sessions past it: the last step's is what entered. */
  passed: number;
  passed_share: number | null;
  causes: EntryCause[];
}

/** The sessions an automation was due, decided ones only; `pending` its windows still open. */
export interface EntryFunnel {
  due: number;
  pending: number;
  entered: number;
  missed: number;
  rate: number | null;
  steps: EntryFunnelStep[];
  /** The step that lost the most sessions (the earlier on a tie); null when none did. */
  most_lost: { step: EntryStep; label: string; stopped: number; share: number | null } | null;
}

/** `GET /api/automations/entries`: every automation's paper funnel (`automations cli entries`). */
export interface AutomationsEntriesRow {
  name: string;
  group: string | null;
  symbol: string | null;
  enabled: boolean;
  /** False for one the register names that the config no longer does. */
  configured: boolean;
  first: string | null;
  last: string | null;
  funnel: EntryFunnel;
}

export interface AutomationsEntries {
  automations: AutomationsEntriesRow[];
  error: string | null;
}

/** One cause beside the pinned run's: its share of paper's due sessions and of the run's. */
export interface EntryCauseRow {
  reason: string;
  step: EntryStep;
  paper: number | null;
  run: number | null;
}

export interface EntryDay {
  session: string;
  outcome: "entered" | "missed" | "pending";
  reason: string | null;
  step: EntryStep | null;
}

/**
 * `GET /api/automations/automation/entries?name=`: one automation's funnel from its session register,
 * and its pinned run's through the same steps beside it (both computed by the automations package).
 * `run` is null with nothing pinned or the run withheld (licensed while licensed results are hidden).
 */
export interface AutomationEntries {
  name: string;
  pinned: string | null;
  withheld: boolean;
  error: string | null;
  reference: { run: string; licensed: boolean; first: string | null; last: string | null; sessions: number | null } | null;
  first: string | null;
  last: string | null;
  paper: EntryFunnel | null;
  run: EntryFunnel | null;
  causes: EntryCauseRow[];
  days: EntryDay[];
}

/** A pair of members' net per session, correlated two ways (`core.portfolio`). */
export interface GroupPair {
  a: string;
  b: string;
  /** Every session inside both spans, one that closed nothing counted as zero: do they lose together. */
  zero_filled: number | null;
  zero_filled_periods: number;
  /** Only sessions both closed something: when both trade, do they move together. */
  similarity: number | null;
  similarity_periods: number;
  thin: boolean;
}

/** One group read as a unit (`automations cli groups-read`). */
export interface AutomationsGroupUnit {
  name: string;
  enabled: boolean;
  allocation: number | null;
  max_risk: number | null;
  shares: Record<string, number>;
  members: string[];
  /** Its members' closed trades stacked as sized, in the performance page's line. */
  line: AutomationsLine;
  /** What its members hold open, at the middle price; null where they hold nothing. */
  open?: AutomationsOpenMark | null;
  /** Net and drawdown as shares of the allocation each trade's session carried, added (never compounded);
   *  `since` the first session counted, `changes` the dates the budget changed. Null without one. */
  against_allocation: { net: number | null; drawdown: number | null; since?: string | null; changes?: string[] } | null;
  /** The most risk held at once (session grain, an upper bound) and its share of the cap. */
  risk: { peak: number; session: string; cap: number | null; of_cap: number | null } | null;
  member_risk: Array<{
    name: string;
    share: number | null;
    peak: number | null;
    session: string | null;
    limit: number | null;
    of_limit: number | null;
  }>;
  /** Sessions missed with one of the group's rules as the last reason, by the rule that bound: its cap,
   *  a member's share, or (absent from an older module) its entries a day, its most open, the same bet. */
  refused: {
    cap: number;
    share: number;
    unknown: number;
    per_day?: number;
    max_open?: number;
    same_side?: number;
    /** `words`, what bound in `words.GROUP_REFUSED`'s words, is absent from an older module. */
    latest: Array<{ session: string; automation: string; by: GroupRefusedBy; words?: string }>;
  };
  together: {
    pairs: GroupPair[];
    effective_members: number | null;
    members_counted: string[];
    shared_periods: number;
    thin: boolean;
    drawdown: { combined: number; sum_of_arms: number; benefit: number | null };
    min_periods: number;
  } | null;
}

/** `GET /api/automations/groups/read`: every group as a unit, and the automations in none as one line. */
export interface AutomationsGroupsRead {
  groups: AutomationsGroupUnit[];
  ungrouped: { members: string[]; line: AutomationsLine; open?: AutomationsOpenMark | null };
  error: string | null;
}

/** A stored run arm whose settings are a module arm's. */
export interface ArmRunMatch {
  run: string;
  /** What the study called the arm: a match is by settings, never by name. */
  run_arm: string;
  window: string;
  first: string | null;
  last: string | null;
  sessions: number;
}

/**
 * `GET /api/arm/reading?module=&arm=`: a module arm's paper record per session against the stored run
 * whose arm has its settings (`backtest read arm-reading`). `matches` empty: no run has tried them.
 * `withheld`: the run read the vendor's store and licensed results are hidden now.
 */
export interface ArmBacktestReading {
  module: string;
  arm: string;
  unit: "session";
  matches: ArmRunMatch[];
  chosen: ArmRunMatch | null;
  /** Where the paper record starts: the module's current measurement era. */
  paper_from: string | null;
  withheld: boolean;
  error: string | null;
  reading: NonNullable<AutomationReading["reading"]> | null;
}

/** One underlying's daily-bar market label for today (`core.marketregime`), or why it has none. */
export interface ConditionsLabel {
  trend?: string | null;
  vol?: string | null;
  atr_percentile?: number | null;
  /** The last daily bar the label reads; today's own bar is never read. */
  through?: string | null;
  status?: "unmeasured";
  reason?: string | null;
}

/**
 * `GET /api/automations/automation/conditions?name=`: the automation's closed trades cut by each entry
 * session's daily-bar trend and volatility, assembled and stamped by `core.regimecuts`, with today's
 * label set against each cut (`cli conditions`). `labels` is each underlying's label for today.
 */
export interface AutomationConditions {
  name: string;
  error: string | null;
  cuts: RegimeCuts | null;
  labels: Record<string, ConditionsLabel>;
  /** Closes modelled rather than measured among the trades it reads, by kind (#1686); absent where none. */
  modelled?: ModelledCounts;
}

/** Whether a finished explore run tested the automation as it is saved now (`cli readiness`). `withheld`
 *  is the console's: a licensed run exists and licensed results are not shown. */
export interface ReadinessRun {
  state: "ready" | "earlier_edit" | "none" | "study" | "unknown" | "withheld";
  run: string | null;
  generated_at: string | null;
  /** With `earlier_edit`: the blocks that differ from the newest run's. */
  blocks: string[];
}

export interface ReadinessReference {
  state: "pinned" | "none" | "unknown";
  run: string | null;
}

/** One label an automation's skips read, asked of the module's calendar for today. */
export interface ReadinessLabel {
  label: string;
  known: boolean;
  /** The end of the covered range holding today, for a label kept as data. */
  through: string | null;
}

export interface ReadinessEvents {
  state: "covered" | "uncovered" | "none_read" | "unknown";
  labels: ReadinessLabel[];
}

/** Three things worth knowing before an automation is switched on. Warnings only: nothing reads them to
 *  refuse a switch. */
export interface AutomationReadiness {
  run: ReadinessRun;
  reference: ReadinessReference;
  events: ReadinessEvents;
}

/** `GET /api/automations/readiness`: every automation's readiness as the automations module gave it. */
export interface AutomationsReadiness {
  /** The date the events were judged for. */
  date: string | null;
  automations: Record<string, AutomationReadiness>;
  error: string | null;
}
