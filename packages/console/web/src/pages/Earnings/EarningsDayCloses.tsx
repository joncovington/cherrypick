import { Link } from "react-router-dom";
import { earningsArmName, type EarningsTradeRow, type ModuleSummarySlice, type TradingMode } from "@console/shared";
import { Card } from "../../components/DataTable";
import { Section } from "../../components/Section";
import { useEarningsCloses } from "../../lib/api";
import { fmtMoney, plural } from "../../lib/format";
import { etClock } from "../../lib/etTime";
import { CardWait } from "../../components/CardWait";

/** The rows drawn, and asked for; a longer window points to the history for the rest. */
const SHOWN = 25;

/** The arm's strategy, from its book name (`strat_test:iron_fly` reads `iron_fly`). */
const armName = (r: EarningsTradeRow) => (r.arm === null ? r.strategy : earningsArmName(r.arm).name);

const money = (v: number | null) => (v === null ? "n/r" : fmtMoney(v));
/** A cost as the signed cash flow it is: out, so negative; zero stays zero. */
const cost = (v: number | null) => (v === null ? null : v === 0 ? 0 : -Math.abs(v));
const sign = (v: number | null) => (v === null || v === 0 ? "" : v > 0 ? "pnl-pos" : "pnl-neg");

/**
 * earnings' closes in the summary's window, in place of the by-structure, by-exit and by-arm tables
 * that repeated the performance tab (#1744): each trade once, its money laid out to add up (gross,
 * fees, settlement, slippage, net). Below 560 px of card each row stacks as a card of label and figure.
 */
export function EarningsDayCloses({ mode, window, label }: { mode: TradingMode; window: ModuleSummarySlice["window"]; label: string }) {
  const q = useEarningsCloses(mode, { from: window.from, to: window.to }, SHOWN);
  const rows = q.data?.rows ?? [];
  const total = q.data?.total ?? 0;
  return (
    <Section
      concept="dir"
      tag="the closes"
      question={window.label === "day" ? `What closed on ${label}?` : `What closed in this ${label}?`}
    >
      <Card
        title={`closed · ${plural(total, "trade")} · strategy arms`}
        className="lv-12 tbl-stack-host"
        collapseKey="earnings-day-closes"
        controls={
          total > rows.length ? (
            <Link to="/earnings/history" className="pf-more">
              more ({total - rows.length}) <span aria-hidden="true">›</span>
            </Link>
          ) : undefined
        }
      >
        {q.isLoading ? (
          <CardWait shape="table" />
        ) : rows.length === 0 ? (
          <p className="muted">nothing a strategy arm closed in this window</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table tbl-stack">
              <thead>
                <tr>
                  <th>name · arm</th>
                  <th>exit</th>
                  <th className="num">gross</th>
                  <th className="num">fees</th>
                  <th className="num">settlement</th>
                  <th className="num">slippage</th>
                  <th className="num">net</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.orderId}>
                    <td>
                      {r.symbol} <span className="muted">· {armName(r)}</span>
                    </td>
                    <td data-l="exit">
                      {(r.exitReason ?? "n/r").replaceAll("_", " ")}
                      {r.closedAt !== null && <span className="muted"> · {etClock(r.closedAt)}</span>}
                    </td>
                    <td data-l="gross" className={`num ${sign(r.gross)}`}>
                      {money(r.gross)}
                    </td>
                    <td data-l="fees" className="num pnl-neg">
                      {money(cost(r.fees))}
                    </td>
                    <td data-l="settlement" className="num pnl-neg">
                      {money(cost(r.settlementFees))}
                    </td>
                    <td data-l="slippage" className="num pnl-neg">
                      {money(cost(r.slippage))}
                    </td>
                    <td data-l="net" className={`num ${sign(r.net)}`} style={{ fontWeight: "var(--fw-strong)" }}>
                      {money(r.net)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted" style={{ fontSize: 12, margin: 0 }}>
          By structure, by exit and by arm across the era are on <Link to="/earnings/performance">performance</Link>; they are not repeated
          here.
        </p>
      </Card>
    </Section>
  );
}
