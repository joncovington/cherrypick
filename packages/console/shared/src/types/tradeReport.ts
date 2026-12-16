/**
 * A module's trade-analysis report (`cherrypick.core.tradereport`), as the module wrote it: one file per
 * mode (`trade_report-paper.json`, `trade_report-live.json`), never pooled. The console derives no figure
 * from it. A figure the writer could not compute for want of a net is the string "n/r".
 */
import type { SessionDay } from "./performance.js";

export type TradeReportMode = "paper" | "live";
export type Nr = number | "n/r" | null;

export interface TradeReportScopeInfo {
  mode: TradeReportMode;
  name: string;
  arm?: string;
  symbol?: string;
  era?: string;
  as_of?: string | null;
  start?: string | null;
  window_reason?: string | null;
  set_apart?: string[];
}

export interface TradeReportHeadline {
  trades: number;
  win_rate: Nr;
  net: Nr;
  avg_win: Nr;
  avg_loss: Nr;
  profit_factor: Nr;
  top3_loss_share: Nr;
  max_drawdown: Nr;
  counterfactual_net: Nr;
  counterfactual_label: string;
}

export interface TradeReportBandRow {
  bucket: string;
  trades: number;
  sessions: number;
  avg_net: Nr;
  win_rate: Nr;
  net: Nr;
  thin: boolean;
}

export interface TradeReportBand {
  name: string;
  feature: string;
  outcome: boolean;
  rows: TradeReportBandRow[];
  no_value: number;
}

export interface TradeReportWithheld {
  withheld: true;
  trades: number;
  needed: number;
}

export type TradeReportIdeaStatus = "not adopted" | "confounded" | "forward-test";

export interface TradeReportIdea {
  band: string;
  bucket: string;
  trades: number;
  avg_net: Nr;
  win_rate: Nr;
  status: TradeReportIdeaStatus;
  reason: string | null;
}

export interface TradeReportLoss {
  label: string | null;
  session: string | null;
  net: number;
  exit: string | null;
  loss_over_credit: number | null;
  bands: Record<string, string | null>;
}

export interface TradeReportHistoryRow {
  label: string | null;
  session: string | null;
  entry_time: string | null;
  exit_time: string | null;
  entry: number | null;
  exit: number | null;
  gross: number | null;
  fees: number | null;
  settlement: number | null;
  slippage: number | null;
  slippage_basis: string | null;
  net: number | null;
  fee_estimated: boolean;
  ended: string | null;
}

export interface TradeReport {
  scope: TradeReportScopeInfo;
  rules: string[];
  fill_and_cost: { text: string[]; caveat: string };
  method?: string[];
  headline: TradeReportHeadline;
  cumulative: {
    points: Array<{ session: string | null; net: number; running: number; label?: string | null }>;
    stops_before: string | null;
  };
  calendar: SessionDay[];
  trades_sorted: Array<{ label: string | null; session: string | null; net: number }>;
  bands: TradeReportWithheld | { withheld: false; min_n: number; tables: TradeReportBand[] };
  largest_losses: TradeReportLoss[];
  avoid: TradeReportWithheld | { withheld: false; rows: TradeReportIdea[] };
  improve: TradeReportWithheld | { withheld: false; rows: TradeReportIdea[] };
  footnote: { trades: number; netted: number; no_net: number; fee_estimated: number; sessions: number; notes: string[] };
  history: TradeReportHistoryRow[];
}

/** One scope the mode's file holds: its name, arm and symbol (live), and its trade count. */
export interface TradeReportScopeEntry {
  name: string;
  arm: string | null;
  symbol: string | null;
  trades: number;
}

/** `GET /api/meic/trade-report?mode=&arm=&symbol=`: the scope the header picks, as written, and the
 *  list of every scope in the mode's file. `report` null, with `reason`, when there is none to show. */
export interface TradeReportPayload {
  mode: TradeReportMode;
  as_of: string | null;
  scopes: TradeReportScopeEntry[];
  report: TradeReport | null;
  reason: string | null;
}
