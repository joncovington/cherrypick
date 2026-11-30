import type { ReactNode } from "react";
import type { ArmRiskRow, CompareArm } from "@console/shared";
import { fmtCash, fmtCount, fmtFrac, fmtMoney, fmtNum } from "../../lib/format";

/**
 * The arm table's columns, declared once: header, the definition its title states, the sort key,
 * and the cell. Every figure is the bridge's (`core.compare` over `core.stats`); nothing here
 * computes a statistic or compares one to a threshold.
 *
 * **Tone comes only from a number's sign** (gross, net, the per-session means): the interval
 * endpoints, the t bound, the sign-test p and the projection are never toned, because toning them
 * by sign or size would be a significance verdict painted on by the console.
 */

/** An arm of the comparison with its risk reading beside it (`joinRisk.ts`), or none. */
export type JoinedArm = CompareArm & { risk: ArmRiskRow | null };

export interface CompareColumn {
  id: string;
  header: string;
  title: string;
  /** Sort accessor; absent = not sortable. Nulls always sink (`sortRows`). */
  sort?: (a: JoinedArm) => number | string | null;
  render: (a: JoinedArm) => ReactNode;
  /** Right-aligned figure. */
  num?: boolean;
  group?: "vs" | "risk";
  /** In the arm's expanded line, above its histogram, rather than the row.
   *  Gross, costs and net stay together in the row. */
  secondary?: boolean;
}

const signTone = (v: number | null): string | undefined => (v === null ? undefined : v >= 0 ? "pnl-pos" : "pnl-neg");

/** Signed dollars, toned by sign; a null is an em dash with no tone. */
export function SignedCash({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <span className="muted">—</span>;
  return <span className={v > 0 ? "pnl-pos" : v < 0 ? "pnl-neg" : undefined}>{fmtCash(v)}</span>;
}

/** An interval, untoned: `[-$464.49, +$11.48]`. */
export function fmtInterval(ci: [number, number] | null | undefined): string {
  return ci === null || ci === undefined ? "—" : `[${fmtCash(ci[0])}, ${fmtCash(ci[1])}]`;
}

const dash = (v: number | null | undefined, f: (n: number) => string): string =>
  v === null || v === undefined ? "—" : f(v);

export function compareColumns(costsNote: string, levelPct: string): CompareColumn[] {
  const own: CompareColumn[] = [
    {
      id: "control", secondary: true,
      header: "control",
      title: "the arm this one is paired against: control in the module, an advised book's experiment base, <prefix>:control for a <prefix>:<arm>",
      sort: (a) => a.control,
      render: (a) => (a.control === null ? <span className="muted">—</span> : a.control),
    },
    { id: "trades", header: "trades", title: "closed trades in scope", sort: (a) => a.trades, render: (a) => fmtCount(a.trades), num: true },
    { id: "sessions", secondary: true, header: "sessions", title: "sessions with at least one closed trade in scope", sort: (a) => a.sessions, render: (a) => fmtCount(a.sessions), num: true },
    {
      id: "gross",
      header: "gross",
      title: "sum of every closed trade's gross P&L in scope, whole-position dollars, before any cost",
      sort: (a) => a.gross,
      render: (a) => <SignedCash v={a.gross} />,
      num: true,
    },
    {
      id: "costs",
      header: "costs",
      title: `${costsNote} Shown as the dollars subtracted.`,
      sort: (a) => a.costs,
      render: (a) => <span className="muted">{fmtMoney(a.costs)}</span>,
      num: true,
    },
    { id: "net", header: "net", title: "gross − costs: the P&L, whole-position dollars", sort: (a) => a.net, render: (a) => <SignedCash v={a.net} />, num: true },
    {
      id: "win", secondary: true,
      header: "win rate",
      title: "share of closed trades whose net was above zero",
      sort: (a) => a.win_rate,
      render: (a) => dash(a.win_rate, (v) => `${(v * 100).toFixed(1)}%`),
      num: true,
    },
    {
      id: "dd", secondary: true,
      header: "max dd",
      title: "maximum drawdown: the largest peak-to-trough fall of the per-SESSION net equity path, in dollars (sessions, not trades)",
      sort: (a) => a.max_drawdown,
      render: (a) => <span className="muted">{fmtMoney(a.max_drawdown)}</span>,
      num: true,
    },
    {
      id: "mean", secondary: true,
      header: "mean / session",
      title: `mean net per session, with its ${levelPct} session-bootstrap interval beneath`,
      sort: (a) => a.mean_session_net,
      render: (a) => (
        <>
          <SignedCash v={a.mean_session_net} />
          <div className="muted cmp-sub">{fmtInterval(a.session_net_ci)}</div>
        </>
      ),
      num: true,
    },
    {
      id: "per_entry", secondary: true,
      header: "net / entry",
      title: "net ÷ closed trades: what one entry made, so arms of different size read on one footing; beneath, entries per session",
      sort: (a) => a.net_per_entry ?? null,
      render: (a) => (
        <>
          <SignedCash v={a.net_per_entry} />
          <div className="muted cmp-sub">{dash(a.entries_per_session, (v) => `${v.toFixed(1)} / session`)}</div>
        </>
      ),
      num: true,
    },
    {
      id: "per_risk",
      header: "net / $100 risk",
      title:
        "net per $100 of capital at risk (max loss or buying power, as the module's ledger records it per trade), over the trades that record one; — where the ledger records none, never zero. Beneath, how many trades record it when not all do",
      sort: (a) => a.net_per_100_risk ?? null,
      render: (a) => (
        <>
          <SignedCash v={a.net_per_100_risk} />
          {a.capital_known_trades !== undefined && a.capital_known_trades > 0 && a.capital_known_trades < a.trades && (
            <div className="muted cmp-sub">
              {fmtCount(a.capital_known_trades)} of {fmtCount(a.trades)} trades
            </div>
          )}
        </>
      ),
      num: true,
    },
    {
      id: "more", secondary: true,
      header: "sessions until",
      title: "further sessions until the arm's own interval would exclude zero, IF the observed mean and spread held — a projection, not a forecast; 0 when it already does",
      sort: (a) => a.sessions_to_exclude_zero,
      render: (a) => fmtCount(a.sessions_to_exclude_zero),
      num: true,
    },
    {
      id: "vs_sessions",
      header: "paired",
      title: "sessions both this arm and its control closed, inside the overlap of their windows (multi-day structures pair on the entry session)",
      sort: (a) => a.vs_control?.sessions ?? null,
      render: (a) => fmtCount(a.vs_control?.sessions ?? null),
      num: true,
      group: "vs",
    },
    {
      id: "vs_mean",
      header: "mean diff",
      title: `mean of (arm − control) net per paired session, dollars, with its ${levelPct} session-bootstrap interval beneath`,
      sort: (a) => a.vs_control?.mean_diff ?? null,
      render: (a) => (
        <>
          <SignedCash v={a.vs_control?.mean_diff} />
          <div className="muted cmp-sub">{fmtInterval(a.vs_control?.ci)}</div>
        </>
      ),
      num: true,
      group: "vs",
    },
    {
      id: "vs_per_entry", secondary: true,
      header: "diff / entry",
      title: `mean of (arm − control) net PER ENTRY per paired session, dollars, with its ${levelPct} session-bootstrap interval beneath: the dollar difference with the books' size taken out (a capped arm beside a 270-entry control reads as size in dollars)`,
      sort: (a) => a.vs_control?.per_entry?.mean_diff ?? null,
      render: (a) => (
        <>
          <SignedCash v={a.vs_control?.per_entry?.mean_diff} />
          <div className="muted cmp-sub">{fmtInterval(a.vs_control?.per_entry?.ci)}</div>
        </>
      ),
      num: true,
      group: "vs",
    },
    {
      id: "vs_per_risk", secondary: true,
      header: "diff / $100 risk",
      title: `mean of (arm − control) net per $100 of recorded capital at risk per paired session, with its ${levelPct} session-bootstrap interval beneath; — where either ledger records no capital`,
      sort: (a) => a.vs_control?.per_100_risk?.mean_diff ?? null,
      render: (a) => (
        <>
          <SignedCash v={a.vs_control?.per_100_risk?.mean_diff} />
          <div className="muted cmp-sub">{fmtInterval(a.vs_control?.per_100_risk?.ci)}</div>
        </>
      ),
      num: true,
      group: "vs",
    },
    {
      id: "vs_t",
      header: "t lower",
      title: "one-sided lower confidence bound on the mean difference (Student t, at the bridge's alpha), dollars",
      sort: (a) => a.vs_control?.t_lower ?? null,
      render: (a) => fmtCash(a.vs_control?.t_lower ?? null),
      num: true,
      group: "vs",
    },
    {
      id: "vs_p", secondary: true,
      header: "sign test",
      title: "exact two-sided binomial sign test p over the paired sessions, ties dropped; beneath, sessions the arm did better / the control did better",
      sort: (a) => a.vs_control?.sign_test_p ?? null,
      render: (a) => {
        const vs = a.vs_control;
        if (vs === null) return <span className="muted">—</span>;
        return (
          <>
            {dash(vs.sign_test_p, (p) => `p ${p.toFixed(4)}`)}
            <div className="muted cmp-sub">
              {vs.arm_better} / {vs.control_better}
              {vs.ties > 0 ? ` · ${String(vs.ties)} tied` : ""}
            </div>
          </>
        );
      },
      num: true,
      group: "vs",
    },
    {
      id: "vs_more", secondary: true,
      header: "sessions until",
      title: "further paired sessions until the difference's interval would exclude zero, IF the observed mean and spread held — a projection, not a forecast; 0 when it already does",
      sort: (a) => a.vs_control?.sessions_to_exclude_zero ?? null,
      render: (a) => fmtCount(a.vs_control?.sessions_to_exclude_zero ?? null),
      num: true,
      group: "vs",
    },
    {
      id: "vs_unpaired", secondary: true,
      header: "arm / ctl only",
      title: "sessions only the arm closed / only the control closed: counted, never filled with zero, and not in the paired figures",
      sort: (a) => (a.vs_control === null ? null : a.vs_control.arm_only_sessions + a.vs_control.control_only_sessions),
      render: (a) =>
        a.vs_control === null ? <span className="muted">—</span> : `${String(a.vs_control.arm_only_sessions)} / ${String(a.vs_control.control_only_sessions)}`,
      num: true,
      group: "vs",
    },
  ];
  return [...own, ...riskColumns()];
}


/** A positive drawdown depth, drawn as the loss it is. */
const asLoss = (v: number | null): number | null => (v === null || v === 0 ? v : -v);

const riskDash = (r: ArmRiskRow | null, f: (r: ArmRiskRow) => ReactNode): ReactNode =>
  r === null ? <span className="muted">—</span> : f(r);

/**
 * The risk columns (#994): `core.analysis`'s reading of the same arm (`joinRisk.ts`), over ITS window
 * (the arm's era where its module's breaks name one, else the suite window), not the row's scope.
 * "read from" states that window, so a net or drawdown here is never read as the row's own. Only
 * what the paired figures do not already say: no second net, sessions or drawdown column.
 */
export function riskColumns(): CompareColumn[] {
  return [
    {
      id: "risk_from",
      header: "read from",
      title: "the window core.analysis reads this arm over: its era where its module's breaks name one, else the suite window; beneath, its sessions there",
      sort: (a) => a.risk?.window?.start ?? null,
      render: (a) =>
        riskDash(a.risk, (r) => (
          <>
            <span title={r.window?.reason}>
              {r.window?.start ?? "—"}
              {r.window?.scope === "arm_era" && <span className="muted"> · era</span>}
            </span>
            <div className="muted cmp-sub">{fmtCount(r.sessions)} sessions</div>
          </>
        )),
      group: "risk",
    },
    {
      id: "risk_peak",
      header: "peak risk",
      title: "the most the arm had at risk at once, over the risk window",
      sort: (a) => a.risk?.peakRisk ?? null,
      render: (a) => riskDash(a.risk, (r) => <span className="muted">{fmtMoney(r.peakRisk)}</span>),
      num: true,
      group: "risk",
    },
    {
      id: "risk_net_peak", secondary: true,
      header: "net / largest peak",
      title: "the arm's net over the risk window, divided by its largest peak risk",
      sort: (a) => a.risk?.netOverLargestPeak ?? null,
      render: (a) => riskDash(a.risk, (r) => <span className={signTone(r.netOverLargestPeak)}>{fmtFrac(r.netOverLargestPeak, 1)}</span>),
      num: true,
      group: "risk",
    },
    {
      id: "risk_dd_peak", secondary: true,
      header: "drawdown / peak",
      title: "the risk window's maximum drawdown over the arm's largest peak risk; beneath, that drawdown",
      sort: (a) => a.risk?.drawdownOverPeak ?? null,
      render: (a) =>
        riskDash(a.risk, (r) => (
          <>
            {fmtFrac(r.drawdownOverPeak, 1)}
            <div className="muted cmp-sub">{fmtMoney(asLoss(r.maxDrawdown))}</div>
          </>
        )),
      num: true,
      group: "risk",
    },
    {
      id: "risk_blocks", secondary: true,
      header: "blocks 95th",
      title: "the 95th-percentile drawdown with the risk window's sessions reordered in blocks of five; a dash under 20 sessions",
      sort: (a) => a.risk?.stressBlocks ?? null,
      render: (a) => riskDash(a.risk, (r) => <span title={r.stressWithheld ?? undefined}>{fmtMoney(asLoss(r.stressBlocks))}</span>),
      num: true,
      group: "risk",
    },
    {
      id: "risk_top10", secondary: true,
      header: "without top 10%",
      title: "the risk window's net without its best tenth of trades; 'sign flips' when that turns its sign",
      sort: (a) => a.risk?.withoutTop10 ?? null,
      render: (a) =>
        riskDash(a.risk, (r) => (
          <>
            <SignedCash v={r.withoutTop10} />
            {r.top10SignFlips && <div className="muted cmp-sub">sign flips</div>}
          </>
        )),
      num: true,
      group: "risk",
    },
    {
      id: "risk_run", secondary: true,
      header: "run",
      title: "the current run of winning or losing sessions",
      render: (a) =>
        riskDash(a.risk, (r) =>
          r.currentRun === null ? "—" : `${String(r.currentRun.length)} ${r.currentRun.kind === "win" ? "up" : "down"}`,
        ),
      group: "risk",
    },
    {
      id: "risk_breakeven", secondary: true,
      header: "slippage breakeven",
      title: "the multiple of the modelled slippage at which the risk window's net reaches zero; a dash where it is not positive",
      sort: (a) => a.risk?.breakevenMultiple ?? null,
      render: (a) => riskDash(a.risk, (r) => (r.breakevenMultiple === null ? "—" : `${fmtNum(r.breakevenMultiple, 1)}×`)),
      num: true,
      group: "risk",
    },
  ];
}
