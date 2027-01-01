/** The ladder's help tab (`cli guide`, `guide.py`): the rule as the settings have it now, paper's and live's, and one
 *  made-up week worked by the rule. A part that does not read is null, with why. A figure is null where the arms do
 *  not share one. Every dollar is the module's. */

import type { LadderFundLevels } from "./ladderArms.js";

export interface LadderGuideArm {
  arm: string;
  entry: string;
  target: string;
  /** Live's paper twin: it takes live's settings. */
  follows: boolean;
  /** The funds it buys where it lists its own; null where it buys every one, absent from an older module. */
  symbols?: string[] | null;
  /** Each fund it buys and sells by a drop and gain of its own; absent from an older module. */
  levels?: LadderFundLevels;
}

export interface LadderGuidePaper {
  arms: LadderGuideArm[];
  /** Each buy rule an arm runs, and its step as a fraction. */
  buys: Array<{ entry: string; drop: number | null }>;
  /** Null too where an arm has its own for a fund; each fund's row then says what its arms share. */
  drop: number | null;
  gain: number | null;
  funds: Array<{
    symbol: string;
    lot_dollars: number | null;
    max_open_lots: number | null;
    /** Absent from an older module. */
    drop?: number | null;
    gain?: number | null;
  }>;
  max_open_lots_total: number | null;
  hours: { start: string; end: string };
}

export interface LadderGuideLive {
  arm: string;
  funds: string[];
  lot_dollars: number;
  /** Each fund's own lot size, `lot_dollars` where its ladder sets none. */
  sizes: Record<string, number>;
  /** The listed funds whose live ladder is switched off. */
  off: string[];
  min_shares: number;
  /** The most lots its caps let it hold open. */
  lots: number;
  max_open_dollars: number;
  /** New buys stop once the open lots are down this much: `loss_frac` of the ceiling. */
  loss_dollars: number;
  loss_frac: number;
  hours: { start: string; end: string };
  dry_run: boolean;
  /** Whether a halt cancels a waiting buy. */
  halt_cancels: boolean;
}

export interface LadderGuideLot {
  name: string;
  shares: number;
  buy: number;
  /** Days into the week, the part of the day gone after the point. */
  bought_at: number;
  sell: number | null;
  sold_at: number | null;
  /** An open lot's are at the week's last bid. */
  entry_value: number;
  exit_value: number;
  gross_pnl: number;
  fees: number;
  settlement: number;
  slippage: number;
  net_pnl: number;
}

export interface LadderGuideWeek {
  drop: number;
  gain: number;
  lot_dollars: number;
  /** Each day's first two buy steps. */
  days: Array<{ day: string; steps: number[] }>;
  /** (days into the week, price). */
  path: Array<[at: number, price: number]>;
  bid: number;
  lots: LadderGuideLot[];
  sold_net: number;
  /** The open lots' fees, were they sold at the bid. */
  open_fees: number;
  total: number;
}

export interface LadderGuide {
  ok: true;
  paper: LadderGuidePaper | null;
  paper_problem: string | null;
  live: LadderGuideLive | null;
  live_problem: string | null;
  rule: { hold_days: number; breakeven_days: number; floor: number; old_days: number; fresh_minutes: number };
  example: LadderGuideWeek;
}
