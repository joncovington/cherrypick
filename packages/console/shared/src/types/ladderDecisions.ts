/** The ladder's decisions tab: one session's log and whether the loop saw every minute, and every buy skipped since it
 *  began (`cli decisions [--live]`, `decisions.py`). */
import type { LadderDay } from "./ladderDay.js";

/** One line of a session's log. Times are HH:MM Eastern; `price` and `value` as the ledger signs them. */
export interface LadderLogEntry {
  at: string | null;
  to: string | null;
  /** `bought`, `sold`, `place`, `cancel`, `refused`, `no_buy`, `alert`, and the module's other kinds. */
  kind: string;
  code: string | null;
  symbol: string | null;
  side: string | null;
  shares: number | null;
  price: number | null;
  /** A buy's cash, or a sale's net. */
  value: number | null;
  checks: number | null;
  /** Orders sent in one minute for one reason are one entry, their prices in `prices`. */
  orders: number;
  prices?: Array<number | null>;
  /** Written every day whatever happened: shown only in the whole log. */
  routine: boolean;
}

export interface LadderWatchGap {
  from: string;
  to: string;
  /** `no_check`, `broker_unread`, `not_armed`, `positions_unreadable`, `cash_unreadable`, `no_quote`. */
  kind: string;
  minutes: number;
}

export interface LadderWatch {
  from: string;
  to: string;
  /** When the day's hours end: 17:00 on a half day, whose extended trading ends then. */
  until: string;
  minutes: number;
  /** The minutes nothing was missed in. */
  full: number;
  gaps: LadderWatchGap[];
}

interface LadderDecisionsDay {
  ok: true;
  date: string;
  sessions: LadderDay["sessions"];
  today: LadderDay["today"];
  hours: { start: string; end: string };
  half_day: boolean;
}

export interface LadderArmStep {
  state: "bought" | "skipped" | "waiting" | "not_traded" | "no_step";
  price: number | null;
  at: string | null;
  why: string | null;
  /** Lots held on the fund at the session's close, and the most it may hold. */
  held: number;
  cap: number | null;
  bought: number;
}

export interface LadderDecisionsArm {
  arm: string;
  enabled: boolean;
  since: string | null;
  /** The full sessions on record since then. */
  sessions: number;
  steps: Record<string, LadderArmStep>;
  /** Buys skipped, by the limit that stopped them: once for each fund on each day. */
  skips: Record<string, number>;
  log: LadderLogEntry[];
}

export interface LadderFundLow {
  symbol: string;
  low: number | null;
  low_at: string | null;
}

export interface LadderDecisions extends LadderDecisionsDay {
  mode: "paper";
  live_arm: string | null;
  twin_arm: string | null;
  funds: LadderFundLow[];
  arms: LadderDecisionsArm[];
  skipped: number;
  /** `checked`: the minutes the loop ran, quotes or not. `quotes` has only the funds it read that session. */
  watch: LadderWatch & { checked: number; quotes: Record<string, LadderWatchGap[]> };
}

export interface LadderLiveStep {
  step: number;
  price: number;
  state: "bought" | "skipped" | "waiting";
  at: string | null;
  why: string | null;
  shares: number | null;
  value: number | null;
}

export interface LadderLiveSkip {
  date: string;
  symbol: string;
  at: string | null;
  step: number;
  price: number;
  low: number;
  why: string;
}

export interface LadderOrderRow {
  side: string;
  symbol: string;
  shares: number;
  price: number;
  step: number | null;
  placed_date: string | null;
  placed_at: string | null;
  /** `filled`, `part_filled`, `resting`, `day_end`, `stopped`, `full`, `replaced`, `cancel_refused`, `broker`, `other`. */
  end: string;
  ended_date: string | null;
  fill_price: number | null;
}

export interface LadderAlertRow {
  date: string;
  at: string | null;
  to: string | null;
  code: string;
  symbol: string | null;
  checks: number;
}

export interface LadderLane {
  side: "buy" | "sell";
  symbol: string;
  lot: string | null;
  price: number | null;
  spans: Array<[string, string]>;
  fills: string[];
}

export interface LadderLiveDecisions extends LadderDecisionsDay {
  mode: "live";
  arm: string;
  dry_run: boolean;
  /** Live's first order or lot; null before one. */
  since: string | null;
  funds: Array<LadderFundLow & { ref_close: number | null; bid: number | null; steps: LadderLiveStep[] }>;
  /** False where live's rule has no steps in a session to work skipped buys out from. */
  skips_known: boolean;
  /** Newest first. */
  skips: LadderLiveSkip[];
  skip_sessions: number;
  /** Whether the shown session is one of them. */
  counted: boolean;
  /** Full sessions since `since` in which no check could place an order. */
  idle_sessions: string[];
  log: LadderLogEntry[];
  orders: LadderOrderRow[];
  alerts: LadderAlertRow[];
  /** `scattered`: trouble that came and went, whose minutes are known only as a count between two times. */
  watch: LadderWatch & {
    lanes: LadderLane[];
    scattered: Array<{ from: string; to: string; kind: string; symbol: string | null; checks: number }>;
  };
}
