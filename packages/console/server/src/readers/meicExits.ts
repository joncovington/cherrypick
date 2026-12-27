/**
 * MEIC's exits tab: how each arm's condors ended over a window, what its stops paid against what the same
 * sides cost at the settlement, and what became of a side once the index reached its short strike.
 *
 * `*_settle_value` is what a side cost at the settlement, recorded for a stopped side too (meic's
 * docs/reference.md), so the comparison is two recorded figures. A condor closed before the bell has one as
 * of that moment, not the settlement, so its stops are left out and counted.
 */
import path from "node:path";
import {
  meicSetApartGroup,
  type MeicEnding,
  type MeicExitArm,
  type MeicExits,
  type MeicStop,
  type MeicStopSum,
  type MeicTouches,
  type TradingMode,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { hasTable, icArm, memoReadOnlyDb, num, str } from "./db.js";
import {
  MEIC_ENDINGS,
  endingSql,
  etToday,
  forcedOut,
  heldSql,
  meicCol,
  pooledScopeSql,
  resolveMeicSession,
  scopeSql,
  type MeicScopeFilter,
} from "./meic.js";
import { readMeicArmConfig, sideStop } from "./meicArmConfig.js";
import { FEES_MISSING, MEIC_NET, feesRecorded } from "./meicNet.js";
import { summaryWindow, t95 } from "./summary/common.js";

const round2 = (v: number) => Math.round(v * 100) / 100;
const SIDES = ["put", "call"] as const;

/** Fewer sessions than this say nothing about a spread between sessions. */
const MIN_SESSIONS = 5;

export function addStops(stops: readonly MeicStop[]): MeicStopSum {
  const sum = (of: (s: MeicStop) => number) => round2(stops.reduce((t, s) => t + of(s), 0));
  return {
    stops: stops.length,
    saved: stops.filter((s) => s.diff > 0).length,
    sessions: new Set(stops.map((s) => s.tradeDate)).size,
    paid: sum((s) => s.paidCash),
    held: sum((s) => s.heldCash),
    diff: sum((s) => s.diff),
  };
}

/**
 * The mean difference a stop and its 95% interval. Stops of one session answer to the same move, so the
 * spread is taken between sessions (each session's summed distance from the mean), not between stops.
 */
export function perStop(stops: readonly MeicStop[]): MeicExits["perStop"] {
  const n = stops.length;
  const mean = stops.reduce((t, s) => t + s.diff, 0) / (n || 1);
  const off = new Map<string, number>();
  for (const s of stops) off.set(s.tradeDate, (off.get(s.tradeDate) ?? 0) + s.diff - mean);
  const k = off.size;
  if (k < MIN_SESSIONS) return null;
  const se = Math.sqrt((k / (k - 1)) * [...off.values()].reduce((t, v) => t + v * v, 0)) / n;
  const half = t95(k - 1) * se;
  return { mean: round2(mean), ci95: [round2(mean - half), round2(mean + half)] };
}

type Row = Record<string, unknown>;
interface TouchCount extends Omit<MeicTouches, "hasStop" | "hours"> {
  hours: Map<number, number>;
}
type Read = Omit<MeicExits, "mode" | "window" | "touches"> & { touches: TouchCount[] };

/** The hour of a first touch. One seen as the loop settles the day belongs to the last hour. */
const hourOf = (at: string): number | null => {
  const m = /^\d{4}-\d{2}-\d{2}[T ](\d{2}):/.exec(at);
  return m === null ? null : Math.min(15, Number(m[1]));
};

export function readMeicExits(
  config: ConsoleConfig,
  mode: TradingMode,
  scope: MeicScopeFilter,
  range: string | undefined,
  day: string | null,
  now: Date = new Date(),
): MeicExits {
  const dbPath = path.join(config.paths.meicDir, mode === "live" ? "meic_trades.db" : "paper_trades.db");
  const win = summaryWindow(range, day ?? resolveMeicSession(config, mode, scope.era));
  const today = etToday(now);
  const empty: Read = {
    arms: [],
    open: 0,
    stops: [],
    total: addStops([]),
    perStop: null,
    stopArms: [],
    waiting: 0,
    unsettled: 0,
    touches: [],
  };
  const key = `meic-exits:${dbPath}:${today}:${JSON.stringify([scope, win])}`;
  const read = memoReadOnlyDb<Read>(dbPath, key, empty, (db) => {
    const armSql = icArm(db);
    const dates = [
      win.from === null ? null : (["trade_date >= ?", win.from] as const),
      win.to === null ? null : (["trade_date <= ?", win.to] as const),
    ].filter((x) => x !== null);
    const where = (sc: { and: string; params: string[] }) => ({
      sql: `COALESCE(status, '') != 'cancelled'${dates.map(([c]) => ` AND ${c}`).join("")}${sc.and}`,
      params: [...dates.map(([, p]) => p), ...sc.params],
    });
    // The pool leaves the set-apart arms out; the rows by arm name them all, so every one can be picked.
    const pool = where(pooledScopeSql(db, scope));
    const every = mode === "live" ? pool : where(scopeSql(db, { ...scope, profile: null }));

    const arms: MeicExitArm[] = db
      .prepare<string[], Row>(
        `SELECT arm, COUNT(*) AS condors, SUM(${MEIC_NET}) AS net, ${FEES_MISSING},
                ${MEIC_ENDINGS.map((e) => `SUM(ending = '${e}') AS n_${e}`).join(", ")}
           FROM (SELECT ${armSql} AS arm, pnl, fees, ${endingSql(db)} AS ending FROM ic_trades WHERE ${every.sql})
          WHERE ending IS NOT NULL AND ending != 'part' GROUP BY arm`,
      )
      .all(...every.params)
      .map((r) => {
        const arm = str(r["arm"]) ?? "live";
        return {
          arm,
          group: meicSetApartGroup(arm),
          condors: Number(r["condors"]),
          endings: MEIC_ENDINGS.flatMap((ending: MeicEnding) => {
            const trades = Number(r[`n_${ending}`]);
            return trades === 0 ? [] : [{ ending, trades }];
          }),
          net: feesRecorded(r, round2(Number(r["net"]))),
        };
      })
      .sort((a, b) => Number(a.group !== null) - Number(b.group !== null) || b.condors - a.condors || a.arm.localeCompare(b.arm));

    const open = Number(
      db.prepare<string[], Row>(`SELECT COUNT(*) AS n FROM ic_trades WHERE ${pool.sql} AND ${heldSql(db)}`).get(...pool.params)?.["n"] ?? 0,
    );

    const cols = ["dollar_multiplier", "exit_reason", ...SIDES.flatMap((s) => [`${s}_stop_cost`, `${s}_settle_value`, `${s}_touch_time`])]
      .map((c) => `${meicCol(db, c)} AS ${c}`)
      .join(", ");
    const ofRows = (w: { sql: string; params: string[] }, more: string) =>
      db
        .prepare<string[], Row>(
          `SELECT ic_order_id, ${armSql} AS arm, symbol, trade_date, status, pnl, quantity, ${cols} FROM ic_trades WHERE ${w.sql} AND (${more})`,
        )
        .all(...w.params);
    const either = (what: string) => SIDES.map((s) => `${meicCol(db, `${s}_${what}`)} IS NOT NULL`).join(" OR ");

    const at = new Map<string, string>();
    if (hasTable(db, "ic_spread_legs")) {
      for (const l of db.prepare<[], Row>("SELECT ic_order_id, side, exit_time FROM ic_spread_legs WHERE status = 'stopped'").all()) {
        const t = str(l["exit_time"]);
        if (t !== null) at.set(`${String(l["ic_order_id"])}|${String(l["side"])}`, t);
      }
    }
    const inPool = (arm: string) => (scope.profile !== null ? arm === scope.profile : meicSetApartGroup(arm) === null);
    const all: MeicStop[] = [];
    let waiting = 0;
    let unsettled = 0;
    for (const r of ofRows(every, either("stop_cost"))) {
      const arm = str(r["arm"]) ?? "live";
      const id = str(r["ic_order_id"]) ?? "";
      const tradeDate = str(r["trade_date"]) ?? "";
      const scale = (num(r["dollar_multiplier"]) ?? 100) * (num(r["quantity"]) ?? 1);
      for (const side of SIDES) {
        const paid = num(r[`${side}_stop_cost`]);
        const held = num(r[`${side}_settle_value`]);
        if (paid === null) continue;
        if (held === null || forcedOut(r)) {
          if (inPool(arm)) {
            if (held === null && tradeDate === today) waiting += 1;
            else unsettled += 1;
          }
          continue;
        }
        const paidCash = round2(-paid * scale);
        const heldCash = held === 0 ? 0 : round2(-held * scale);
        const diff = round2(paidCash - heldCash);
        all.push({
          id,
          arm,
          symbol: str(r["symbol"]) ?? "?",
          tradeDate,
          side,
          at: at.get(`${id}|${side}`) ?? null,
          paid,
          held,
          paidCash,
          heldCash,
          diff,
        });
      }
    }
    const stops = all
      .filter((s) => inPool(s.arm))
      .sort((a, b) => b.diff - a.diff || a.tradeDate.localeCompare(b.tradeDate) || a.id.localeCompare(b.id));
    // With an arm picked its own line is the whole card.
    const lines = scope.profile === null ? all : stops;
    const stopArms = [...new Set(lines.map((s) => s.arm))]
      .map((arm) => ({ arm, group: meicSetApartGroup(arm), ...addStops(lines.filter((s) => s.arm === arm)) }))
      .sort((a, b) => Number(a.group !== null) - Number(b.group !== null) || b.stops - a.stops || a.arm.localeCompare(b.arm));

    const touches = new Map<string, TouchCount>();
    for (const r of ofRows(pool, either("touch_time"))) {
      const arm = str(r["arm"]) ?? "live";
      const closed = num(r["pnl"]) !== null && str(r["status"]) !== "partial";
      const t = touches.get(arm) ?? { arm, worthless: 0, settled: 0, stopped: 0, early: 0, hours: new Map<number, number>() };
      for (const side of SIDES) {
        const first = str(r[`${side}_touch_time`]);
        const stopped = num(r[`${side}_stop_cost`]) !== null;
        // A side still held has no ending yet.
        if (first === null || (!stopped && !closed)) continue;
        t[stopped ? "stopped" : forcedOut(r) ? "early" : (num(r[`${side}_settle_value`]) ?? 0) > 0 ? "settled" : "worthless"] += 1;
        const hour = hourOf(first);
        if (hour !== null) t.hours.set(hour, (t.hours.get(hour) ?? 0) + 1);
        touches.set(arm, t);
      }
    }
    return {
      arms,
      open,
      stops,
      total: addStops(stops),
      perStop: perStop(stops),
      stopArms,
      waiting,
      unsettled,
      touches: [...touches.values()],
    };
  });
  // Outside the memo, which only the ledger moves: the config decides whether an arm has a stop. One that
  // stopped a side had one, whatever the config says of it now.
  const cfg = readMeicArmConfig(config);
  const stopped = new Set(read.stops.map((s) => s.arm));
  return {
    ...read,
    mode,
    window: win,
    touches: read.touches.map((t) => ({
      ...t,
      hasStop: t.stopped > 0 || stopped.has(t.arm) || sideStop(t.arm, mode, cfg, null, 1) !== null,
      hours: [...t.hours].map(([hour, n]) => ({ hour, n })).sort((a, b) => a.hour - b.hour),
    })),
  };
}
