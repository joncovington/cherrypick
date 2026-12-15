import type { ArmRiskRow, ArmsRiskResult } from "@console/shared";
import { Link } from "react-router-dom";
import { SortTh, sortRows, useSort } from "../../components/DataTable";
import { riskColumns, SignedCash } from "./compareColumns";

/**
 * Every live arm's risk on one table, each over its own window: the arms tab in live mode (#994).
 * The figures each module's analysis tab shows (core.analysis), picked server-side and never
 * computed here, in the same cells as the arms table's risk columns (`riskColumns`). A live arm has
 * no control to pair with, so this is all the arms tab says of live, beside each arm's own net.
 *
 * Tone comes only from a number's sign. A drawdown is shown as the loss it is. A null is an em dash.
 */

export function RiskTable({ data, visible }: { data: ArmsRiskResult; visible: (module: string) => boolean }) {
  const sort = useSort();
  const columns = riskColumns(data.rows.filter((r) => visible(r.module)));
  const accessors: Record<string, (r: ArmRiskRow) => number | string | null> = {
    module: (r) => r.module,
    arm: (r) => r.tag,
    net: (r) => r.net,
  };
  for (const c of columns) if (c.sort !== undefined) accessors[c.id] = c.sort;
  const rows = sortRows(
    data.rows.filter((r) => visible(r.module)),
    sort,
    accessors,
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
              <SortTh label="net" k="net" sort={sort} className="num" />
              {columns.map((c) => {
                const num = c.num === true ? "num" : undefined;
                return c.sort === undefined ? (
                  <th key={c.id} title={c.title} className={num}>
                    {c.header}
                  </th>
                ) : (
                  <SortTh key={c.id} label={c.header} k={c.id} sort={sort} className={num} />
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.module}-${r.tag}`}>
                <td>
                  <Link to={`/${r.module}/analysis`}>{r.module}</Link>
                </td>
                <td className="mono">{r.tag}</td>
                <td className="num">
                  <SignedCash v={r.net} />
                </td>
                {columns.map((c) => (
                  <td key={c.id} className={c.num === true ? "num" : undefined}>
                    {c.render(r)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
