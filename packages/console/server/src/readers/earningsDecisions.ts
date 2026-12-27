/**
 * Earnings' decisions tab (`GET /api/earnings/decisions`) and one trade's session step by step
 * (`GET /api/earnings/decision/:id`). The loop records what it decided on every pass over a trade
 * (`management_events`), with the price it decided on; this turns those passes into exits seen, what held
 * them, and what the price did meanwhile. Nothing here decides anything again.
 */
import path from "node:path";
import {
  earningsSetApartGroup,
  type EarningsBlocker,
  type EarningsDecisionDetail,
  type EarningsDecisions,
  type EarningsDecisionSpan,
  type EarningsDecisionStep,
  type EarningsExitLane,
  type EarningsHeldRun,
  type EarningsTradeRow,
  type EarningsWaitSum,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { sessionDate } from "../services/report.js";
import { num, str, withReadOnlyDb, type DatabaseHandle } from "./db.js";
import { eraSince, readTrades } from "./earnings.js";
import {
  EARNINGS_RULES,
  etParts,
  exitLimits,
  hasTable,
  isSession,
  nextSession,
  obj,
  parsed,
  plusDays,
  policyOf,
  poolOf,
  r2,
  readExtras,
  readSettings,
  strategySettings,
  whole,
  type Calendar,
  type Json,
} from "./earningsCommon.js";
import { clockOf, isClock, minutes } from "./earningsToday.js";

/** Checks are a minute apart. A longer gap is a loop that was not running, and is not counted as held. */
const GAP = 5;
/** Steps shown for one trade's session. */
const STEPS = 12;
/** The session the exit rules last changed on (`packages/earnings/docs/measurement-boundaries.md`): exits closed
 *  before it waited under other rules. */
const EXITS_FROM = "2026-11-06";
const OPENS = minutes("09:30");

const KINDS: Record<string, EarningsBlocker> = {
  before_exec_window: "early",
  spread_too_wide: "wide",
  tick_execution_cap: "turn",
};
const ORDER: EarningsBlocker[] = ["early", "wide", "turn", "other"];

interface Pass {
  day: string;
  /** Minutes after midnight ET. */
  at: number;
  action: string;
  reason: string;
  gate: string | null;
  executed: boolean;
  gross: number | null;
  widest: number | null;
  /** The close was taken on wide quotes, the wait having run out. */
  tookWide: boolean;
}

/** One trade's passes in order. An unexecuted settlement is not an exit the loop could take. */
function passReader(db: DatabaseHandle): (orderId: string) => Pass[] {
  if (!hasTable(db, "management_events")) return () => [];
  const marks = hasTable(db, "position_marks");
  const q = db.prepare<[string], Json>(
    `SELECT e.occurred_at, e.session_date, e.action, e.reason, e.gate, e.executed, e.detail_json,
            ${marks ? "m.unrealized_pnl AS gross, m.max_leg_spread_pct AS widest" : "NULL AS gross, NULL AS widest"}
       FROM management_events e ${marks ? "LEFT JOIN position_marks m ON m.id = e.mark_id AND m.usable = 1" : ""}
      WHERE e.order_id = ? AND NOT (e.action = 'settle' AND e.executed = 0) ORDER BY e.occurred_at, e.id`,
  );
  // One session has one offset from UTC, and there are tens of thousands of passes.
  const offsets = new Map<string, number>();
  return (orderId) =>
    q.all(orderId).map((e): Pass => {
      const day = String(e["session_date"]);
      const utc = Math.floor(num(e["occurred_at"])! / 60);
      let off = offsets.get(day);
      if (off === undefined) offsets.set(day, (off = minutes(etParts(utc * 60_000).time) - (utc % 1440)));
      const gross = num(e["gross"]);
      const executed = num(e["executed"]) === 1;
      return {
        day,
        at: ((utc % 1440) + off + 1440) % 1440,
        action: String(e["action"]),
        reason: String(e["reason"]),
        gate: str(e["gate"]),
        executed,
        gross: gross === null ? null : r2(gross),
        widest: num(e["widest"]),
        tookWide: executed && num(obj(parsed(e["detail_json"]))["spread_gate_waited_minutes"]) !== null,
      };
    });
}

export interface Walk {
  first: Pass | null;
  /** The last pass that saw an exit. */
  last: Pass | null;
  closed: Pass | null;
  state: EarningsExitLane["state"] | null;
  runs: Array<EarningsHeldRun & { day: string }>;
  /** Sessions with an exit held back. */
  days: Set<string>;
  went: boolean;
  unpriced: number;
  /** Any pass that judged it: neither its entry day nor a missing price. */
  checked: boolean;
}

/** What a trade's passes came to: the first exit seen, each stretch something held one, and how it ended. */
export function walk(passes: readonly Pass[]): Walk {
  const w: Walk = {
    first: null,
    last: null,
    closed: null,
    state: null,
    runs: [],
    days: new Set(),
    went: false,
    unpriced: 0,
    checked: false,
  };
  for (const [i, p] of passes.entries()) {
    if (p.gate === "unusable_mark") {
      w.unpriced += 1;
      continue;
    }
    if (p.reason === "entry_session") continue;
    w.checked = true;
    if (p.action === "hold") {
      if (w.state === "waiting") {
        w.state = "gone";
        w.went = true;
      }
      continue;
    }
    w.first ??= p;
    w.last = p;
    if (p.executed) {
      w.closed = p;
      w.state = "closed";
      break;
    }
    w.state = "waiting";
    w.days.add(p.day);
    const kind = KINDS[p.gate ?? ""] ?? "other";
    const next = passes[i + 1];
    const to = next !== undefined && next.day === p.day && next.at - p.at <= GAP ? next.at : p.at;
    const run = w.runs.at(-1);
    if (run !== undefined && run.day === p.day && run.kind === kind && run.to === p.at) run.to = to;
    else w.runs.push({ day: p.day, kind, from: p.at, to });
  }
  return w;
}

const heldBy = (w: Walk, kind: EarningsBlocker) => w.runs.reduce((n, r) => n + (r.kind === kind ? r.to - r.from : 0), 0);
const heldOf = (w: Walk) => w.runs.reduce((n, r) => n + r.to - r.from, 0);
/** What held it longest; of equals, the one that held it last. */
function blockerOf(w: Walk): EarningsBlocker | null {
  let best: EarningsBlocker | null = null;
  for (const { kind } of w.runs) if (best === null || heldBy(w, kind) >= heldBy(w, best)) best = kind;
  return best;
}

type Trade = EarningsTradeRow;

function laneOf(t: Trade, w: Walk): EarningsExitLane {
  const [first, last] = [w.first!, w.last!];
  const runs = w.runs.filter((r) => r.day === last.day).map(({ day: _, ...r }) => r);
  const closeGross = w.closed === null || t.gross === null ? null : r2(t.gross);
  return {
    orderId: t.orderId,
    symbol: t.symbol,
    strategy: t.strategy,
    arm: t.arm,
    reason: last.reason,
    day: last.day,
    runs,
    at: w.state === "gone" ? (runs.at(-1)?.to ?? last.at) : last.at,
    state: w.state!,
    first: { day: first.day, at: first.at },
    held: w.runs.length === 0 ? null : heldOf(w),
    blocker: blockerOf(w),
    firstGross: first.gross,
    closeGross,
    change: closeGross === null || first.gross === null ? null : r2(closeGross - first.gross),
  };
}

const median = (v: readonly number[]) => {
  const s = [...v].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length === 0 ? null : s.length % 2 === 1 ? s[mid]! : Math.round((s[mid - 1]! + s[mid]!) / 2);
};

function waitSum(rows: readonly EarningsExitLane[]): EarningsWaitSum {
  const held = rows.flatMap((r) => (r.held === null ? [] : [r.held]));
  return {
    exits: rows.length,
    usual: median(held),
    longest: held.length === 0 ? null : Math.max(...held),
    higher: whole(rows, (r) => (r.change === null ? null : Math.max(0, r.change))),
    lower: whole(rows, (r) => (r.change === null ? null : Math.min(0, r.change))),
    change: whole(rows, (r) => r.change),
  };
}

function prevSession(day: string, cal: Calendar): string {
  let d = plusDays(day, -1);
  while (!isSession(d, cal)) d = plusDays(d, -1);
  return d;
}

/** The sessions a span reads. A day not given is today once the market has opened, else the session before. */
function rangeOf(span: EarningsDecisionSpan, asked: string | null, now: { today: string; time: string }, cal: Calendar) {
  const { today, time } = now;
  if (span === "all") return { from: null, to: null };
  if (span === "week") return { from: plusDays(today, -((new Date(`${today}T12:00:00Z`).getUTCDay() + 6) % 7)), to: today };
  if (span === "month") return { from: `${today.slice(0, 8)}01`, to: today };
  if (span === "year") return { from: `${today.slice(0, 4)}-01-01`, to: today };
  const own = isSession(today, cal) && minutes(time) >= OPENS ? today : prevSession(today, cal);
  const day = asked !== null && asked <= today ? asked : own;
  return { from: day, to: day };
}

/** Whether a trade is priced between bid and ask; one entered earlier is priced at the far side. */
const atMid = (t: Trade) => (sessionDate(t.openedAt) ?? "") >= EARNINGS_RULES.midFrom;

const closeMinute = (day: string, cal: Calendar) => minutes(cal.earlyCloses.includes(day) ? "13:00" : "16:00");
/** Whether the loop is still checking today's session. */
const checking = (now: { today: string; time: string }, cal: Calendar) =>
  isSession(now.today, cal) &&
  minutes(now.time) >= OPENS &&
  minutes(now.time) < closeMinute(now.today, cal) - EARNINGS_RULES.managementTail;

export interface EarningsDecisionsQuery {
  span: EarningsDecisionSpan;
  day: string | null;
  symbol: string | null;
  era: string | null;
}

export function readEarningsDecisions(
  config: ConsoleConfig,
  q: EarningsDecisionsQuery,
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsDecisions {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const { date: today, time } = etParts(nowMs);
  const settings = readSettings(config);
  const { pooled, isApart } = poolOf(config);
  const era = eraSince(config, q.era);
  const range = rangeOf(q.span, q.day, { today, time }, cal);
  const since = era !== null && era > EXITS_FROM ? era : EXITS_FROM;
  const inRange = (d: string) => (range.from === null || d >= range.from) && (range.to === null || d <= range.to);
  const oldest = range.from === null || range.from < since ? range.from : since;
  const trades = readTrades(dbPath, "paper", era).filter(
    (t) => (pooled(t.arm) || isApart(t.arm)) && (t.closedAt === null || oldest === null || sessionDate(t.closedAt)! >= oldest),
  );

  const read = withReadOnlyDb<{ rows: Array<{ t: Trade; passes: Pass[] }>; lastCheck: string | null; lastDay: string | null }>(
    dbPath,
    { rows: [], lastCheck: null, lastDay: null },
    (db) => {
      const passesOf = passReader(db);
      return {
        rows: trades.map((t) => ({ t, passes: passesOf(t.orderId) })),
        lastCheck: range.to === null ? null : lastCheckOf(db, range.to),
        lastDay: range.from === null ? null : lastDayOf(db, range.from, ownIds(dbPath, era, q.symbol, pooled)),
      };
    },
  );
  const here = read.rows.filter((r) => q.symbol === null || r.t.symbol === q.symbol);

  // Each trade as it stood when the range ended.
  const upTo = here.map(({ t, passes }) => {
    const seen = range.to === null ? passes : passes.filter((p) => p.day <= range.to!);
    return { t, own: pooled(t.arm), within: seen.filter((p) => inRange(p.day)), w: walk(seen) };
  });
  const withExit = upTo.filter(({ w }) => w.last !== null && inRange(w.last.day));
  const byWait = (a: EarningsExitLane, b: EarningsExitLane) =>
    Number(b.state === "waiting") - Number(a.state === "waiting") ||
    Number(a.state === "closed") - Number(b.state === "closed") ||
    (b.held ?? -1) - (a.held ?? -1) ||
    b.day.localeCompare(a.day) ||
    a.at - b.at ||
    a.orderId.localeCompare(b.orderId);
  const lanes = withExit
    .filter((r) => r.own)
    .map((r) => laneOf(r.t, r.w))
    .sort(byWait);
  const apart = withExit
    .filter((r) => !r.own)
    .map((r) => laneOf(r.t, r.w))
    .sort(byWait);
  const closed = lanes.filter((l) => l.state === "closed");
  const waited = closed.filter((l) => l.held !== null);
  const once = closed.filter((l) => l.held === null);
  const own = upTo.filter((r) => r.own);
  const none = own.filter((r) => !withExit.includes(r) && walk(r.within).checked).length;
  // Open while the range ran. One entered on its last session is first checked the session after.
  const live = own.filter(
    ({ t }) =>
      (range.to === null || (sessionDate(t.openedAt) ?? "") <= range.to) &&
      (t.closedAt === null || range.from === null || sessionDate(t.closedAt)! >= range.from),
  );
  const due = live.filter(({ t }) => (sessionDate(t.openedAt) ?? "") < (range.to ?? today));
  const quietWhy = () =>
    due.length === 0 ? (live.length === 0 ? "none" : "entered") : due.some((r) => r.within.length > 0) ? "unpriced" : "unchecked";
  const reasons = new Map<string, number>();
  for (const l of lanes) reasons.set(l.reason, (reasons.get(l.reason) ?? 0) + 1);
  const day = q.span === "day" ? range.to! : null;

  return {
    today,
    span: q.span,
    ...range,
    prev: day === null ? null : prevSession(day, cal),
    next: day === null || day >= today ? null : ((d) => (d <= today ? d : null))(nextSession(day, cal)),
    halfDay: day !== null && cal.earlyCloses.includes(day),
    running: checking({ today, time }, cal) && inRange(today),
    exits: exitsAt("", settings),
    perCheck: num(obj(settings["management"])["max_executions_per_tick"]) || EARNINGS_RULES.perCheck,
    options: { names: [...new Set(read.rows.filter((r) => r.passes.some((p) => inRange(p.day))).map((r) => r.t.symbol))].sort() },
    seen: {
      trades: lanes.length,
      closed: closed.length,
      atOnce: once.length,
      waited: waited.length,
      waiting: lanes.filter((l) => l.state === "waiting").length,
      gone: lanes.filter((l) => l.state === "gone").length,
      reasons: [...reasons]
        .map(([reason, n]) => ({ reason, trades: n }))
        .sort((a, b) => b.trades - a.trades || a.reason.localeCompare(b.reason)),
      none,
      checks: new Set(own.flatMap((r) => r.within.map((p) => `${p.day}|${p.at}`))).size,
    },
    lanes,
    apart,
    wait: {
      exits: waited.length,
      higher: waited.some((l) => l.change === null) ? null : waited.filter((l) => l.change! > 0).length,
      first: whole(waited, (l) => l.firstGross),
      change: whole(waited, (l) => l.change),
      close: whole(waited, (l) => l.closeGross),
      once: whole(once, (l) => l.change),
      atMid: withExit.every((r) => !waited.some((l) => l.orderId === r.t.orderId) || atMid(r.t)),
    },
    quiet:
      lanes.length + none > 0
        ? null
        : { why: quietWhy(), open: (due.length > 0 ? due : live).length, lastCheck: read.lastCheck, lastDay: read.lastDay },
    usual: usualOf(here, pooled, since, settings),
  };
}

function usualOf(
  here: ReadonlyArray<{ t: Trade; passes: Pass[] }>,
  pooled: (arm: string | null) => boolean,
  since: string,
  settings: Json,
): EarningsDecisions["usual"] {
  const all = here.map(({ t, passes }) => ({ t, passes, w: walk(passes) }));
  const ended = all.filter(({ w }) => w.closed !== null && w.closed.day >= since).map((r) => ({ ...r, lane: laneOf(r.t, r.w) }));
  const own = ended.filter((r) => pooled(r.t.arm));
  const apart = ended.filter((r) => !pooled(r.t.arm));
  const waited = own.filter((r) => r.lane.held !== null);
  const once = own.filter((r) => r.lane.held === null);
  const lanesOf = (rows: typeof own) => rows.map((r) => r.lane);
  const groupOf = (arm: string) => {
    const g = earningsSetApartGroup(arm);
    return g === "exit" ? arm : g!;
  };
  const reasons = [...new Set(own.map((r) => r.lane.reason))].map((reason) => {
    const mine = own.filter((r) => r.lane.reason === reason);
    return {
      reason,
      closed: mine.length,
      waited: mine.filter((r) => r.lane.held !== null).length,
      change: whole(mine, (r) => r.lane.change),
    };
  });
  const held = waited.map((r) => r.lane.held!);
  return {
    since,
    closed: own.length,
    waited: waitSum(lanesOf(waited)),
    once: waitSum(lanesOf(once)),
    blockers: ORDER.map((kind) => ({ kind, ...waitSum(lanesOf(waited.filter((r) => r.lane.blocker === kind))) })).filter(
      (b) => b.exits > 0,
    ),
    overnight: waited.filter(({ w }) => [...w.days].some((d) => d < w.closed!.day)).length,
    tookWide: own.filter(({ w }) => w.closed!.tookWide).length,
    went: own.filter(({ w }) => w.went).length,
    unpriced: all
      .filter((r) => pooled(r.t.arm))
      .reduce((n, r) => n + r.passes.filter((p) => p.gate === "unusable_mark" && p.day >= since).length, 0),
    patience: num(obj(settings["management"])["spread_gate_patience_minutes"]) ?? EARNINGS_RULES.spreadPatience,
    apart: [...new Set(apart.map((r) => groupOf(r.t.arm!)))]
      .sort(
        (a, b) =>
          Number(a === "advised") - Number(b === "advised") || Number(b === "filtered") - Number(a === "filtered") || a.localeCompare(b),
      )
      .map((key) => ({
        key,
        arm: key === "advised" || key === "filtered" ? null : key,
        ...waitSum(lanesOf(apart.filter((r) => groupOf(r.t.arm!) === key))),
      })),
    reasons: reasons.sort((a, b) => b.closed - a.closed || a.reason.localeCompare(b.reason)),
    all: whole(own, (r) => r.lane.change),
    lengths: [held.filter((m) => m <= 10).length, held.filter((m) => m > 10 && m <= 30).length, held.filter((m) => m > 30).length],
  };
}

const exitsAt = (strategy: string, settings: Json): string => {
  const v = policyOf(strategy, settings, "exec_window_start");
  return isClock(v) ? v : EARNINGS_RULES.exits;
};

/** The strategies' own trades of the era, open and closed, whatever the range. */
const ownIds = (dbPath: string, era: string | null, symbol: string | null, pooled: (arm: string | null) => boolean) =>
  new Set(
    readTrades(dbPath, "paper", era)
      .filter((t) => pooled(t.arm) && (symbol === null || t.symbol === symbol))
      .map((t) => t.orderId),
  );

function lastCheckOf(db: DatabaseHandle, day: string): string | null {
  if (!hasTable(db, "loop_iterations")) return null;
  const at = num(
    db
      .prepare<[string], Json>(
        "SELECT MAX(ran_at) AS at FROM loop_iterations WHERE session_date = ? AND status = 'ok' AND phase IN ('open_window', 'management')",
      )
      .get(day)?.["at"],
  );
  return at === null ? null : etParts(at * 1000).time;
}

function lastDayOf(db: DatabaseHandle, before: string, ids: ReadonlySet<string>): string | null {
  if (!hasTable(db, "management_events")) return null;
  const rows = db
    .prepare<[string], Json>(
      `SELECT DISTINCT session_date AS d, order_id FROM management_events
        WHERE session_date < ? AND action NOT IN ('hold', 'settle') ORDER BY session_date DESC`,
    )
    .all(before);
  return str(rows.find((r) => ids.has(String(r["order_id"])))?.["d"]);
}

export function readEarningsDecision(
  config: ConsoleConfig,
  orderId: string,
  asked: string | null,
  cal: Calendar,
  nowMs: number = Date.now(),
): EarningsDecisionDetail | null {
  const dbPath = path.join(config.paths.earningsDir, "paper_trades.db");
  const t = readTrades(dbPath, "paper", null).find((x) => x.orderId === orderId);
  if (t === undefined) return null;
  const { date: today, time } = etParts(nowMs);
  const settings = readSettings(config);
  return withReadOnlyDb<EarningsDecisionDetail | null>(dbPath, null, (db) => {
    const every = passReader(db)(orderId);
    const upTo = asked === null ? every : every.filter((p) => p.day <= asked);
    const w = walk(upTo);
    if (w.first === null || w.last === null) return null;
    const day = w.last.day;
    const steps = stepsOf(upTo, day);
    // It is decided on the check's own price and closes at the one confirmed for the order.
    const end = steps.at(-1);
    if (end?.state === "closed" && t.gross !== null) end.grossTo = r2(t.gross);
    const priced = upTo.filter((p) => p.day === day && p.gross !== null);
    const running = day === today && checking({ today, time }, cal);
    const own = w.runs.filter((r) => r.day === day);
    const blocker = w.state === "waiting" ? (KINDS[w.last.gate ?? ""] ?? "other") : blockerOf(w);
    const wide = own.filter((r) => r.kind === "wide");
    const limits =
      earningsSetApartGroup(t.arm ?? "") === "advised"
        ? null
        : exitLimits(
            t.strategy,
            t.entryCash,
            t.quantity,
            readExtras(db, new Set([orderId])).strikes.get(orderId) ?? [],
            strategySettings(t.strategy, settings),
          );
    const patience = num(policyOf(t.strategy, settings, "spread_gate_patience_minutes")) ?? EARNINGS_RULES.spreadPatience;
    const share = num(policyOf(t.strategy, settings, "max_leg_spread_pct")) ?? EARNINGS_RULES.widestLeg;
    const widest = priced.at(-1)?.widest ?? null;
    // The wait is counted from the session's first wide quote, whatever happened between.
    const over = wide.length === 0 ? null : wide[0]!.from + patience;
    // From the entry scan on, a check may not come: the scan runs first.
    const scan = [settings["entry_scan_at"], settings["entry_window_start"]].find(isClock) ?? EARNINGS_RULES.scan;
    const lastCheck = Math.min(
      closeMinute(day, cal) - EARNINGS_RULES.managementTail,
      cal.earlyCloses.includes(day) ? Infinity : minutes(scan),
    );
    const starts = exitsAt(t.strategy, settings);
    return {
      orderId,
      symbol: t.symbol,
      strategy: t.strategy,
      arm: t.arm,
      day,
      state: w.state!,
      reason: w.last.reason,
      blocker,
      running,
      until:
        !running || w.state !== "waiting"
          ? null
          : blocker === "early"
            ? { kind: "early", at: starts }
            : blocker === "wide" && over !== null && over >= minutes(time) && over < lastCheck
              ? { kind: "wide", at: clockOf(over) }
              : null,
      limit: w.last.reason === "profit_target" ? (limits?.target ?? null) : w.last.reason === "stop_loss" ? (limits?.stop ?? null) : null,
      firstGross: w.first.gross,
      gross: w.closed !== null ? (t.gross === null ? null : r2(t.gross)) : (priced.at(-1)?.gross ?? null),
      wide: wide.reduce((n, r) => n + r.to - r.from, 0),
      widest: widest === null ? null : widest * 100,
      widestLimit: share * 100,
      steps: steps.slice(-STEPS),
      earlier: Math.max(0, steps.length - STEPS),
      open: t.closedAt === null,
    };
  });
}

/** A session's passes as stretches of one decision. */
function stepsOf(passes: readonly Pass[], day: string): EarningsDecisionStep[] {
  const out: Array<EarningsDecisionStep & { key: string }> = [];
  let seen: string | null = null;
  for (const p of passes) {
    const exit = p.gate !== "unusable_mark" && p.action !== "hold";
    if (exit) seen = p.reason;
    if (p.day !== day || p.reason === "entry_session") continue;
    const state = p.gate === "unusable_mark" ? "unpriced" : !exit ? "hold" : p.executed ? "closed" : "held";
    const kind = state === "held" ? (KINDS[p.gate ?? ""] ?? "other") : null;
    const key = `${state}|${kind ?? ""}|${exit ? p.reason : ""}`;
    const last = out.at(-1);
    if (last?.key === key) {
      last.to = p.at;
      last.grossTo = p.gross ?? last.grossTo;
    } else {
      out.push({
        key,
        from: p.at,
        to: p.at,
        state,
        kind,
        reason: state === "unpriced" ? null : seen,
        grossFrom: p.gross,
        grossTo: p.gross,
      });
    }
    if (p.executed) break;
  }
  return out.map(({ key: _, ...s }) => s);
}
