/** The ladder's changes under test (`cli changes`, `cli changes --live`). Every dollar, range and reading is the
 *  module's: an arm beside the one it changes a rule of, over the lots both could have bought. */
import type { LadderRule } from "./ladderArms.js";

/** `ready` and `leaning` are the suite's readings; `cant` a range that holds zero; `same` no gap at any close;
 *  `unused` a rule no lot has reached yet; `short` fewer sessions than are read. */
export type LadderChangeState = "ready" | "leaning" | "cant" | "same" | "unused" | "short";

export interface LadderChangeRule extends LadderRule {
  size: { lot_dollars: number; min_shares: number; max_open_lots: number; max_open_lots_total: number };
}

export interface LadderChange {
  arm: string;
  against: string;
  /** The first day counted: the later of the two starts, or a rule change since. Null before both have run. */
  since: string | null;
  restarted: boolean;
  differs: Array<"entry" | "drop" | "target" | "gain" | "size">;
  rules: { own: LadderChangeRule; against: LadderChangeRule };
  sessions: number;
  /** Sessions with no price for a held fund: the next one carries them. */
  unpriced: number;
  /** The last session both had a price for: the row's figures are as of its close. */
  to: string | null;
  /** Sold net plus open lots after fees, on the lots bought from `since`, at the last session that is over. */
  total: { own: number; against: number } | null;
  gap: number | null;
  /** Per session, with its 95% range; null under the fewest sessions read. */
  mean: number | null;
  range: [number, number] | null;
  direction: "better" | "worse" | "even" | null;
  to_go: number | null;
  /** Counted lots a falling target has reached; null where the change is another rule. */
  used: number | null;
  state: LadderChangeState;
  /** Lots bought before `since`, on neither side of the gap. */
  left_out: { own: number; against: number };
  /** `[session, mean, low, high]` from the third session on. */
  path: Array<[string, number, number, number]>;
}

export type LadderLimits = Partial<
  Record<"lot_dollars" | "max_open_lots" | "max_open_lots_total" | "max_open_lots_per_group" | "max_open_dollars", number>
>;

export interface LadderRuleChange {
  date: string;
  kind: "start" | "joined" | "limits" | "rule";
  key: string;
  /** Empty for a change that reached every arm. */
  arms: string[];
  restarts: boolean;
  was: string | null;
  now: string | null;
  limits: { was: LadderLimits | null; now: LadderLimits | null } | null;
  note: string | null;
  sessions: number;
}

export interface LadderChanges {
  ok: true;
  mode: "paper";
  date: string;
  /** The last session that is over: every figure is as of its close. */
  to: string | null;
  min_sessions: number;
  changes: LadderChange[];
  rules: LadderRuleChange[];
}

export interface LadderLiveChanges {
  ok: true;
  mode: "live";
  date: string;
  to: string | null;
  since: string | null;
  arm: string | null;
  funds: string[];
  limits: LadderLimits | null;
  bought_by: Array<{ entry: string; target: string; lots: number }>;
  rules: LadderRuleChange[];
}
