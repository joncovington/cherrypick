import type { AutomationDayLeg, AutomationDecisionKind } from "./automationsDay.js";

/**
 * The automations' decisions tab: every decision of a range, one per automation per session it was due, and every
 * trade that ended (`GET /api/automations/decided`, over the module's `cli decided`); one of them opened
 * (`/decided/one`); and the rule it turned on, on each session (`/decided/rule`). What a decision was, and why, is
 * the module's; the server narrows and counts. Minutes are minutes after midnight, New York.
 */

/** A decision once it is made; `pending` is today's, still to come. */
export type AutomationDecidedKind = Exclude<AutomationDecisionKind, "pending">;

/** One automation on one session. */
export interface AutomationDecidedCell {
  session: string;
  /** Null: it was not due, and something else happened that day. */
  kind: AutomationDecisionKind | null;
  /** What kept it out, in a few words; null when it entered or has still to decide. */
  out: string | null;
  brief: string | null;
  /** When it entered, or when its window opens as it is set now. */
  minute: number | null;
  tries: number;
  /** Its trades that ended that day, and how many of those ended by a roll. */
  ended: number;
  rolled: number;
}

export interface AutomationDecidedRow {
  name: string;
  symbol: string;
  structure: string | null;
  /** Switched on now. */
  on: boolean;
  decided: number;
  entered: number;
  /** Oldest first; a session with nothing of its own has no cell. */
  cells: AutomationDecidedCell[];
}

export interface AutomationDecidedReason {
  out: string;
  kind: AutomationDecidedKind;
  count: number;
  names: string[];
}

export interface AutomationEnded {
  positionId: string;
  name: string;
  symbol: string;
  session: string;
  /** Null for one that expired: its settlement is booked before the open. */
  minute: number | null;
  reason: string | null;
  opened: string;
  net: number | null;
}

export interface AutomationsDecided {
  ok: boolean;
  error: string | null;
  /** No ledger on this machine. */
  absent: boolean;
  today: string;
  options: { automations: string[]; symbols: string[] };
  /** Every session of the range that holds anything, oldest first, whichever automation is picked. */
  sessions: string[];
  /** The ones with no record of each try. */
  unrecorded: string[];
  decided: number;
  counts: Record<AutomationDecidedKind, number>;
  pending: number;
  /** How many automations and sessions those decisions are of, and the sessions with an entry. */
  automations: number;
  sessionsDecided: number;
  sessionsEntered: number;
  /** Trades a roll opened: not entries, and in none of the counts. */
  rolledInto: number;
  trades: number;
  /** The most decisions first. */
  reasons: AutomationDecidedReason[];
  rows: AutomationDecidedRow[];
  /** The days a trade ended, with the sum of the nets recorded. */
  ends: Array<{ session: string; net: number | null; noNet: number; trades: AutomationEnded[] }>;
}

export interface AutomationTry {
  minute: number;
  entered: boolean;
  read: string | null;
  word: string;
}

/** `check` is the engine's own name for it; "due" and "events" stand for several that passed or were not reached. */
export interface AutomationRuleRead {
  check: string;
  label: string;
  state: "ok" | "bad" | "rest";
  read: string | null;
  needs: string | null;
}

export interface AutomationDecidedOne {
  ok: boolean;
  error: string | null;
  name: string;
  session: string;
  kind: AutomationDecisionKind | "not_due";
  out: string | null;
  words: string | null;
  /** The session has a record of each try. */
  recorded: boolean;
  window: [number, number] | null;
  maxOpen: number | null;
  /** The gate it turned on, where that read a number. */
  turnedOn: { label: string; read: string | null; needs: string | null; passed: boolean } | null;
  tries: AutomationTry[];
  /** The last try's, as the automation stood then. */
  rules: AutomationRuleRead[];
  /** It was stopped again after the last try the record holds: no reading and no rules are kept for that. */
  later: boolean;
  opened: {
    positionId: string;
    minute: number | null;
    expiration: string;
    quantity: number;
    legs: AutomationDayLeg[];
    /** A share, and the whole position's cash: signed, at the middle price. */
    price: number | null;
    cash: number | null;
    maxLoss: number | null;
    closedOn: string | null;
    reason: string | null;
    net: number | null;
  } | null;
  /** When each automation was first decided that session, as recorded. */
  times: Record<string, number>;
}

export interface AutomationRulePoint {
  session: string;
  value: number | null;
  read: string | null;
  passed: boolean | null;
  entered: boolean;
  recorded: boolean;
}

export interface AutomationDecidedRule {
  ok: boolean;
  error: string | null;
  /** False: that session turned on nothing with a number. */
  found: boolean;
  label: string;
  needs: string | null;
  bounds: Array<{ side: "min" | "max"; value: number; read: string }>;
  scale: [number, number] | null;
  points: AutomationRulePoint[];
  due: number;
  /** Older or newer sessions of the range that were not read. */
  leftOut: number;
  reached: number;
  passed: number;
  closest: { session: string; read: string | null } | null;
  /** Its range was different on some of them. */
  changed: boolean;
}
