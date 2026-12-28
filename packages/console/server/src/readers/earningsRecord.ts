/**
 * Earnings' performance tab (`GET /api/earnings/record`): what each strategy's trades came to, session by
 * session and report by report. The share of the money at risk, its range and which trades are flagged are the
 * module's own (`strategy_report --json`); this adds up the ledger beside it.
 */
import path from "node:path";
import {
  earningsArmName,
  earningsSetApartGroup,
  type EarningsByReport,
  type EarningsOneReport,
  type EarningsRecord,
  type EarningsRecordArm,
  type EarningsRecordDay,
  type EarningsTradeRow,
  type VerdictResult,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { sessionDate } from "../services/report.js";
import { readVerdict } from "../services/verdictBridge.js";
import { withReadOnlyDb } from "./db.js";
import { eraSince, isSettledClose, readTrades } from "./earnings.js";
import { EARNINGS_RULES, NO_EXTRAS, poolOf, r2, sum, windowMoney } from "./earningsCommon.js";
import { readMeasurementBreaks } from "./integrity.js";

export type Closed = EarningsTradeRow & { closedAt: string; gross: number; net: number };

/** The order the strategies are always listed in, so a place in the list says nothing about a result. */
const ORDER = [
  "iron_condor",
  "iron_fly",
  "directional_credit_spread",
  "expected_move_butterfly",
  "atm_calendar",
  "double_calendar",
  "broken_wing_butterfly",
];
const APART = ["filtered", "exit", "advised"];
/** Reports taken out to see what the rest came to (`verdict.arm_verdict`'s `concentration`). */
const WORST = 3;
/** Breaks that are not a change to how a trade is made or closed: an outage, how fast the loop ran, the list of arms. */
const NOT_A_RULE = new Set(["partial_session", "process_throttling", "arms", "strat_test_strategies"]);

const place = (list: readonly string[], v: string) => (list.includes(v) ? list.indexOf(v) : list.length);

/** Each session's net added up. Rounded as it is given, never as it is added. */
export function daysOf(rows: readonly Closed[]): EarningsRecordDay[] {
  const by = new Map<string, number>();
  for (const t of rows) by.set(sessionDate(t.closedAt)!, (by.get(sessionDate(t.closedAt)!) ?? 0) + t.net);
  let soFar = 0;
  let high = 0;
  return [...by]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, net]) => {
      soFar += net;
      high = Math.max(high, soFar);
      return { date, net: r2(net), soFar: r2(soFar), below: r2(soFar - high) };
    });
}

/** The trades added up by report: a name and the session they were entered. */
export function byReportOf(rows: readonly Closed[]): EarningsByReport | null {
  const by = new Map<string, { symbol: string; entered: string | null; opened: string; rows: Closed[] }>();
  for (const t of rows) {
    const entered = sessionDate(t.openedAt);
    const key = `${t.symbol}|${entered ?? ""}`;
    const e = by.get(key) ?? { symbol: t.symbol, entered, opened: t.openedAt ?? "", rows: [] };
    by.set(key, { ...e, opened: (t.openedAt ?? "") < e.opened ? (t.openedAt ?? "") : e.opened, rows: [...e.rows, t] });
  }
  const reports: EarningsOneReport[] = [...by.values()]
    .sort((a, b) => a.opened.localeCompare(b.opened) || a.symbol.localeCompare(b.symbol))
    .map((e) => ({ symbol: e.symbol, entered: e.entered, net: sum(e.rows, (t) => t.net) }));
  if (reports.length === 0) return null;
  const ranked = [...reports].sort((a, b) => a.net - b.net);
  const worst = ranked.slice(0, WORST);
  const net = sum(reports, (e) => e.net);
  return {
    rows: reports,
    won: reports.filter((e) => e.net > 0).length,
    net,
    middle: r2((ranked[(ranked.length - 1) >> 1]!.net + ranked[ranked.length >> 1]!.net) / 2),
    best: ranked.at(-1)!,
    worst,
    without: r2(net - sum(worst, (e) => e.net)),
  };
}

/** Every closed paper trade of the era: the strategies' own and the set-apart arms'. */
export function closedTrades(config: ConsoleConfig, since: string | null): Closed[] {
  const { pooled, isApart } = poolOf(config);
  return readTrades(path.join(config.paths.earningsDir, "paper_trades.db"), "paper", since).filter(
    (t): t is Closed => isSettledClose(t) && (pooled(t.arm) || isApart(t.arm)),
  );
}

/** A row from before arms were named is its strategy's own. */
export const armOf = (t: EarningsTradeRow) => (t.arm === null || t.arm === "" ? `strat_test:${t.strategy}` : t.arm);

export async function readEarningsRecord(config: ConsoleConfig, q: { era: string | null; flagged: boolean }): Promise<EarningsRecord> {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const since = eraSince(config, q.era);
  const { pooled, isApart } = poolOf(config);
  const res: VerdictResult = await readVerdict(since, q.flagged);
  const v = res.verdict;
  const flags = v === null ? null : new Set(v.flagged.map((f) => f.order_id));
  const isFlagged = (t: EarningsTradeRow) => flags?.has(t.orderId) ?? false;

  const closed = closedTrades(config, since);
  const own = closed.filter((t) => pooled(t.arm));
  const byArm = new Map<string, Closed[]>();
  for (const t of closed) byArm.set(armOf(t), [...(byArm.get(armOf(t)) ?? []), t]);

  const arms = [...byArm]
    .map(([arm, rows]): EarningsRecordArm => {
      const group = earningsSetApartGroup(arm);
      const strategy = group === null ? rows[0]!.strategy : (earningsArmName(arm).twinOf ?? rows[0]!.strategy);
      const retiredOn = group === null ? (v?.arms.find((a) => a.arm === arm)?.retired ?? null) : null;
      const days = daysOf(rows);
      const money = windowMoney(rows, NO_EXTRAS.atRisk);
      const worst = days.reduce((a, d) => (d.net < a.net ? d : a));
      return {
        arm,
        strategy,
        group,
        retired: group === null && (retiredOn !== null || (EARNINGS_RULES.retired as readonly string[]).includes(strategy)),
        retiredOn,
        money,
        perTrade: r2(money.net / rows.length),
        days,
        furthest: Math.min(...days.map((d) => d.below)),
        belowNow: days.at(-1)!.below,
        worstDay: { date: worst.date, net: worst.net },
        byReport: flags === null ? null : byReportOf(rows.filter((t) => q.flagged || !isFlagged(t))),
        flagged: flags === null ? null : rows.filter(isFlagged).length,
      };
    })
    .sort(
      (a, b) =>
        Number(a.group !== null) - Number(b.group !== null) ||
        place(APART, a.group ?? "") - place(APART, b.group ?? "") ||
        Number(a.retired) - Number(b.retired) ||
        place(ORDER, a.strategy) - place(ORDER, b.strategy) ||
        a.arm.localeCompare(b.arm),
    );

  const strategies = arms.filter((a) => a.group === null);
  return {
    since,
    error: v === null ? (res.error ?? "the strategy verdict could not be read") : null,
    // In the list's own order; an arm no longer in the registry is in neither.
    shares: strategies.flatMap((s) =>
      (v?.arms ?? [])
        .filter((a) => a.arm === s.arm)
        .map((a) => ({
          arm: a.arm,
          strategy: a.strategy,
          reports: a.ci.events,
          atRisk: a.capital_at_risk,
          net: a.net,
          share: a.ror_pct,
          range: a.ci.ror_pct,
        })),
    ),
    flagged:
      v === null
        ? null
        : {
            trades: closed.filter(isFlagged).length,
            apart: closed.filter((t) => isApart(t.arm) && isFlagged(t)).length,
            counted: q.flagged,
            rules: v.flag_rules.map((r) => r.key),
          },
    arms,
    all: { strategies: strategies.length, trades: own.length, net: sum(own, (t) => t.net) },
    changes: withReadOnlyDb(dbPath, [], (db) =>
      readMeasurementBreaks(db)
        .filter((b) => !NOT_A_RULE.has(b.key))
        .map(({ date, key, note }) => ({ date, key, note }))
        .reverse(),
    ),
  };
}
