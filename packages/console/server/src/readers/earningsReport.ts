import {
  EARNINGS_SPLITS,
  earningsSetApartGroup,
  type EarningsReport,
  type EarningsReportArm,
  type EarningsReportLead,
  type EarningsReportSplit,
  type EarningsReportTrade,
  type EarningsSplitKey,
  type TradeReport,
  type TradeReportHistoryRow,
  type TradeReportIdea,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { r2, sum, whole } from "./earningsCommon.js";
import { EARNINGS_REPORT, readTradeReport } from "./tradeReport.js";

/**
 * Earnings' report tab: the module's nightly report (`cherrypick.earnings.trade_report`), one arm at a time.
 * Its groups, its leads and its headline are the file's. This adds up the money column from the file's own
 * trades, and gives the trades a reading was never recorded for a line of their own.
 */

/** The report's names for its splits (`trade_report.BANDS`), MIRRORED: a loss's readings are filed under them.
 *  `test/earnings-report-mirror.test.ts` holds the two together. */
export const SPLIT_NAMES: Record<EarningsSplitKey, string> = {
  iv_rv_ratio: "IV ÷ RV",
  dispersion: "Move dispersion",
  implied_vs_avg_actual: "Implied ÷ average actual move",
  capital_at_risk: "Capital at risk ($)",
  expected_move_method: "Expected-move method",
  timing: "Report timing",
  ending: "Ending",
};
/** Trades an arm and a group need (`tradereport.MIN_TRADES`, `slices.MIN_N`), mirrored for a file that holds none. */
export const NEEDS = { arm: 50, group: 30 } as const;

const real = (v: unknown): number | null => (typeof v === "number" ? v : null);
const pct = (v: unknown): number | null => (typeof v === "number" ? v * 100 : null);

/** "ZZA 01-20" entered before it closed on 2027-01-21, or late the year before. */
function tradeOf(label: string | null | undefined, closed: string | null, net: number): EarningsReportTrade {
  const m = /^(.*?)\s*(\d{2}-\d{2})?$/.exec(label ?? "");
  const day = m?.[2];
  const year = closed === null ? null : Number(closed.slice(0, 4)) - (day !== undefined && day > closed.slice(5) ? 1 : 0);
  return { symbol: m?.[1] ?? "", entered: day === undefined || year === null ? null : `${year}-${day}`, net };
}

function moneyOf(rows: readonly TradeReportHistoryRow[], credit: boolean): EarningsReportArm["money"] {
  const add = (f: (r: TradeReportHistoryRow) => number | null) => whole(rows, f);
  const cost = (f: (r: TradeReportHistoryRow) => number | null) => add((r) => (f(r) === null ? null : Math.abs(f(r)!)));
  const [fees, settlement, slippage] = [cost((r) => r.fees), cost((r) => r.settlement), cost((r) => r.slippage)];
  // A split shown as n/r leaves what is known of it inside the fees, so the column still adds up.
  const inside = (split: number | null, f: (r: TradeReportHistoryRow) => number | null) =>
    split === null ? sum(rows, (r) => Math.abs(f(r) ?? 0)) : 0;
  return {
    entry: credit ? add((r) => r.entry) : null,
    exit: credit ? add((r) => r.exit) : null,
    gross: add((r) => r.gross),
    fees: fees === null ? null : r2(fees + inside(settlement, (r) => r.settlement) + inside(slippage, (r) => r.slippage)),
    settlement,
    slippage,
    net: add((r) => r.net),
  };
}

function splitsOf(r: TradeReport, net: number | null): EarningsReportSplit[] | null {
  if (r.bands.withheld) return null;
  return r.bands.tables
    .filter((t): t is typeof t & { feature: EarningsSplitKey } => (EARNINGS_SPLITS as readonly string[]).includes(t.feature))
    .map((t) => {
      const groups = t.rows.map((g) => ({
        key: g.bucket,
        trades: g.trades,
        sessions: g.sessions,
        won: pct(g.win_rate),
        perTrade: real(g.avg_net),
        net: real(g.net),
        thin: g.thin,
      }));
      const grouped = whole(groups, (g) => g.net);
      // A trade with no net is in no group, so it is counted here with those that lack the reading.
      const left = r.footnote.trades - groups.reduce((n, g) => n + g.trades, 0);
      return {
        key: t.feature,
        after: t.outcome,
        groups,
        none: left === 0 ? null : { trades: left, net: net === null || grouped === null ? null : r2(net - grouped) },
      };
    });
}

function leadsOf(r: TradeReport, splits: EarningsReportSplit[] | null): EarningsReportArm["leads"] {
  // The module lists none while a trade has no net: that is unknown, not none.
  if (splits === null || r.avoid.withheld || r.improve.withheld || r.footnote.no_net > 0) return null;
  const keyOf = (name: string) => EARNINGS_SPLITS.find((k) => SPLIT_NAMES[k] === name);
  const lead =
    (why: EarningsReportLead["why"]) =>
    (i: TradeReportIdea): EarningsReportLead[] => {
      const [split, perTrade] = [keyOf(i.band), real(i.avg_net)];
      return split === undefined || perTrade === null
        ? []
        : [{ split, key: i.bucket, why, trades: i.trades, won: pct(i.win_rate), perTrade, status: i.status, reason: i.reason }];
    };
  // The best of a losing split is a loser too, and is listed once.
  const lost = r.avoid.rows.flatMap(lead("lost"));
  const groups = splits.filter((s) => !s.after).flatMap((s) => s.groups);
  return {
    rows: [...lost, ...r.improve.rows.flatMap(lead("best")).filter((b) => !lost.some((l) => l.split === b.split && l.key === b.key))],
    big: groups.filter((g) => !g.thin).length,
    of: groups.length,
  };
}

function armOf(r: TradeReport): EarningsReportArm {
  const h = r.headline;
  const credit = r.history.some((t) => t.entry !== null);
  const money = moneyOf(r.history, credit);
  const points = r.cumulative.points;
  const marked = points
    .flatMap((p, at) => (p.label === undefined ? [] : [{ ...tradeOf(p.label, p.session, p.net), at }]))
    .sort((a, b) => Number(a.net > 0) - Number(b.net > 0) || a.net - b.net);
  const splits = splitsOf(r, money.net);
  const fall = real(h.max_drawdown);
  return {
    arm: r.scope.name,
    credit,
    trades: r.footnote.trades,
    sessions: r.footnote.sessions,
    last: r.scope.as_of ?? null,
    noNet: r.footnote.no_net,
    money,
    perTrade: money.net === null || r.history.length === 0 ? null : r2(sum(r.history, (t) => t.net ?? 0) / r.history.length),
    won: pct(h.win_rate),
    avgWin: real(h.avg_win),
    avgLoss: real(h.avg_loss),
    profitFactor: real(h.profit_factor),
    fall: fall === null ? null : Math.abs(fall),
    topThree: pct(h.top3_loss_share),
    capped: real(h.counterfactual_net),
    sorted: r.trades_sorted.map((t) => tradeOf(t.label, t.session, t.net)),
    points: points.map((p) => ({ day: p.session, running: p.running })),
    stopsBefore: r.cumulative.stops_before,
    marks: marked,
    losses: r.largest_losses.map((l) => ({
      ...tradeOf(l.label, l.session, l.net),
      closed: l.session,
      reason: l.exit,
      timesCredit: l.loss_over_credit,
      readings: Object.fromEntries(
        EARNINGS_SPLITS.filter((k) => k !== "ending").map((k) => [k, l.bands[SPLIT_NAMES[k]] ?? null]),
      ) as EarningsReportArm["losses"][number]["readings"],
    })),
    splits,
    leads: leadsOf(r, splits),
    rules: r.rules,
    fills: r.fill_and_cost.text,
    caveat: r.fill_and_cost.caveat || null,
  };
}

/** The arm asked for, else the strategy with the most trades. */
export function readEarningsReport(config: ConsoleConfig, arm: string | null): EarningsReport {
  const read = (name: string | null) => readTradeReport(config, "paper", name, null, EARNINGS_REPORT);
  const listed = read(null);
  const arms = listed.scopes
    .map((s) => ({ arm: s.name, apart: earningsSetApartGroup(s.name) !== null, trades: s.trades }))
    .sort((a, b) => Number(a.apart) - Number(b.apart) || b.trades - a.trades || a.arm.localeCompare(b.arm));
  const picked = arms.find((a) => a.arm === arm) ?? arms[0];
  const report = picked === undefined ? null : read(picked.arm).report;
  return {
    reason: report === null ? (listed.reason ?? "no arm has closed a trade in the report yet") : null,
    asOf: listed.as_of,
    start: report?.scope.start ?? null,
    needed: report?.bands.withheld === true ? report.bands.needed : NEEDS.arm,
    groupNeeds: report?.bands.withheld === false ? report.bands.min_n : NEEDS.group,
    arms,
    own: report === null ? null : armOf(report),
  };
}
