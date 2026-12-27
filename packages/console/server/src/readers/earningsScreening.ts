/**
 * Earnings' screening tab (`GET /api/earnings/screening`): this morning's forward scan of the names that
 * report soon, and what one session's entry scan reviewed. The counts over many nights are the module's own
 * (`screen_metrics.breakdown`, through screenBridge.ts). The one judgment made here is which of a night's recorded
 * reasons stands for a name (`whyOf`).
 */
import path from "node:path";
import {
  EARNINGS_STRATEGY_PREFIX,
  type EarningsMiss,
  type EarningsMorningScan,
  type EarningsMorningState,
  type EarningsReviewDay,
  type EarningsReviewed,
  type EarningsReviewGroup,
  type EarningsScreening,
  type EarningsSoon,
  type EarningsStateCounts,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { eraSince, readSymbolWatch, type SymbolWatchPayload, type UpcomingEarningsRow } from "./earnings.js";
import { isoStamp } from "../services/report.js";
import { etParts, hasTable, isSession, nextSession, obj, readSettings, reportTime, type Calendar, type Json } from "./earningsCommon.js";
import { isClock } from "./earningsToday.js";

/** The morning scan's own defaults (`paper_loop._forward_scan_settings`), and the entry scan's. */
const SCAN = { at: "06:30", days: 10, entryAt: "15:35" } as const;
/** Morning criteria `symbol_screen` can switch off at the entry scan (`scanner._soft_gate`). */
const SOFT = ["avg_volume", "iv_rv_ratio", "winrate"] as const;
/** What the entry scan checks before it asks for an option chain (`screen_metrics.is_first_check`). */
export const isFirstCheck = (reason: string): boolean =>
  !reason.endsWith("_unverified") && (reason === "no_listed_options" || SOFT.some((c) => reason.startsWith(`${c}_`)));

const ORDER: EarningsMorningState[] = ["passes", "near", "clears", "fails", "unchecked"];
const count = (rows: readonly EarningsSoon[]): EarningsStateCounts =>
  Object.fromEntries(ORDER.map((s) => [s, rows.filter((r) => r.state === s).length])) as EarningsStateCounts;
const share = (v: number | null) => (v === null ? null : v * 100);

function stateOf(tier: string, misses: readonly EarningsMiss[]): EarningsMorningState {
  if (tier === "recommended") return "passes";
  if (tier === "fail") return "fails";
  if (tier !== "near_miss") return "unchecked";
  // One reading that will not move before the entry scan is enough to keep it short.
  if (misses.length === 0 || misses.some((m) => m.kind === "near")) return "near";
  return misses.some((m) => m.kind === "missing") ? "unchecked" : "clears";
}

const RANK: Record<EarningsMiss["kind"], number> = { fail: 0, may_clear: 1, near: 2, missing: 3 };
/** How far short of its bar a reading is, as a share of the bar. */
const shortBy = (m: EarningsMiss) => (m.measured === null || !m.needs ? 0 : Math.abs(m.measured - m.needs) / Math.abs(m.needs));

function soonOf(r: UpcomingEarningsRow): EarningsSoon {
  const misses = [...r.tierMisses].sort((a, b) => RANK[a.kind] - RANK[b.kind] || shortBy(b) - shortBy(a));
  return {
    symbol: r.symbol,
    date: r.earningsDate,
    when: reportTime(r.timing),
    expectedPct: share(r.expectedMovePct),
    ivRv: r.ivRvRatio,
    insidePct: share(r.winrate),
    state: stateOf(r.tier, misses),
    misses,
    note: misses.length > 0 ? null : (r.tierReasons[0] ?? null),
  };
}

function scanOf(w: SymbolWatchPayload, settings: Json, cal: Calendar, today: string, time: string): EarningsMorningScan {
  const own = obj(settings["symbol_watch"]);
  const at = isClock(own["at"]) ? own["at"] : SCAN.at;
  const base = { done: w.done, total: w.total, reach: num(own["days"]) ?? SCAN.days };
  if (w.passStartedAt === null) return { ...base, state: "none", at: null };
  const day = etParts(w.passStartedAt * 1000).date;
  const finished = w.passCompletedAt !== null && w.passCompletedAt >= w.passStartedAt;
  const stamp = isoStamp(finished ? w.passCompletedAt : w.passStartedAt);
  if (!finished) return { ...base, state: day === today ? "running" : "late", at: stamp };
  const due = isSession(today, cal) && time > at && own["enabled"] !== false;
  return { ...base, state: day < today && due ? "late" : "done", at: stamp };
}

/** The sessions still ahead in the scan's window: its own day, then `reach` more (`calendar.nth_trading_day`). */
function windowOf(scan: EarningsMorningScan, today: string, cal: Calendar): string[] {
  if (scan.at === null || !cal.available) return [];
  let day = etParts(Date.parse(scan.at)).date;
  const out = isSession(day, cal) ? [day] : [];
  for (let i = 0; i < scan.reach; i += 1) out.push((day = nextSession(day, cal)));
  return out.filter((d) => d >= today);
}

type Row = { strategy: string; stage: string; outcome: string; reason: string | null };
const split = (reason: string | null) => (reason ?? "").split(";").flatMap((p) => p.trim() || []);
const kindOf = (reason: string | null) => (reason ?? "unspecified").split(":")[0]!.trim();
/** The commonest, the earliest of equals. */
function commonest(all: readonly string[]): string | null {
  const n = new Map<string, number>();
  for (const v of all) n.set(v, (n.get(v) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}

/** Why a name came to nothing: the drop after a pass, else the commonest failed check. */
function whyOf(rows: readonly Row[], review: string | null): Pick<EarningsReviewGroup, "kind" | "reason"> {
  const drops = rows.filter((r) => r.stage === "execution" && r.outcome === "dropped");
  if (rows.some((r) => r.stage === "screen" && r.outcome === "accepted"))
    return { kind: "passed", reason: commonest(drops.map((r) => kindOf(r.reason))) };
  const failed = rows.length > 0 ? rows.flatMap((r) => split(r.reason)) : split((review ?? "").replace(/\s*\([^)]*evaluated\)$/, ""));
  return { kind: failed.length > 0 && failed.every(isFirstCheck) ? "first" : "screen", reason: commonest(failed) };
}

function reviewOf(db: DatabaseHandle, since: string | null, asked: string | null, cal: Calendar): EarningsReviewDay | null {
  if (!hasTable(db, "entry_reviews") || !hasTable(db, "scan_log")) return null;
  const from = since ?? "";
  const days = db
    .prepare<[string, string], { d: string; names: number }>(
      `SELECT d, SUM(n) AS names FROM (
         SELECT scan_date AS d, 1 AS n FROM entry_reviews WHERE arm = 'strat_test' AND scan_date >= ?
         UNION ALL SELECT scan_date, 0 FROM scan_log WHERE stage = 'session' AND scan_date >= ?)
       GROUP BY d ORDER BY d`,
    )
    .all(from, from);
  if (days.length === 0) return null;
  // A day asked for that was never scanned gives way to the last one before it.
  const at = asked === null ? days.length - 1 : Math.max(0, days.filter((x) => x.d <= asked).length - 1);
  const day = days[at]!.d;
  const log = db
    .prepare<[string, number, string], Json>(
      `SELECT symbol, strategy, stage, outcome, reason FROM scan_log
        WHERE scan_date = ? AND stage IN ('screen', 'execution') AND (substr(arm, 1, ?) = ? OR arm = 'strat_test') ORDER BY id`,
    )
    .all(day, EARNINGS_STRATEGY_PREFIX.length, EARNINGS_STRATEGY_PREFIX);
  // One row a strategy and a stage; a repeated scan's last row stands.
  const bySymbol = new Map<string, Map<string, Row>>();
  for (const r of log) {
    const mine = bySymbol.get(String(r["symbol"])) ?? new Map<string, Row>();
    mine.set(`${String(r["strategy"])}|${String(r["stage"])}`, {
      strategy: String(r["strategy"]),
      stage: String(r["stage"]),
      outcome: String(r["outcome"]),
      reason: str(r["reason"]),
    });
    bySymbol.set(String(r["symbol"]), mine);
  }
  const reviews = db
    .prepare<[string], Json>("SELECT * FROM entry_reviews WHERE scan_date = ? AND arm = 'strat_test' ORDER BY symbol")
    .all(day);
  const opened: EarningsReviewed[] = [];
  const groups = new Map<string, EarningsReviewGroup>();
  for (const v of reviews) {
    const symbol = String(v["symbol"]);
    const when = reportTime(str(v["timing"]));
    const date = when === "before" ? (cal.available ? nextSession(day, cal) : null) : when === "after" ? day : null;
    const rows = [...(bySymbol.get(symbol)?.values() ?? [])];
    const made = rows.filter((r) => r.stage === "execution" && r.outcome === "opened").map((r) => r.strategy);
    if (made.length > 0) {
      const rest = rows.filter((r) => !made.includes(r.strategy) && r.outcome !== "accepted");
      opened.push({
        symbol,
        date,
        when,
        assumed: num(v["timing_assumed"]) === 1,
        expectedPct: share(num(v["expected_move_pct"])),
        ivRv: num(v["iv_rv_ratio"]),
        insidePct: share(num(v["winrate"])),
        opened: made,
        others: commonest(rest.flatMap((r) => (r.stage === "execution" ? [kindOf(r.reason)] : split(r.reason)))),
      });
      continue;
    }
    const why = whyOf(rows, str(v["reason"]));
    const key = `${why.kind}|${why.reason ?? ""}`;
    const g = groups.get(key) ?? { ...why, names: [] };
    g.names.push({ symbol, date, when });
    groups.set(key, g);
  }
  const empty =
    reviews.length > 0
      ? null
      : str(db.prepare<[string], Json>("SELECT reason FROM scan_log WHERE scan_date = ? AND stage = 'session'").get(day)?.["reason"]);
  return {
    day,
    prev: days[at - 1]?.d ?? null,
    next: days[at + 1]?.d ?? null,
    lastWithNames:
      reviews.length > 0
        ? null
        : (days
            .slice(0, at)
            .filter((x) => x.names > 0)
            .at(-1)?.d ?? null),
    empty,
    names: reviews.length,
    opened,
    groups: [...groups.values()].sort((a, b) => b.names.length - a.names.length || (a.reason ?? "").localeCompare(b.reason ?? "")),
    assumed: reviews.filter((v) => num(v["timing_assumed"]) === 1).length,
  };
}

export function readEarningsScreening(
  config: ConsoleConfig,
  q: { day: string | null; era: string | null },
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsScreening {
  const { date: today, time } = etParts(nowMs);
  const settings = readSettings(config);
  const w = readSymbolWatch(config);
  const scan = scanOf(w, settings, cal, today, time);
  const names = w.rows
    .map(soonOf)
    // One that reported before today's open was entered, or not, the session before.
    .filter((r) => r.date > today || (r.date === today && r.when !== "before"))
    .sort((a, b) => a.date.localeCompare(b.date) || ORDER.indexOf(a.state) - ORDER.indexOf(b.state) || a.symbol.localeCompare(b.symbol));
  const span = windowOf(scan, today, cal);
  // A date the market is shut on counts on the session after it; past the window, on its last one.
  const placed = (d: string) => span.find((s) => s >= d) ?? span.at(-1);
  const levels = obj(settings["symbol_screen"]);
  return {
    today,
    scan,
    entryAt: [settings["entry_scan_at"], settings["entry_window_start"]].find(isClock) ?? SCAN.entryAt,
    notAtEntry: SOFT.filter((c) => levels[c] === "off"),
    counts: count(names),
    days: span.map((day) => {
      const mine = names.filter((n) => placed(n.date) === day);
      return { day, names: mine.length, counts: count(mine) };
    }),
    names,
    review: withReadOnlyDb<EarningsReviewDay | null>(path.join(config.paths.earningsDir, "paper_trades.db"), null, (db) =>
      reviewOf(db, eraSince(config, q.era), q.day, cal),
    ),
  };
}
