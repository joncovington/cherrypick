/**
 * The Live page's meic tab: MEIC's live loop, read-only (2026-10-15). The flies Live tab's shape,
 * cut to what MEIC's live loop records -- it keeps no per-tick marks and no decision journal of its
 * own, so there is no intraday curve and no activity feed here.
 *
 * Every figure comes off a file, never the broker and never Python:
 * - the live ledger `data/meic/meic_trades.db` (`ic_trades`), the same path every other MEIC
 *   reader here resolves for live mode (and the orchestrator's `modules.meic.live_db`);
 * - the arm record `state/meic-live-arm.json` (`core.live`: armed = present and dated today ET);
 * - beside the ledger, the loop's `live_orphans.json` (`{at, orphans}`), `live_held.json` and
 *   `live_broker_health.json` (`core.execution`'s three files), read the way `read_orphans`,
 *   `read_hold` and `read_broker_health` read them;
 * - the suite halt flag `state/halt-live.flag`, and `live.disarm_time` / `live.symbol` /
 *   `enable_live_trading` from `config/meic.json`.
 *
 * The one figure not off the ledger is an open condor's mark (2026-11-07): its four leg symbols, as the
 * ledger records them, read from the stream cache the streamer fills for MEIC's own live request, with
 * Live > positions' two-minute rule (`manageLive.readFresh`). Nothing is marked from a stale or
 * one-sided quote, and a condor with a side already closed is not marked at all.
 *
 * Mirrors, not derivations: the open set is `live_loop.overdue_settlement`'s status list
 * (`pending`, `open`, `partial`, `partial_entry`), a side with a recorded close cost is closed,
 * resolved rows are the three terminal statuses paper.py writes (`stopped`, `expired`,
 * `force_closed`), and money is `readers/meic.ts::meicTradeCash` -- the MEIC trade standard, pinned
 * by `meic-trade-standard` -- so this tab and the MEIC page cannot disagree about a row. Cancelled
 * rows are in neither table: an entry that never filled never held risk.
 *
 * `readOnlyDb`, not `withReadOnlyDb`: "no live ledger here" and "the read threw" are different
 * facts and the payload says which. Nothing here touches an order.
 */
import fs from "node:fs";
import path from "node:path";
import type Database from "better-sqlite3";
import { sumIfAllRecorded } from "@console/shared";
import type {
  LiveMeicArm,
  LiveMeicBrokerHealth,
  LiveMeicHeld,
  LiveMeicHistoryRow,
  LiveMeicOpenRow,
  LiveMeicOrphan,
  LiveMeicPayload,
  LiveMeicTotals,
  LiveTodayLoop,
  MeicTradeRow,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { hasColumn, hasTable, num, readJson, readOnlyDb, registryArm, str } from "./db.js";

export { registryArm };
import { meicTradeCash } from "./meic.js";
import { legToStreamer, readFresh } from "./manageLive.js";
import { readModuleGate } from "../services/liveLock.js";

/** `live_loop.DEFAULT_DISARM`: the loop's own default when `live.disarm_time` is unset. */
export const DEFAULT_DISARM = "17:00";

const OPEN_STATUSES = ["pending", "open", "partial", "partial_entry"] as const;
/** Live > positions' rule: a quote older than this is no mark. */
export const MARK_MAX_AGE_S = 120;
const RESOLVED_STATUSES = ["stopped", "expired", "force_closed"] as const;

const EMPTY_TOTALS: LiveMeicTotals = {
  trades: 0,
  sessions: 0,
  gross: 0,
  fees: 0,
  settlementFees: 0,
  settlementRecorded: 0,
  settlementTrades: 0,
  net: 0,
  feesTrades: 0,
  feesRecorded: 0,
  netRecorded: 0,
};

function round2(v: number): number {
  return Math.round(v * 100) / 100;
}

export function etParts(now: Date): { session: string; minute: number } {
  const session = now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(now);
  const h = Number(parts.find((p) => p.type === "hour")?.value ?? "0") % 24;
  const m = Number(parts.find((p) => p.type === "minute")?.value ?? "0");
  return { session, minute: h * 60 + m };
}

/** `HH:MM` to minutes, or null for anything else (an unreadable time disarms nothing here). */
export function minutesOf(hhmm: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hhmm.trim());
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

/** Is `login` the main broker login (the `live` block, the paths MEIC always had)? */
function isMain(login: string | null | undefined): boolean {
  return !login || login === "main";
}

/** The ledger of one live account: `meicDir/meic_trades.db` for the main login, `meicDir/<login>/
 *  meic_trades.db` for one on another broker login (MEIC's `live_accounts`). Every sibling file the
 *  loop writes sits beside it. */
export function meicLiveDbPath(config: ConsoleConfig, login: string | null = null): string {
  return isMain(login) ? path.join(config.paths.meicDir, "meic_trades.db") : path.join(config.paths.meicDir, login!, "meic_trades.db");
}

/** MEIC's live accounts beyond the main one, as the orchestrator derives their jobs
 *  (`config.live_accounts`): an entry under `live_accounts` in MEIC's config whose login is in
 *  `broker.logins` and that is enabled or already has a ledger with something in it. */
export function meicLiveAccounts(config: ConsoleConfig): string[] {
  const meicCfg = readJson(path.join(config.paths.cherrypick, "config", "meic.json")) ?? {};
  const suite = readJson(path.join(config.paths.cherrypick, "config.json")) ?? {};
  const broker = (typeof suite["broker"] === "object" && suite["broker"] !== null ? suite["broker"] : {}) as Record<string, unknown>;
  const known = new Set(
    (Array.isArray(broker["logins"]) ? broker["logins"] : [])
      .map((e) => (typeof e === "object" && e !== null ? (e as Record<string, unknown>)["name"] : null))
      .filter((n): n is string => typeof n === "string" && n !== "main"),
  );
  const raw = meicCfg["live_accounts"];
  if (typeof raw !== "object" || raw === null) return [];
  return Object.entries(raw as Record<string, unknown>)
    .filter(([login, entry]) => {
      if (!known.has(login) || typeof entry !== "object" || entry === null) return false;
      if ((entry as Record<string, unknown>)["enabled"] === true) return true;
      const ledger = meicLiveDbPath(config, login);
      return fs.existsSync(ledger) && fs.statSync(ledger).size > 0;
    })
    .map(([login]) => login)
    .sort();
}

/** One live account's `live` block: the main one's, or its `live_accounts.<login>` entry with the
 *  timing it leaves out taken from `live` (MEIC's own `live_account.config_view`). */
export function meicLiveBlock(meicCfg: Record<string, unknown>, login: string | null): Record<string, unknown> | null {
  const base = (typeof meicCfg["live"] === "object" && meicCfg["live"] !== null ? meicCfg["live"] : {}) as Record<string, unknown>;
  if (isMain(login)) return base;
  const entries = (
    typeof meicCfg["live_accounts"] === "object" && meicCfg["live_accounts"] !== null ? meicCfg["live_accounts"] : {}
  ) as Record<string, unknown>;
  const entry = entries[login!];
  if (typeof entry !== "object" || entry === null) return null;
  const out = { ...(entry as Record<string, unknown>) };
  for (const key of ["disarm_time", "disarm_grace_minutes", "entry_window_start", "entry_window_end"]) {
    if (!(key in out) && key in base) out[key] = base[key];
  }
  return out;
}

function readArm(config: ConsoleConfig, session: string, minute: number, login: string | null = null): LiveMeicArm {
  const recordName = isMain(login) ? "meic-live-arm.json" : `meic.${login}-live-arm.json`;
  const record = readJson(path.join(config.paths.cherrypick, "state", recordName));
  const date = str(record?.["date"]);
  const meicCfg = readJson(path.join(config.paths.cherrypick, "config", "meic.json")) ?? {};
  const live = meicLiveBlock(meicCfg, login) ?? {};
  const disarmTime = str(live["disarm_time"]) ?? DEFAULT_DISARM;
  const disarmMin = minutesOf(disarmTime);
  return {
    armed: date === session,
    date,
    at: str(record?.["at"]),
    stale: date !== null && date !== session,
    disarmTime,
    pastDisarm: disarmMin !== null && minute >= disarmMin,
    halted: fs.existsSync(path.join(config.paths.cherrypick, "state", "halt-live.flag")),
    // The module's master switch, and for another login's account its own `enabled` too.
    liveEnabled: isMain(login)
      ? readModuleGate(config, "meic").liveEnabled
      : readModuleGate(config, "meic").liveEnabled === true && live["enabled"] === true,
    symbol: str(live["symbol"]),
  };
}

/** `core.execution.read_orphans`: the last sweep's list, [] with no readable file. */
export function readOrphans(dir: string): LiveMeicPayload["orphans"] {
  const doc = readJson(path.join(dir, "live_orphans.json"));
  if (doc === null) return { at: null, orders: [] };
  const raw = Array.isArray(doc["orphans"]) ? (doc["orphans"] as unknown[]) : [];
  const orders: LiveMeicOrphan[] = raw.map((o) => {
    const r = (typeof o === "object" && o !== null ? o : {}) as Record<string, unknown>;
    const id = r["order_id"];
    return {
      orderId: id === null || id === undefined ? null : String(id),
      status: str(r["status"]),
      underlyingSymbol: str(r["underlying_symbol"]),
      externalIdentifier: str(r["external_identifier"]),
    };
  });
  return { at: str(doc["at"]), orders };
}

/** `core.execution.read_hold`: an absent file holds nothing; an unreadable one is reported held. */
export function readHeld(dir: string): LiveMeicHeld {
  const p = path.join(dir, "live_held.json");
  if (!fs.existsSync(p)) return { unresolved: [], unrecorded: [] };
  const doc = readJson(p);
  if (doc === null || Array.isArray(doc)) return { unresolved: ["<unreadable hold file>"], unrecorded: [] };
  const unresolvedRaw = doc["unresolved"];
  const unresolved = typeof unresolvedRaw === "object" && unresolvedRaw !== null ? Object.keys(unresolvedRaw as object).sort() : [];
  const unrecordedRaw = doc["unrecorded"];
  const unrecorded =
    typeof unrecordedRaw === "object" && unrecordedRaw !== null
      ? Object.entries(unrecordedRaw as Record<string, unknown>).map(([ext, o]) => {
          const id = typeof o === "object" && o !== null ? (o as Record<string, unknown>)["order_id"] : undefined;
          return { ext, orderId: String(id ?? null) };
        })
      : [];
  return { unresolved, unrecorded };
}

/** `core.execution.read_broker_health`: the persisted broker-contact record, null with none. */
export function readBrokerHealth(dir: string): LiveMeicBrokerHealth | null {
  const doc = readJson(path.join(dir, "live_broker_health.json"));
  if (doc === null || Array.isArray(doc)) return null;
  return {
    lastOkAt: str(doc["last_ok_at"]),
    failingSince: str(doc["failing_since"]),
    failures: num(doc["failures"]) ?? 0,
    lastErrorAt: str(doc["last_error_at"]),
    lastError: str(doc["last_error"]),
  };
}

/** An `ic_trades` column, or NULL on a ledger that predates it. */
function col(db: Database.Database, name: string): string {
  return hasColumn(db, "ic_trades", name) ? name : "NULL";
}

function inList(values: readonly string[]): string {
  return values.map((v) => `'${v}'`).join(", ");
}

/** An open condor's legs as the cache keys them (short put, long put, short call, long call), and the
 *  dollars one point of the condor is worth. */
export interface MarkLegs {
  symbols: [string, string, string, string];
  scale: number;
}

interface Ledger {
  open: LiveMeicOpenRow[];
  history: LiveMeicHistoryRow[];
  totals: LiveMeicTotals;
  legs: Map<number, MarkLegs>;
}

function readLedger(db: Database.Database, session: string): Ledger {
  if (!hasTable(db, "ic_trades")) return { open: [], history: [], totals: EMPTY_TOTALS, legs: new Map() };
  const legs = new Map<number, MarkLegs>();
  const money = `${col(db, "dollar_multiplier")} AS dollar_multiplier,
                 ${col(db, "settlement_fees")} AS settlement_fees,
                 ${col(db, "slippage_dollars")} AS slippage_dollars,
                 ${col(db, "put_settle_value")} AS put_settle_value,
                 ${col(db, "call_settle_value")} AS call_settle_value`;

  const open = db
    .prepare<[], Record<string, unknown>>(
      `SELECT id, trade_date, entry_time, symbol, ${registryArm(db)} AS arm, status,
              put_strike, call_strike, wing_width, quantity, net_credit, put_credit, call_credit,
              pnl, fees, exit_reason, put_stop_cost, call_stop_cost,
              ${col(db, "put_stop_fill_status")} AS put_stop_fill_status,
              ${col(db, "call_stop_fill_status")} AS call_stop_fill_status,
              ${col(db, "fill_confirmed_at")} AS fill_confirmed_at, ${money},
              ${col(db, "put_symbol")} AS put_symbol, ${col(db, "long_put_symbol")} AS long_put_symbol,
              ${col(db, "call_symbol")} AS call_symbol, ${col(db, "long_call_symbol")} AS long_call_symbol
         FROM ic_trades WHERE status IN (${inList(OPEN_STATUSES)}) ORDER BY trade_date DESC, id DESC`,
    )
    .all()
    .map((r): LiveMeicOpenRow => {
      const status = str(r["status"]) ?? "";
      const working = status === "pending";
      const tradeDate = str(r["trade_date"]) ?? "";
      const id = num(r["id"]) ?? 0;
      const symbols = ["put_symbol", "long_put_symbol", "call_symbol", "long_call_symbol"].map((k) => legToStreamer(str(r[k]) ?? ""));
      if (symbols.every((s) => s !== "")) {
        legs.set(id, { symbols: symbols as MarkLegs["symbols"], scale: (num(r["dollar_multiplier"]) ?? 100) * (num(r["quantity"]) ?? 1) });
      }
      return {
        id,
        tradeDate,
        entryTime: str(r["entry_time"]),
        symbol: str(r["symbol"]) ?? "",
        arm: str(r["arm"]),
        status,
        working,
        putStrike: num(r["put_strike"]),
        callStrike: num(r["call_strike"]),
        wingWidth: num(r["wing_width"]),
        quantity: num(r["quantity"]),
        netCredit: num(r["net_credit"]),
        // A working order has no fill: the credit on the row is the limit asked, not cash taken in.
        entryCash: working ? null : meicTradeCash(r).entryCash,
        putHeld: !working && num(r["put_stop_cost"]) === null,
        callHeld: !working && num(r["call_stop_cost"]) === null,
        putClosing: str(r["put_stop_fill_status"]) === "pending",
        callClosing: str(r["call_stop_fill_status"]) === "pending",
        fillConfirmedAt: str(r["fill_confirmed_at"]),
        overdue: tradeDate < session,
        mark: null,
        // The entry's fee, plus a stop's where one fired; unrecorded is null, never a zero.
        feesToDate: working ? null : num(r["fees"]),
      };
    });

  const history = db
    .prepare<[], Record<string, unknown>>(
      `SELECT id, trade_date, entry_time, symbol, ${registryArm(db)} AS arm, put_strike, call_strike, wing_width,
              net_credit, put_credit, call_credit, quantity, status, pnl, fees, exit_reason, iv_rank_at_entry,
              put_stop_cost, call_stop_cost, ${money}
         FROM ic_trades WHERE status IN (${inList(RESOLVED_STATUSES)}) ORDER BY trade_date DESC, id DESC`,
    )
    .all()
    .map((r): LiveMeicHistoryRow => ({
      mode: "live",
      id: num(r["id"]) ?? 0,
      tradeDate: str(r["trade_date"]) ?? "",
      entryTime: str(r["entry_time"]),
      symbol: str(r["symbol"]) ?? "",
      arm: str(r["arm"]),
      putStrike: num(r["put_strike"]),
      callStrike: num(r["call_strike"]),
      wingWidth: num(r["wing_width"]),
      netCredit: num(r["net_credit"]),
      quantity: num(r["quantity"]),
      status: str(r["status"]) ?? "",
      ...meicTradeCash(r),
      exitReason: str(r["exit_reason"]),
      ivRankAtEntry: num(r["iv_rank_at_entry"]),
    }));

  return { open, history, totals: totalsOf(history), legs };
}

/**
 * Totals summed off the rows as rendered, so the chip and the table add up the same way:
 * gross − fees − settlement = net. Settlement over any row that never recorded it is n/r, and that
 * row's settlement stays inside its fee total (the standard's rule for a split never recorded).
 */
export function totalsOf(rows: MeicTradeRow[]): LiveMeicTotals {
  let gross = 0;
  let fees = 0;
  let feesTrades = 0;
  let settlement = 0;
  let settlementTrades = 0;
  let net = 0;
  const sessions = new Set<string>();
  for (const r of rows) {
    sessions.add(r.tradeDate);
    gross += r.gross ?? 0;
    // A row that never recorded its fees has a null net too (meicTradeCash): both totals then read
    // n/r, with the recorded share kept beside them -- never a partial sum dressed as the total.
    if (r.fees !== null && r.net !== null) {
      fees += r.fees;
      net += r.net;
      feesTrades += 1;
    }
    if (r.settlementFees !== null) {
      settlement += r.settlementFees;
      settlementTrades += 1;
    }
  }
  return {
    trades: rows.length,
    sessions: sessions.size,
    gross: round2(gross),
    fees: sumIfAllRecorded(round2(fees), feesTrades, rows.length),
    settlementFees: sumIfAllRecorded(round2(settlement), settlementTrades, rows.length),
    settlementRecorded: round2(settlement),
    settlementTrades,
    net: sumIfAllRecorded(round2(net), feesTrades, rows.length),
    feesTrades,
    feesRecorded: round2(fees),
    netRecorded: round2(net),
  };
}

export type CondorMark = NonNullable<LiveMeicOpenRow["mark"]>;

/** Each condor in `legs` whose four legs all have a fresh mid (`MARK_MAX_AGE_S`), marked by its id: the
 *  cost to buy it back at the mids and that cost as whole-position cash. A condor missing a mid is absent. */
export function markCondors(config: ConsoleConfig, legs: Map<number, MarkLegs>, now: number): Map<number, CondorMark> {
  const out = new Map<number, CondorMark>();
  if (legs.size === 0) return out;
  const fresh = readFresh(
    config,
    [...legs.values()].flatMap((l) => l.symbols),
    now,
    MARK_MAX_AGE_S,
  );
  if (fresh.oldest === null) return out;
  const at = new Date(fresh.oldest).toISOString();
  for (const [id, { symbols, scale }] of legs) {
    const [shortPut, longPut, shortCall, longCall] = symbols.map((s) => fresh.mids.get(s) ?? null);
    if (shortPut == null || longPut == null || shortCall == null || longCall == null) continue;
    const closeCost = Math.round((shortPut + shortCall - longPut - longCall) * 10_000) / 10_000;
    const exitCash = Math.round(-closeCost * scale * 100) / 100;
    out.set(id, { at, mids: { shortPut, longPut, shortCall, longCall }, closeCost, exitCash });
  }
  return out;
}

/** Each held, filled condor whose four legs all have a fresh mid, marked; every other row unchanged. */
export function markOpen(config: ConsoleConfig, open: LiveMeicOpenRow[], legs: Map<number, MarkLegs>, now: number): LiveMeicOpenRow[] {
  const markable = open.filter((r) => !r.working && !r.overdue && r.putHeld && r.callHeld && legs.has(r.id));
  if (markable.length === 0) return open;
  const marks = markCondors(config, new Map(markable.map((r) => [r.id, legs.get(r.id)!])), now);
  return open.map((r) => {
    const mark = marks.get(r.id);
    return mark === undefined ? r : { ...r, mark };
  });
}

export const MEIC_MARK_BASIS =
  "unrealised net if bought back now at the stream cache's mid: each held condor's entry credit less its cost to close and its fees to date; " +
  "n/r when any held condor is unmarked (a side already closed, or a leg without a fresh two-sided quote) or has no fees recorded";

/**
 * MEIC's loop mark (2026-11-07): the open condors' stream-cache marks (`markOpen`), summed as
 * whole-position cash, entry credit plus the close at the mark, less each condor's fees to date (so it
 * reads as flies' and bwb's marks do, and the suite can total them). Nothing held is no mark; one held
 * condor without a mark makes the sum n/r rather than a part-sum that reads as the whole book. Entries
 * still working hold nothing and are left out. `at` is the oldest quote behind the sum.
 */
export function meicOpenMark(
  open: ReadonlyArray<Pick<LiveMeicOpenRow, "working" | "mark" | "entryCash" | "feesToDate">>,
): LiveTodayLoop["mark"] {
  const held = open.filter((r) => !r.working);
  if (held.length === 0) return { value: null, at: null, basis: MEIC_MARK_BASIS };
  const marked = held.flatMap((r) =>
    r.mark !== null && r.entryCash !== null && r.feesToDate !== null
      ? [{ cash: r.entryCash + r.mark.exitCash - r.feesToDate, at: r.mark.at }]
      : [],
  );
  if (marked.length < held.length) return { value: null, at: null, basis: MEIC_MARK_BASIS };
  const value = Math.round(marked.reduce((t, m) => t + m.cash, 0) * 100) / 100;
  const at = marked.map((m) => m.at).sort()[0] ?? null;
  return { value, at, basis: MEIC_MARK_BASIS };
}

export function readMeicLive(config: ConsoleConfig, now: Date = new Date(), login: string | null = null): LiveMeicPayload {
  const { session, minute } = etParts(now);
  const dbPath = meicLiveDbPath(config, login);
  const dir = path.dirname(dbPath);
  const ledger = readOnlyDb(dbPath, (db) => readLedger(db, session));
  const value = ledger.status === "ok" ? ledger.value : null;
  return {
    generatedAt: now.toISOString(),
    session,
    // Which live account this is, and every one MEIC has, for the page's account picker.
    login: isMain(login) ? "main" : login!,
    accounts: ["main", ...meicLiveAccounts(config)],
    ledger: ledger.status,
    ledgerError: ledger.status === "failed" ? ledger.error : null,
    arm: readArm(config, session, minute, login),
    orphans: readOrphans(dir),
    held: readHeld(dir),
    brokerHealth: readBrokerHealth(dir),
    open: value === null ? [] : markOpen(config, value.open, value.legs, now.getTime()),
    history: value?.history ?? [],
    totals: value?.totals ?? EMPTY_TOTALS,
  };
}
