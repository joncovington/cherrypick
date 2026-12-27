/**
 * MEIC's positions tab: the condors one session holds, each marked as the today tab and the Live page mark
 * them (`meicMark`), beside the buying power each arm had open through the day. The control and past advisor
 * arms are left out, as every pooled MEIC figure leaves them out (`pooledScopeSql`).
 */
import path from "node:path";
import type { MeicOpenBook, MeicOpenCondor, MeicOpenSide, MeicOpenSpan, TradingMode } from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { hasColumn, hasTable, icArm, num, str, withReadOnlyDb } from "./db.js";
import {
  etToday,
  forestSpot,
  heldSql,
  latestMeicSessionIn,
  meicCol,
  meicEntryCash,
  pooledArmClauses,
  pooledScopeSql,
  type MeicScopeFilter,
} from "./meic.js";
import { buyingPowerLimit, readMeicArmConfig, sideStop } from "./meicArmConfig.js";
import { markCondors, markLegsOf, sumMarks, type CondorMark, type MarkLegs } from "./meicMark.js";

const round2 = (v: number) => Math.round(v * 100) / 100;
/** The sum, or null where any part is missing. */
const whole = (vs: Array<number | null>): number | null =>
  vs.some((v) => v === null) ? null : round2(vs.reduce<number>((t, v) => t + v!, 0));

/** From this session MEIC stops counting a condor once both its sides have stopped (`paper.holds_a_leg`); an
 *  earlier session counted it to the close, and reads as it was counted. */
const BOTH_STOPPED_FREES_FROM = "2026-12-28";

/** `paper.ic_buying_power`: the wing less the credit, while the condor holds a leg, one side stopped or not. */
const buyingPower = (r: Record<string, unknown>): number | null => {
  const wing = num(r["wing_width"]);
  const credit = num(r["net_credit"]);
  return wing === null || credit === null ? null : round2(Math.max(0, (wing - credit) * 100 * (num(r["quantity"]) ?? 1)));
};

const COLUMNS = [
  "put_wing",
  "call_wing",
  "put_credit",
  "call_credit",
  "put_stop_cost",
  "call_stop_cost",
  "put_max_cost",
  "call_max_cost",
  "put_touch_time",
  "call_touch_time",
  "stop_trigger_current",
  "iv_rank_at_entry",
  "dollar_multiplier",
  "put_symbol",
  "long_put_symbol",
  "call_symbol",
  "long_call_symbol",
  "fees",
  "exit_time",
  "created_at",
];

export function readMeicOpen(
  config: ConsoleConfig,
  mode: TradingMode,
  day: string | null,
  scope: MeicScopeFilter,
  now: Date = new Date(),
): MeicOpenBook {
  const dbPath = path.join(config.paths.meicDir, mode === "live" ? "meic_trades.db" : "paper_trades.db");
  const empty: MeicOpenBook = {
    mode,
    tradeDate: null,
    today: false,
    condors: [],
    total: { entry: null, close: null, fees: null, net: null, unmarked: 0, at: null },
    spans: [],
    arms: [],
    spots: {},
    apart: 0,
  };
  return withReadOnlyDb<MeicOpenBook>(dbPath, empty, (db) => {
    const tradeDate = day ?? latestMeicSessionIn(db, scope.era);
    if (tradeDate === null) return empty;
    const today = tradeDate === etToday(now);
    const sc = pooledScopeSql(db, scope);
    const armSql = icArm(db);
    const rows = db
      .prepare<string[], Record<string, unknown>>(
        `SELECT id, ic_order_id, ${armSql} AS arm, symbol, status, entry_time, put_strike, call_strike, wing_width, net_credit, quantity,
                underlying_price_entry, ${meicCol(db, "settle_underlying")} AS settle_underlying,
                ${COLUMNS.map((c) => `${meicCol(db, c)} AS ${c}`).join(", ")}, (${heldSql(db)}) AS held
           FROM ic_trades WHERE trade_date = ? AND status != 'cancelled'${sc.and}
          ORDER BY entry_time, id`,
      )
      .all(tradeDate, ...sc.params);
    // The set-apart arms' own count: what the scope reads less what the pool keeps.
    const apart =
      scope.profile !== null
        ? 0
        : Number(
            db
              .prepare<string[], { n: number }>(
                `SELECT COUNT(*) AS n FROM ic_trades WHERE trade_date = ? AND status != 'cancelled'
                    AND NOT (${pooledArmClauses(`COALESCE(${armSql}, '')`)
                      .map(([c]) => c)
                      .join(" AND ")})${scope.symbol === null ? "" : " AND symbol = ?"}`,
              )
              .get(tradeDate, ...pooledArmClauses("").map(([, p]) => p), ...(scope.symbol === null ? [] : [scope.symbol]))?.n ?? 0,
          );

    const armOf = (r: Record<string, unknown>) => str(r["arm"]) ?? "live";
    const symbolOf = (r: Record<string, unknown>) => str(r["symbol"]) ?? "?";
    const cfg = readMeicArmConfig(config);
    const heldRows = rows.filter((r) => Number(r["held"]) === 1);
    const partFilled = (r: Record<string, unknown>) => str(r["status"]) === "partial_entry";

    const legs = new Map<number, MarkLegs>();
    if (today) {
      for (const r of heldRows) {
        const l = partFilled(r) ? null : markLegsOf(r);
        if (l !== null) legs.set(Number(r["id"]), l);
      }
    }
    const marks = markCondors(config, legs, now.getTime());

    const stopTimes = new Map<string, string>();
    if (rows.length > 0 && hasTable(db, "ic_spread_legs")) {
      for (const s of db
        .prepare<string[], Record<string, unknown>>(
          `SELECT ic_order_id, side, exit_time FROM ic_spread_legs
            WHERE status = 'stopped' AND ic_order_id IN (SELECT ic_order_id FROM ic_trades WHERE trade_date = ?)`,
        )
        .all(tradeDate)) {
        const at = str(s["exit_time"]);
        if (at !== null) stopTimes.set(`${str(s["ic_order_id"]) ?? ""}|${str(s["side"]) ?? ""}`, at);
      }
    }

    const side = (r: Record<string, unknown>, which: "put" | "call", mark: CondorMark | undefined): MeicOpenSide => {
      const paid = num(r[`${which}_stop_cost`]);
      const m = mark?.mids;
      const [short, long] = m === undefined ? [null, null] : which === "put" ? [m.shortPut, m.longPut] : [m.shortCall, m.longCall];
      return {
        strike: num(r[`${which}_strike`]),
        wing: num(r[`${which}_wing`]) ?? num(r["wing_width"]),
        credit: num(r[`${which}_credit`]),
        held: paid === null,
        cash: null,
        cost: paid ?? (short === null || long === null ? null : Math.round((short - long) * 10_000) / 10_000),
        stoppedAt: paid === null ? null : (stopTimes.get(`${str(r["ic_order_id"]) ?? ""}|${which}`) ?? null),
        maxCost: num(r[`${which}_max_cost`]),
        touchedAt: str(r[`${which}_touch_time`]),
      };
    };

    const condors: MeicOpenCondor[] = heldRows.map((r) => {
      const scale = (num(r["dollar_multiplier"]) ?? 100) * (num(r["quantity"]) ?? 1);
      const mark = marks.get(Number(r["id"]));
      const credit = num(r["net_credit"]);
      const entry = meicEntryCash(
        credit,
        num(r["put_credit"]),
        num(r["call_credit"]),
        num(r["dollar_multiplier"]) ?? 100,
        num(r["quantity"]) ?? 1,
      );
      const close = mark?.exitCash ?? null;
      const fees = num(r["fees"]);
      const [put, call] = [side(r, "put", mark), side(r, "call", mark)];
      const cashOf = (s: MeicOpenSide) => (s.cost === null ? null : round2(-s.cost * scale));
      const putCash = cashOf(put);
      return {
        id: str(r["ic_order_id"]) ?? String(r["id"]),
        arm: armOf(r),
        symbol: symbolOf(r),
        enteredAt: str(r["entry_time"]),
        partFilled: partFilled(r),
        put: { ...put, cash: putCash },
        // The rest of the close, so the two add up to it to the cent.
        call: { ...call, cash: close !== null && putCash !== null ? round2(close - putCash) : cashOf(call) },
        quantity: num(r["quantity"]),
        credit,
        buyingPower: buyingPower(r),
        stopAt: sideStop(armOf(r), mode, cfg, num(r["stop_trigger_current"]), credit),
        ivRank: num(r["iv_rank_at_entry"]),
        entry,
        close,
        fees,
        net: entry === null || close === null || fees === null ? null : round2(entry + close - fees),
      };
    });
    const sum = sumMarks(
      heldRows.map((r, i) => ({ mark: marks.get(Number(r["id"])) ?? null, entryCash: condors[i]!.entry, feesToDate: condors[i]!.fees })),
    );

    /** When the second side's stop freed the condor; null unless both stopped, and before MEIC freed one. */
    const bothStoppedAt = (r: Record<string, unknown>): string | null => {
      if (tradeDate < BOTH_STOPPED_FREES_FROM) return null;
      const id = str(r["ic_order_id"]) ?? "";
      const [put, call] = [stopTimes.get(`${id}|put`), stopTimes.get(`${id}|call`)];
      // One day's stamps in one format, so the later one sorts last.
      return put === undefined || call === undefined ? null : put > call ? put : call;
    };

    const spans: MeicOpenSpan[] = rows.map((r) => {
      return {
        arm: armOf(r),
        symbol: symbolOf(r),
        from: str(r["entry_time"]) ?? str(r["created_at"]),
        to: bothStoppedAt(r) ?? str(r["exit_time"]),
        buyingPower: buyingPower(r) ?? 0,
        working: str(r["status"]) === "pending",
      };
    });

    // An arm that held nothing still has its room to show, so the arms that checked for an entry count too.
    const pairs = new Map(spans.map((s) => [`${s.arm}|${s.symbol}`, { arm: s.arm, symbol: s.symbol }]));
    if (hasTable(db, "entry_attempts") && hasColumn(db, "entry_attempts", "arm")) {
      const pooled: Array<[string, string]> = scope.profile !== null ? [["arm = ?", scope.profile]] : pooledArmClauses("arm");
      const named: Array<[string, string]> = scope.symbol === null ? pooled : [...pooled, ["symbol = ?", scope.symbol]];
      for (const r of db
        .prepare<string[], Record<string, unknown>>(
          `SELECT DISTINCT arm, symbol FROM entry_attempts
            WHERE trade_date = ? AND arm IS NOT NULL${named.map(([c]) => ` AND ${c}`).join("")}`,
        )
        .all(tradeDate, ...named.map(([, p]) => p))) {
        pairs.set(`${armOf(r)}|${symbolOf(r)}`, { arm: armOf(r), symbol: symbolOf(r) });
      }
    }

    const priced = [...new Set(condors.map((c) => c.symbol))];
    return {
      mode,
      tradeDate,
      today,
      condors,
      total: {
        entry: condors.length === 0 ? null : whole(condors.map((c) => c.entry)),
        close: condors.length === 0 ? null : whole(condors.map((c) => c.close)),
        fees: condors.length === 0 ? null : whole(condors.map((c) => c.fees)),
        net: sum.value,
        unmarked: sum.unmarked,
        at: sum.at,
      },
      spans,
      arms: [...pairs.values()].map((p) => ({ ...p, limit: buyingPowerLimit(p.arm, mode, cfg) })),
      spots: Object.fromEntries(
        priced.map((s) => [
          s,
          forestSpot(
            config,
            tradeDate,
            s,
            rows.filter((r) => symbolOf(r) === s),
          ),
        ]),
      ),
      apart,
    };
  });
}
