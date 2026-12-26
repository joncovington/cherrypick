import { Card, PnlCell } from "../../components/DataTable";
import { WarnChip } from "../../components/WarnChip";
import { fmtCount, fmtPct } from "../../lib/format";
import { foldThinBuckets, powerNote } from "../../lib/power";
import { CardWait } from "../../components/CardWait";

export interface BreakdownRow {
  bucket: string;
  trades: number;
  sessions: number;
  winPct: number | null;
  avgNet: number | null;
}

/** One way of cutting the scope's trades: its card title, its bucket column's head, its buckets. */
export interface BreakdownCut {
  title: string;
  head: string;
  rows: BreakdownRow[] | undefined;
}

/** One cut's buckets: trades, win rate, average net per trade, and the sessions they rest on (last,
 *  so a narrow page that scrolls the table keeps the figures in view). */
export function BucketTable({ rows, head }: { rows: BreakdownRow[]; head: string }) {
  return (
    <div className="table-scroll">
      <table className="data-table data-table-labelled num-from-1">
        <thead>
          <tr>
            <th>{head}</th>
            <th>trades</th>
            <th>win %</th>
            <th>avg net</th>
            <th>sessions</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            // A trailing "*" marks a bucket outside the regular session, drawn as a marker so one
            // long label cannot widen the whole column.
            const off = r.bucket.endsWith(" *");
            return (
              <tr key={r.bucket}>
                <td>
                  {off ? r.bucket.slice(0, -2) : r.bucket}
                  {off && (
                    <>
                      {" "}
                      <WarnChip label="*" title="Off-session">
                        Outside 09:00–16:00 ET: paper replay or practice, not a session entry.
                      </WarnChip>
                    </>
                  )}
                </td>
                <td>{fmtCount(r.trades)}</td>
                {/* A bucket with trades and no figure has a condor without fees: n/r, not "nothing". */}
                <td>{r.trades > 0 && r.winPct === null ? <span className="muted">n/r</span> : fmtPct(r.winPct)}</td>
                <td>{r.avgNet !== null ? <PnlCell v={r.avgNet} /> : r.trades > 0 ? <span className="muted">n/r</span> : "—"}</td>
                <td className="muted">{fmtCount(r.sessions)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const thinLine = (thin: BreakdownRow[]) =>
  `too few to read: ${thin.map((r) => `${r.bucket} (${fmtCount(r.trades)} trades over ${fmtCount(r.sessions)} sessions)`).join(", ")}`;

/**
 * Every cut of one scope's trades in a single card: the picked arm's, or with none picked the arms'. A cut with buckets to compare is a table; a
 * bucket too small to read beside the others (`foldThinBuckets`) is named in a line under it; a cut
 * left with nothing to compare (`powerNote`) is one line at the foot, and a cut with no trades is
 * not drawn.
 */
export function BreakdownsPanel({ arm, cuts, loading }: { arm: string | null; cuts: BreakdownCut[]; loading: boolean }) {
  const read = cuts.flatMap((c) => {
    if (c.rows === undefined || c.rows.length === 0) return [];
    const { kept, thin } = foldThinBuckets(c.rows);
    return [{ ...c, kept, thin, note: powerNote(kept) }];
  });
  const tables = read.filter((c) => c.note === null);
  const folded = read.filter((c) => c.note !== null);
  return (
    <Card title={`Breakdowns · ${arm ?? "the arms"}`} collapseKey="meic-breakdowns" className="lv-12">
      {loading ? (
        <CardWait shape="table" />
      ) : read.length === 0 ? (
        <p className="muted">no closed trades in this scope</p>
      ) : (
        <>
          <div className="bk-grid">
            {tables.map((c) => (
              <div key={c.title} className="bk-cut">
                <h4 className="bk-title">{c.title}</h4>
                <BucketTable rows={c.kept} head={c.head} />
                {c.thin.length > 0 && <p className="muted bk-note">{thinLine(c.thin)}</p>}
              </div>
            ))}
          </div>
          {folded.map((c) => (
            <p key={c.title} className="muted bk-note">
              <b>{c.title}</b> · {c.note}
              {c.thin.length > 0 && ` Also ${thinLine(c.thin)}.`}
            </p>
          ))}
        </>
      )}
    </Card>
  );
}
