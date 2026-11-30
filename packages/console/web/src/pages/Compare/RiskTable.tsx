import type { ArmRiskRow, ArmsRiskResult } from "@console/shared";
import { Link } from "react-router-dom";
import { SortTh, sortRows, useSort } from "../../components/DataTable";
import { fmtMoney, fmtNum, fmtFrac } from "../../lib/format";

/**
 * Every live arm's risk on one table, each over its own window: the arms tab in live mode (#994).
 * The figures each module's analysis tab shows (core.analysis), picked server-side and never
 * computed here. A live arm has no control to pair with, so this is all the arms tab says of live;
 * in paper the same figures are the arms table's risk columns (`compareColumns.riskColumns`).
 *
 * Tone comes only from a number's sign. A drawdown is shown as the loss it is. A null is an em dash.
 */

function tone(v: number | null): string | undefined {
  return v === null ? undefined : v >= 0 ? "pnl-pos" : "pnl-neg";
}

/** A positive drawdown depth, drawn as the loss. */
function loss(v: number | null): number | null {
  return v === null || v === 0 ? v : -v;
}

function run(r: ArmRiskRow): string {
  return r.currentRun === null ? "—" : `${String(r.currentRun.length)} ${r.currentRun.kind === "win" ? "up" : "down"}`;
}

export function RiskTable({ data, visible }: { data: ArmsRiskResult; visible: (module: string) => boolean }) {
  const sort = useSort();
  const rows = sortRows(
    data.rows.filter((r) => visible(r.module)),
    sort,
    {
      module: (r) => r.module,
      arm: (r) => r.tag,
      from: (r) => r.window?.start ?? "",
      sessions: (r) => r.sessions,
      net: (r) => r.net,
      peak: (r) => r.peakRisk,
      netPeak: (r) => r.netOverLargestPeak,
      dd: (r) => r.maxDrawdown,
      ddPeak: (r) => r.drawdownOverPeak,
      stress: (r) => r.stressBlocks,
      top10: (r) => r.withoutTop10,
      breakeven: (r) => r.breakevenMultiple,
    },
  );
  const failures = data.failures.filter((f) => visible(f.module));
  return (
    <>
      {failures.map((f) => (
        <p key={f.module} className="muted" style={{ fontSize: 12 }}>
          <span className="chip chip-warn" style={{ marginRight: 6 }}>
            {f.module}
          </span>
          could not be read — {f.error}
        </p>
      ))}
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <SortTh label="module" k="module" sort={sort} />
              <SortTh label="arm" k="arm" sort={sort} />
              <SortTh label="read from" k="from" sort={sort} />
              <SortTh label="sessions" k="sessions" sort={sort} />
              <SortTh label="net" k="net" sort={sort} />
              <SortTh label="peak risk" k="peak" sort={sort} />
              <SortTh label="net / largest peak" k="netPeak" sort={sort} />
              <SortTh label="max drawdown" k="dd" sort={sort} />
              <SortTh label="drawdown / peak" k="ddPeak" sort={sort} />
              <SortTh label="blocks 95th" k="stress" sort={sort} />
              <SortTh label="without top 10%" k="top10" sort={sort} />
              <th>run</th>
              <SortTh label="slippage breakeven" k="breakeven" sort={sort} />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.module}-${r.tag}`}>
                <td>
                  <Link to={`/${r.module}/analysis`}>{r.module}</Link>
                </td>
                <td className="mono">{r.tag}</td>
                <td title={r.window?.reason}>
                  {r.window?.start ?? "—"}
                  {r.window?.scope === "arm_era" && <span className="muted"> · era</span>}
                </td>
                <td>{String(r.sessions)}</td>
                <td className={tone(r.net)}>{fmtMoney(r.net)}</td>
                <td>{fmtMoney(r.peakRisk)}</td>
                <td className={tone(r.netOverLargestPeak)}>{fmtFrac(r.netOverLargestPeak, 1)}</td>
                <td className={r.maxDrawdown ? "pnl-neg" : undefined}>{fmtMoney(loss(r.maxDrawdown))}</td>
                <td>{fmtFrac(r.drawdownOverPeak, 1)}</td>
                <td title={r.stressWithheld ?? undefined}>{fmtMoney(loss(r.stressBlocks))}</td>
                <td className={tone(r.withoutTop10)}>
                  {fmtMoney(r.withoutTop10)}
                  {r.top10SignFlips && <div className="muted cmp-sub">sign flips</div>}
                </td>
                <td>{run(r)}</td>
                <td>{r.breakevenMultiple === null ? "—" : `${fmtNum(r.breakevenMultiple, 1)}×`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
