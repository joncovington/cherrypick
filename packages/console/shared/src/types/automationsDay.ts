import type { ModelledCounts, ModelledKind } from "../modelled.js";

/**
 * One automations session as it happened (`python -m cherrypick.automations.cli day`), for the
 * today page. Every state and every figure is the module's: the console words and draws them.
 * Money is whole-position dollars, signed; net is gross − fees − settlement − slippage at the suite's
 * slippage model. A null is "none", never a zero.
 */

/** What became of an automation's decision that day. */
export type AutomationDecisionState = "entered" | "passed" | "no_data" | "pending";

/** One word for an automation's card: its most telling position's state, else its decision's. */
export type AutomationDayState = "settling" | "settled" | "closed" | "entered" | "held" | AutomationDecisionState;

export interface AutomationDayGate {
  gate: string;
  label: string;
  value: number | null;
  /** The value as read, with its unit ("-0.69%"). */
  read: string | null;
  /** The rule in the Builder's words ("It enters only when today's move is between 0 and 0.7%."). */
  rule: string | null;
}

export interface AutomationDayDecision {
  state: AutomationDecisionState;
  /** The step of the decision that stopped it (`entries.step`), null when it entered. */
  step: string | null;
  /** Why it did not enter, in plain words; null when it entered. */
  words: string | null;
  gate?: AutomationDayGate;
  /** Its entry window by its own rule ("12:20–12:24"). */
  window: string | null;
  /** How many ticks gave its last refusal. */
  checks: number | null;
}

export interface AutomationDayLeg {
  name: string | null;
  right: "C" | "P" | string | null;
  /** Contracts per structure, signed: + bought, − sold. */
  side: number | null;
  strike: number | null;
  expiry: string | null;
  /** A leg on a later expiry than the position's own. */
  far: boolean;
}

export interface AutomationDayMark {
  time: string | null;
  value: number;
  spot: number | null;
}

/** What settling at the last recorded spot would book: the engine's own settlement, estimated. */
export interface AutomationDaySettling {
  estimated: true;
  spot: number;
  minute: number;
  time: string | null;
  exitValue: number;
  gross: number;
  fees: number;
  settlement: number;
  slippage: number;
  net: number;
  /** The estimate settles a far leg at its floor: a modelled close, not a measured one (#1686). */
  floorSettled: boolean;
}

export interface AutomationDayExit {
  reason: string | null;
  session: string | null;
  time: string | null;
  settlePrice: number | null;
  exitValue: number | null;
  gross: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  net: number | null;
  /** It settled with a far leg at its floor: its net is that floor, not a measured close (#1686). */
  floorSettled: boolean;
  /** Every way the close was modelled rather than measured, the floor among them; empty when measured. */
  modelled: ModelledKind[];
}

export type AutomationPositionDayState = "settling" | "settled" | "closed" | "entered" | "held";

export interface AutomationDayPosition {
  positionId: string;
  symbol: string;
  state: AutomationPositionDayState;
  entrySession: string;
  entryTime: string | null;
  entryMinute: number | null;
  entrySpot: number | null;
  expiration: string;
  quantity: number;
  legs: AutomationDayLeg[];
  entryMid: number;
  entryValue: number;
  entryFees: number | null;
  entrySlippage: number | null;
  /** When its exit closes it on its expiry day ("15:30"), where the rule says. */
  closesAt: string | null;
  /** The session's last usable mark, at the mid. */
  mark: AutomationDayMark | null;
  changeToday: number | null;
  unrealised: number | null;
  settling: AutomationDaySettling | null;
  exit: AutomationDayExit | null;
}

export interface AutomationDayMoney {
  realised: number | null;
  settling: number | null;
  change: number | null;
  unrealised: number | null;
  /** Of the closes in `realised`, how many settled at a floor (#1686). */
  realisedFloor: number;
  /** `realised` without them; null when no measured close is left. */
  realisedPriced: number | null;
  /** Of the closes in `realised`, how many carry each modelled kind, the floor among them; only the kinds with one. */
  realisedModelled: ModelledCounts;
  /** Of the settling estimates, how many settle at a floor; counted only, no figure without them. */
  settlingFloor: number;
}

export interface AutomationDayCard extends AutomationDayMoney {
  name: string;
  symbol: string | null;
  group: string | null;
  /** It was due this session (a register row, or due later today). */
  due: boolean;
  state: AutomationDayState;
  decision: AutomationDayDecision | null;
  positions: AutomationDayPosition[];
}

export interface AutomationDayPath {
  openMinute: number;
  closeMinute: number;
  /** [minute, spot] a minute at a time, 09:30 to the close. */
  points: Array<[number, number]>;
  first: { minute: number; time: string; spot: number };
  last: { minute: number; time: string; spot: number };
  low: number;
  high: number;
  /** A stretch after the open with no price recorded. */
  gap: { from: string; to: string; fromMinute: number; toMinute: number } | null;
}

export interface AutomationDayAheadItem {
  time: string | null;
  name: string;
  /** `half_day`: the next session is an early close, so no automation is due. */
  kind: "settles" | "closes" | "due" | "half_day";
  words: string;
  holds?: number;
  maxOpen?: number | null;
}

export interface AutomationDayCounts {
  due: number;
  entered: number;
  passed: number;
  noData: number;
  pending: number;
  settling: number;
  settled: number;
  closed: number;
  open: number;
}

export interface AutomationsDay {
  ok: boolean;
  error: string | null;
  /** No ledger on this machine yet. */
  absent: boolean;
  session: string | null;
  weekday: string | null;
  isToday: boolean;
  sessionOver: boolean;
  halfDay: boolean;
  tradingDay: boolean;
  sessions: string[];
  previous: string | null;
  next: string | null;
  paths: Record<string, AutomationDayPath | null>;
  cards: AutomationDayCard[];
  notDue: Array<{ name: string; weekdays: string; holding: boolean }>;
  off: number;
  retired: number;
  counts: AutomationDayCounts;
  book: AutomationDayMoney;
  ahead: { session: string; weekday: string; items: AutomationDayAheadItem[] } | null;
}
