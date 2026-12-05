import type { AttributionMoney } from "@console/shared";
import { FACTORS, asCost, fmtCashGrouped, perTrade, toneOf } from "../../lib/attribution";

/**
 * One trade's money, or an arm's, laid out top to bottom so every row adds up: the five factors and the
 * residual make the marked path; marked plus what sits off the path is gross; gross less fees less
 * settlement is net. Slippage is already inside gross, so it is a note and never a row that is
 * subtracted. A settlement the ledger does not record reads `n/r`, never $0.00. With `trades` the arm's
 * totals get a per-trade column. A cost is shown as the signed cash flow it is (-$8.33).
 */
export function Ladder({
  money,
  trades,
  settlementNotRecorded = 0,
}: {
  money: AttributionMoney;
  /** The number of trades the figures sum over: adds the per-trade column. */
  trades?: number;
  settlementNotRecorded?: number;
}) {
  const reach = Math.max(...FACTORS.map((f) => Math.abs(money[f.key])), 0) || 1;
  const perColumn = trades !== undefined;
  const cell = (v: number | null) => (
    <>
      <span className={`ga-v num ${toneOf(v)}`}>{fmtCashGrouped(v)}</span>
      {perColumn && <span className={`ga-v ga-v-per num ${toneOf(perTrade(v, trades))}`}>{fmtCashGrouped(perTrade(v, trades))}</span>}
    </>
  );
  const plain = (label: string, v: number | null, opts: { sub?: boolean; note?: string; className?: string } = {}) => (
    <div className={`ga-row ${opts.sub === true ? "ga-sub" : ""} ${opts.className ?? ""}`} key={label}>
      <span className="ga-lbl">
        {label}
        {opts.note !== undefined && <small>{opts.note}</small>}
      </span>
      <span className="ga-bar" />
      {cell(v)}
    </div>
  );
  const allUnrecorded = money.settlement === null || (trades !== undefined && trades > 0 && settlementNotRecorded >= trades);
  const settlementNote = allUnrecorded
    ? "not recorded: it is inside fees"
    : settlementNotRecorded > 0
      ? `recorded on ${String((trades ?? 0) - settlementNotRecorded)} of ${String(trades ?? 0)} trades; the rest is inside fees`
      : undefined;
  return (
    <div className={perColumn ? "ga-ladder" : "ga-ladder ga-single"} role="table" aria-label="where the money came from, top to bottom">
      <div className="ga-row ga-head" role="row">
        <span>marked path, at mid</span>
        <span />
        <span>{perColumn ? "total" : "this trade"}</span>
        {perColumn && <span>per trade</span>}
      </div>
      {FACTORS.map((f) => {
        const v = money[f.key];
        const width = (50 * Math.abs(v)) / reach;
        return (
          <div className="ga-row" key={f.key} role="row">
            <span className="ga-lbl">
              {f.label}
              <small>{f.note}</small>
            </span>
            <span className="ga-bar" aria-hidden="true">
              {v !== 0 && <i className={v > 0 ? "ga-pos" : "ga-neg"} style={{ width: `${width.toFixed(1)}%`, background: f.colour }} />}
            </span>
            {cell(v)}
          </div>
        );
      })}
      {plain("marked path", money.marked, { sub: true })}
      {plain("off the path", money.unmarked, { note: "fills against the mid, a stop's fill, settlement, anything after the last quote" })}
      {plain("gross", money.gross, { sub: true })}
      {money.slippageInGross !== null &&
        plain("of which slippage", asCost(money.slippageInGross), {
          className: "ga-measure",
          note: "conceded in the fills, already inside gross: a measure, not subtracted again",
        })}
      {plain("fees", asCost(money.fees))}
      <div className="ga-row" key="settlement">
        <span className="ga-lbl">
          settlement
          {settlementNote !== undefined && <small>{settlementNote}</small>}
        </span>
        <span className="ga-bar" />
        {cell(allUnrecorded ? null : asCost(money.settlement))}
      </div>
      {plain("net", money.net, { sub: true })}
    </div>
  );
}
