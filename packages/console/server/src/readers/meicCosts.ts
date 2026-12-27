/**
 * MEIC's costs tab: what one scope's condors collected and paid, by arm and by kind, beside the other
 * ledger's, and the sessions each arm got into. The rows are the performance tab's own
 * (`meicRecord.rowsKept`), so the two pages cannot read a filter differently.
 */
import {
  meicSetApartGroup,
  type MeicCostRecord,
  type MeicCostSplit,
  type MeicCostSplitKey,
  type MeicCostSum,
  type MeicEntrySessions,
  type TradingMode,
} from "@console/shared";
import type { ConsoleConfig } from "../config.js";
import { retiredSince, standingsFor } from "./armStatus.js";
import { hasColumn, hasTable, memoReadOnlyDb, str, type DatabaseHandle } from "./db.js";
import { CURRENT_ERA, MEIC_ENDINGS, type MeicScopeFilter } from "./meic.js";
import { inPool, ledgerOf, picked, rowsKept, type CondorRow } from "./meicRecord.js";
import { MIN_CONDORS } from "./meicReport.js";

const round2 = (v: number) => Math.round(v * 100) / 100;
const total = (vs: readonly number[]) => round2(vs.reduce((t, v) => t + v, 0));
/** Null while one is not recorded: a sum over the rest would read as the whole. */
const whole = (vs: ReadonlyArray<number | null>) => (vs.some((v) => v === null) ? null : total(vs as number[]));

function groupBy<T>(rows: readonly T[], of: (r: T) => string): Map<string, T[]> {
  const by = new Map<string, T[]>();
  for (const r of rows) {
    const list = by.get(of(r));
    if (list === undefined) by.set(of(r), [r]);
    else list.push(r);
  }
  return by;
}

/** The recorded total holds the settlement, so it is taken out once; without a split it stays in. */
const trading = (r: CondorRow) => (r.fees === null ? null : r.fees - (r.settlement ?? 0));

export function costsOf(rows: readonly CondorRow[]): MeicCostSum {
  const split = rows.flatMap((r) => (r.settlement === null ? [] : [r.settlement]));
  const costed = rows.filter((r) => r.entry !== null && r.fees !== null && r.slippage !== null);
  return {
    condors: rows.length,
    sessions: new Set(rows.map((r) => r.day)).size,
    credit: whole(rows.map((r) => r.entry)),
    gross: total(rows.map((r) => r.gross)),
    fees: whole(rows.map(trading)),
    settlement: split.length === 0 && rows.length > 0 ? null : total(split),
    unsplit: rows.length - split.length,
    net: whole(rows.map((r) => r.net)),
    costed:
      costed.length === 0
        ? null
        : {
            condors: costed.length,
            credit: total(costed.map((r) => r.entry!)),
            gross: total(costed.map((r) => r.gross)),
            fees: total(costed.map((r) => trading(r)!)),
            settlement: total(costed.map((r) => r.settlement ?? 0)),
            slippage: total(costed.map((r) => r.slippage!)),
          },
  };
}

const NONE = "none";
/** Upper edges in dollars; a credit on an edge is in the group above it. */
const CREDIT_EDGES = [50, 100, 150, 200];
const creditGroup = (v: number | null) => (v === null ? NONE : String(CREDIT_EDGES.find((e) => v < e) ?? "over"));

const RULES: Array<{ key: MeicCostSplitKey; of: (r: CondorRow) => string; order?: readonly string[] }> = [
  { key: "credit", of: (r) => creditGroup(r.entry), order: [...CREDIT_EDGES.map(String), "over"] },
  { key: "ending", of: (r) => r.ending ?? NONE, order: MEIC_ENDINGS },
  { key: "symbol", of: (r) => (r.symbol === "" ? NONE : r.symbol) },
  { key: "width", of: (r) => (r.width === null ? NONE : String(r.width)) },
  { key: "entry", of: (r) => (r.hour === null ? NONE : String(r.hour)) },
];

function splitCosts(rows: readonly CondorRow[], { key, of, order }: (typeof RULES)[number]): MeicCostSplit {
  const by = groupBy(rows, of);
  const place = (k: string) => (k === NONE ? Number.POSITIVE_INFINITY : (order?.indexOf(k) ?? 0));
  return {
    key,
    groups: [...by]
      .sort(([a], [b]) => place(a) - place(b) || a.localeCompare(b, "en", { numeric: true }))
      .map(([k, some]) => ({ key: k, ...costsOf(some) })),
  };
}

/** The live arm opens from 2:00, and SPX is what it trades. */
const COMPARE = { symbol: "SPX", fromHour: 14 };

/** The days an era spans: from its first condor to the next era's first. The attempts carry no era. */
function eraDays(db: DatabaseHandle, era: string): { from: string; until: string | null } | null {
  if (era === "ALL" || !hasColumn(db, "ic_trades", "era")) return { from: "", until: null };
  const first = db
    .prepare<[], { era: string; day: string }>(
      "SELECT era, MIN(trade_date) AS day FROM ic_trades WHERE pnl IS NOT NULL AND era IS NOT NULL GROUP BY era ORDER BY day",
    )
    .all();
  const at = first.findIndex((e) => e.era === era);
  return at < 0 ? null : { from: first[at]!.day, until: first[at + 1]?.day ?? null };
}

function entriesOf(db: DatabaseHandle, scope: MeicScopeFilter): Array<Omit<MeicEntrySessions, "retired">> {
  const days = hasTable(db, "entry_attempts") ? eraDays(db, scope.era ?? CURRENT_ERA) : null;
  if (days === null) return [];
  // `outcome` beside MAX(id) is the last check's, as SQLite documents for a bare column.
  const rows = db
    .prepare<Record<string, string | null>, Record<string, unknown>>(
      `SELECT arm, outcome, MAX(id) AS last_id, SUM(outcome = 'filled') AS fills FROM entry_attempts
        WHERE trade_date >= @from AND (@until IS NULL OR trade_date < @until)
          AND (@symbol IS NULL OR symbol = @symbol) AND (@arm IS NULL OR arm = @arm)
        GROUP BY arm, trade_date`,
    )
    .all({ ...days, symbol: scope.symbol, arm: scope.profile });
  return [...groupBy(rows, (r) => str(r["arm"]) ?? "not recorded")].map(([arm, some]) => {
    const refused = groupBy(
      some.filter((r) => Number(r["fills"]) === 0),
      (r) => str(r["outcome"]) ?? "unknown",
    );
    return {
      arm,
      group: meicSetApartGroup(arm),
      sessions: some.length,
      entered: some.filter((r) => Number(r["fills"]) > 0).length,
      refusals: [...refused]
        .map(([outcome, of]) => ({ outcome, sessions: of.length }))
        .sort((a, b) => b.sessions - a.sessions || a.outcome.localeCompare(b.outcome)),
    };
  });
}

/** The arm with the most condors: live is read one arm at a time, never pooled. */
function busiest(rows: CondorRow[]): { arm: string | null; rows: CondorRow[] } {
  const [top] = [...groupBy(rows, (r) => r.arm)].sort(([a, x], [b, y]) => y.length - x.length || a.localeCompare(b));
  return top === undefined ? { arm: null, rows: [] } : { arm: top[0], rows: top[1] };
}

/** Both ledgers over one symbol and hour. The page's own side obeys the arm picked. */
function compareOf(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): MeicCostRecord["compare"] {
  const symbol = scope.symbol ?? COMPARE.symbol;
  const like = (m: TradingMode) => rowsKept(config, m, { ...scope, symbol }).filter((r) => r.hour !== null && r.hour >= COMPARE.fromHour);
  const live =
    mode === "live" && scope.profile !== null ? { arm: scope.profile, rows: picked(like("live"), scope) } : busiest(like("live"));
  const paper = mode === "live" ? like("paper").filter(inPool) : picked(like("paper"), scope);
  return {
    symbol,
    fromHour: COMPARE.fromHour,
    paper: costsOf(paper),
    live: costsOf(live.rows),
    liveArm: live.rows.length === 0 ? null : live.arm,
    needed: MIN_CONDORS,
  };
}

type Unstood<T> = Array<Omit<T, "retired">>;
interface Read {
  arms: Unstood<MeicCostRecord["arms"][number]>;
  pooled: number;
  own: MeicCostSum;
  splits: MeicCostSplit[];
  entries: Unstood<MeicEntrySessions>;
}

export async function readMeicCostRecord(config: ConsoleConfig, mode: TradingMode, scope: MeicScopeFilter): Promise<MeicCostRecord> {
  const dbPath = ledgerOf(config, mode);
  const key = `meic-costs:${dbPath}:${JSON.stringify([scope.symbol, scope.profile, scope.era])}`;
  const empty: Read = { arms: [], pooled: 0, own: costsOf([]), splits: [], entries: [] };
  const read = memoReadOnlyDb<Read>(dbPath, key, empty, (db) => {
    const all = rowsKept(config, mode, scope);
    const own = picked(all, scope);
    // Live is read one arm at a time and never set beside another.
    const listed = mode === "live" ? own : all;
    return {
      arms: [...groupBy(listed, (r) => r.arm)].map(([arm, rows]) => ({ arm, group: meicSetApartGroup(arm), ...costsOf(rows) })),
      pooled: listed.filter(inPool).length,
      own: costsOf(own),
      splits: own.length === 0 ? [] : RULES.map((rule) => splitCosts(own, rule)),
      entries: entriesOf(db, scope),
    };
  });
  // Outside the memo, which only the ledger moves: the config says which arms still trade.
  const names = [...new Set([...read.arms, ...read.entries].map((a) => a.arm))];
  const standing = await standingsFor(config, "meic", names, retiredSince(config, "meic"));
  const stood = <T extends { arm: string; group: unknown }>(rows: T[]) =>
    rows.map((a) => ({ ...a, retired: a.group === null && (standing.get(a.arm)?.kind ?? "trading") !== "trading" }));
  const per = (a: MeicCostSum) => (a.net === null ? Number.NEGATIVE_INFINITY : a.net / a.condors);
  return {
    ...read,
    mode,
    arms: stood(read.arms).sort((a, b) => per(b) - per(a) || a.arm.localeCompare(b.arm)),
    entries: stood(read.entries).sort((a, b) => b.entered / b.sessions - a.entered / a.sessions || a.arm.localeCompare(b.arm)),
    // Read apart: it holds the other ledger too, which can move while this one stands.
    compare: compareOf(config, mode, scope),
  };
}
