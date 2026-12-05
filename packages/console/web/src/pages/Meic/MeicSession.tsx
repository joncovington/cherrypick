import { feeDragPct, meicSetApartGroup, type TradingMode } from "@console/shared";
import { useAttempts } from "../../components/Attempts";
import { StatTile } from "../../components/grid/GridCard";
import { useMeic } from "../../lib/api";
import { fmtMoney } from "../../lib/format";
import type { MeicScope } from "./MeicTables";

/**
 * The attempt rows the evaluations tile adds up: the picked arm's alone, or with none picked the arms'
 * alone, never control or the advised arms (#1738), whose hundreds of evaluations a session would be
 * most of the count. The shared attempts read narrows to a picked arm itself; with none picked it
 * holds every arm (its other readers draw one block per arm), so the pooled tile leaves them out here.
 */
export function pooledAttemptRows<T extends { arm: string }>(rows: T[], profile: string | null): T[] {
  return rows.filter((r) => (profile !== null ? r.arm === profile : meicSetApartGroup(r.arm) === null));
}

/**
 * MEIC's session tab: one session, the one the header's day select resolves to — the same rule
 * flies' session tab follows, and the same session every other card on the frame is showing.
 *
 * It used to open on calendar periods (today / week / month / all). After midnight "today" was an
 * empty day while the forest and the attempts beside it still showed yesterday, so the page named
 * two different days at once; the periods now sit on `sessions`, beside the daily summaries they
 * are. Every number here comes off the trade query's own totals (`view: history`), so the tiles and
 * the history table cannot disagree. Tones are signs, never verdicts: no threshold is applied to
 * fee drag.
 */
export function MeicSession({ mode, scope }: { mode: TradingMode; scope: MeicScope }) {
  const closed = useMeic(mode, { ...scope, view: "history", outcome: "all", reason: null, search: "", limit: 1, offset: 0 });
  const held = useMeic(mode, { ...scope, view: "positions", outcome: "all", reason: null, search: "", limit: 1, offset: 0 });
  const attempts = useAttempts("meic", mode, scope.day, { arm: scope.profile, symbol: scope.symbol, era: scope.era });

  const t = closed.data?.totals;
  const entered = held.data?.trades.total;
  const open = entered !== undefined && t !== undefined ? entered - t.trades : undefined;
  // Every cost the ledger charged (gross − net holds whether or not settlement was split out), and
  // fee drag as the suite defines it: trading fees alone ÷ premium collected.
  // A trade that never recorded its fees leaves both n/r (`net` null), never gross less $0.
  const costs = t !== undefined && t.net !== null ? t.gross - t.net : undefined;
  const feesNr = t !== undefined && t.net === null ? `fees not recorded on ${t.trades - t.feesTrades} of ${t.trades} trades` : null;
  const dragPct = t !== undefined ? feeDragPct(t.fees, t.credit) : null;

  const armRows = pooledAttemptRows(attempts.data?.arms ?? [], scope.profile);
  const tries = armRows.reduce((n, r) => n + r.attempts, 0);
  const refusals = new Map<string, number>();
  for (const r of armRows) {
    for (const [reason, n] of Object.entries(r.refusals)) refusals.set(reason, (refusals.get(reason) ?? 0) + n);
  }
  const refusalRows = [...refusals.entries()].sort((x, y) => y[1] - x[1]);
  const refusedTotal = refusalRows.reduce((n, [, c]) => n + c, 0);

  return (
    <div className="grid-12">
      <StatTile
        label="net on this session"
        value={t !== undefined ? (t.net === null ? "n/r" : fmtMoney(t.net)) : null}
        tone={t === undefined || t.net === null ? "dim" : t.net >= 0 ? "pos" : "neg"}
        to="/meic/history"
        toLabel="the closed trades behind this net"
        foot={
          t === undefined
            ? "—"
            : feesNr !== null
              ? `${feesNr} · net ${fmtMoney(t.netRecorded)} over the other ${t.feesTrades} · gross ${fmtMoney(t.gross)}`
              : `after fees and settlement · gross ${fmtMoney(t.gross)}`
        }
      />
      <StatTile
        label="positions"
        value={entered !== undefined ? String(entered) : null}
        to="/meic/positions"
        toLabel="every position this session held"
        foot={
          t === undefined || entered === undefined
            ? "—"
            : `${String(t.trades)} closed${open !== undefined && open > 0 ? ` · ${String(open)} still open` : ""}`
        }
      />
      <StatTile
        label="costs"
        value={costs !== undefined ? fmtMoney(costs) : t !== undefined ? "n/r" : null}
        tone="dim"
        to="/meic/exits"
        toLabel="fee drag across the era"
        title="trading fees plus settlement, over this session's closed trades"
        foot={
          t === undefined
            ? "—"
            : `fees ${t.fees === null ? `n/r (${fmtMoney(t.feesRecorded)} on ${t.feesTrades} of ${t.trades})` : fmtMoney(t.fees)} · settlement ${t.settlementFees === null ? "n/r" : fmtMoney(t.settlementFees)}${dragPct !== null ? ` · fee drag ${dragPct.toFixed(1)}%` : ""}`
        }
      />
      <StatTile
        label="evaluations"
        value={armRows.length === 0 ? null : tries.toLocaleString()}
        to="/meic/attempts"
        toLabel="every attempt on this session"
        foot={
          armRows.length === 0
            ? "no attempts recorded on this session"
            : `over ${String(armRows.length)} arms · ${refusedTotal.toLocaleString()} refused`
        }
      />
    </div>
  );
}
