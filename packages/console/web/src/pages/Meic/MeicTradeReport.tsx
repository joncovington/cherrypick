import { useState } from "react";
import type { Nr, TradeReport, TradeReportIdea, TradeReportPayload, TradeReportWithheld, TradingMode } from "@console/shared";
import { useMeicTradeReport } from "../../lib/api";
import { Card, DataCard, PnlCell, fmtMoney } from "../../components/DataTable";
import { BarChart, LineChart } from "../../components/Charts";
import { SessionCalendar } from "../../components/performance/SessionCalendar";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { fmtCash } from "../../lib/format";

/**
 * MEIC's trade-analysis report: the nightly `trade_report-<mode>.json` (`cherrypick.core.tradereport`),
 * one report a scope, shown section by section as the writer laid it out. Paper and live are two files
 * and never meet here: the tab follows the header's Paper/Live toggle. Nothing is computed on this page;
 * a figure the writer could not compute reads n/r.
 */

const NR = "n/r";

function money(v: Nr): string {
  return v === NR ? NR : fmtMoney(v);
}

function pct(v: Nr): string {
  return v === NR ? NR : v === null ? "—" : `${(v * 100).toFixed(0)}%`;
}

function ratio(v: Nr): string {
  return v === NR ? NR : v === null ? "—" : v.toFixed(2);
}

function isWithheld(s: unknown): s is TradeReportWithheld {
  return typeof s === "object" && s !== null && (s as { withheld?: unknown }).withheld === true;
}

/** The scope to open on: the picked arm (paper) or arm and symbol (live), else the first. */
export function defaultScope(data: TradeReportPayload, arm: string | null, symbol: string | null): number {
  const i = data.scopes.findIndex(
    (s) => (arm === null || s.scope.arm === arm) && (symbol === null || data.mode === "paper" || s.scope.symbol === symbol),
  );
  return i < 0 ? 0 : i;
}

function Withheld({ w }: { w: TradeReportWithheld }) {
  return (
    <p className="muted">
      <span className="chip chip-warn">withheld</span> {w.trades} of {w.needed} trades: too few to band.
    </p>
  );
}

function Ideas({ ideas }: { ideas: TradeReportIdea[] }) {
  if (ideas.length === 0) return <p className="muted">no bucket with enough trades qualifies</p>;
  return (
    <div className="table-scroll">
      <table className="data-table num-from-2">
        <thead>
          <tr>
            <th>band</th>
            <th>bucket</th>
            <th>trades</th>
            <th>avg net</th>
            <th>win rate</th>
            <th>status</th>
          </tr>
        </thead>
        <tbody>
          {ideas.map((i) => (
            <tr key={`${i.band}-${i.bucket}`}>
              <td>{i.band}</td>
              <td>{i.bucket}</td>
              <td>{i.trades}</td>
              <td>{money(i.avg_net)}</td>
              <td>{pct(i.win_rate)}</td>
              <td>
                <span
                  className={`chip ${i.status === "forward-test" ? "chip-ok" : i.status === "confounded" ? "chip-warn" : ""}`}
                  title={i.reason ?? "no decision taken on it"}
                >
                  {i.status}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TradeReportView({ report }: { report: TradeReport }) {
  const h = report.headline;
  const cum = report.cumulative.points.map((p, i) => ({ x: String(i).padStart(6, "0"), y: p.running }));
  const outliers = report.cumulative.points.filter((p) => p.label);
  const sorted = report.trades_sorted.map((t, i) => ({ x: String(i).padStart(6, "0"), y: t.net }));
  const bands = report.bands;
  const s = report.scope;
  return (
    <div className="pf-layout trade-report">
      <p className="muted">
        <span className={`chip ${s.mode === "live" ? "chip-live" : ""}`}>{s.mode}</span> <b>{s.name}</b>
        {s.era ? ` · era ${s.era}` : ""}
        {s.start ? ` · from ${s.start}` : ""}
        {s.as_of ? ` · as of ${s.as_of}` : ""}
      </p>
      <Card title="Rules" className="lv-12">
        <ul>
          {report.rules.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </Card>
      <Card title="Fill and cost model" className="lv-12" flag="optimistic">
        <ul>
          {report.fill_and_cost.text.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
        <p>
          <span className="chip chip-warn">caveat</span> {report.fill_and_cost.caveat}
        </p>
      </Card>
      {report.method && (
        <Card title="Method" className="lv-12">
          {report.method.map((m) => (
            <p key={m}>{m}</p>
          ))}
        </Card>
      )}
      <Card title="Headline" className="lv-12">
        <TileGrid count={4}>
          <Tile label="trades" value={String(h.trades)} />
          <Tile label="win rate" value={pct(h.win_rate)} />
          <Tile label="net P&L" value={money(h.net)} />
          <Tile label="avg win / avg loss" value={`${money(h.avg_win)} / ${money(h.avg_loss)}`} />
          <Tile label="profit factor" value={ratio(h.profit_factor)} />
          <Tile label="top-3 losses' share" value={pct(h.top3_loss_share)} title="the three largest losses ÷ all losses" />
          <Tile label="max drawdown" value={money(h.max_drawdown)} title="over session nets" />
          <Tile
            label={h.counterfactual_label}
            value={money(h.counterfactual_net)}
            title="every loss floored at this multiple of its entry credit"
          />
        </TileGrid>
      </Card>
      <Card title="Cumulative net P&L, by trade" className="lv-12">
        <LineChart series={[{ label: "running net", points: cum }]} />
        {outliers.length > 0 && <p className="muted">{outliers.map((p) => `${p.label ?? "?"} ${fmtCash(p.net)}`).join(" · ")}</p>}
        {report.cumulative.stops_before && (
          <p className="muted">stops before {report.cumulative.stops_before}: a trade there has no net (n/r)</p>
        )}
      </Card>
      <Card title="Which days made money?" className="lv-12">
        <SessionCalendar days={report.calendar} loopLog={false} />
      </Card>
      <Card title="Every trade, sorted" className="lv-12">
        <BarChart bars={sorted} />
      </Card>
      <Card
        title="Bands"
        className="lv-12"
        help={{
          title: "How to read it",
          body: <p>Average net and win rate per bucket. A bucket under the floor is greyed: shown, never a finding.</p>,
        }}
      >
        {isWithheld(bands) ? (
          <Withheld w={bands} />
        ) : (
          bands.tables.map((t) => (
            <div key={t.name} className="table-scroll">
              <table className="data-table num-from-1">
                <thead>
                  <tr>
                    <th>
                      {t.name}
                      {t.outcome && (
                        <span className="chip" title="known only once the trade ended: never a candidate">
                          {" "}
                          outcome
                        </span>
                      )}
                    </th>
                    <th>trades</th>
                    <th>avg net</th>
                    <th>win rate</th>
                    <th>net</th>
                  </tr>
                </thead>
                <tbody>
                  {t.rows.map((r) => (
                    <tr key={r.bucket} className={r.thin ? "muted" : undefined}>
                      <td>{r.bucket}</td>
                      <td>{r.trades}</td>
                      <td>{money(r.avg_net)}</td>
                      <td>{pct(r.win_rate)}</td>
                      <td>{money(r.net)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {t.no_value > 0 && <p className="muted">{t.no_value} trades carry no value for this band</p>}
            </div>
          ))
        )}
      </Card>
      <DataCard
        title="The largest losses"
        className="lv-12"
        headers={["trade", "net", "exit", "loss ÷ credit", ...Object.keys(report.largest_losses[0]?.bands ?? {})]}
        numFrom={1}
        loading={false}
        rowCount={report.largest_losses.length}
      >
        {report.largest_losses.map((l, i) => (
          <tr key={`${l.label ?? ""}-${i}`}>
            <td>{l.label}</td>
            <td>
              <PnlCell v={l.net} />
            </td>
            <td>{l.exit ?? "—"}</td>
            <td>{l.loss_over_credit === null ? "—" : `${l.loss_over_credit.toFixed(2)}×`}</td>
            {Object.entries(l.bands).map(([k, v]) => (
              <td key={k}>{v ?? "—"}</td>
            ))}
          </tr>
        ))}
      </DataCard>
      <Card
        title="How to avoid the largest losses"
        className="lv-12"
        help={{
          title: "How to read it",
          body: <p>Buckets with enough trades and a negative average. Each is a hypothesis to declare, not a change.</p>,
        }}
      >
        {isWithheld(report.avoid) ? <Withheld w={report.avoid} /> : <Ideas ideas={report.avoid.rows} />}
      </Card>
      <Card
        title="Improving outcomes"
        className="lv-12"
        help={{
          title: "How to read it",
          body: <p>Each band's best bucket with enough trades, above the scope's average. A hypothesis to declare, not a change.</p>,
        }}
      >
        {isWithheld(report.improve) ? <Withheld w={report.improve} /> : <Ideas ideas={report.improve.rows} />}
      </Card>
      <Card title="Sample and regime" className="lv-12">
        <p className="muted">
          {report.footnote.trades} trades over {report.footnote.sessions} sessions; {report.footnote.no_net} with no net (n/r),{" "}
          {report.footnote.fee_estimated} with an estimated fee.
        </p>
        {report.footnote.notes.map((n) => (
          <p key={n} className="muted">
            {n}
          </p>
        ))}
      </Card>
      <DataCard
        title="Trade history"
        className="lv-12"
        headers={["trade", "entry", "exit", "gross", "fees", "settlement", "slippage", "net", "ended"]}
        numFrom={1}
        loading={false}
        rowCount={report.history.length}
      >
        {report.history.map((r, i) => (
          <tr key={`${r.label ?? ""}-${i}`}>
            <td>{r.label}</td>
            <td>{fmtCash(r.entry)}</td>
            <td>{fmtCash(r.exit)}</td>
            <td>{fmtCash(r.gross)}</td>
            <td>{fmtMoney(r.fees)}</td>
            <td>{fmtMoney(r.settlement)}</td>
            <td title={r.slippage_basis === "in_gross" ? "inside the gross; shown as a measure" : undefined}>{fmtMoney(r.slippage)}</td>
            <td>
              <PnlCell v={r.net} />
            </td>
            <td>
              {r.ended ?? "—"}
              {r.fee_estimated && (
                <span className="chip chip-warn" title="fee filled from the schedule">
                  {" "}
                  est. fee
                </span>
              )}
            </td>
          </tr>
        ))}
      </DataCard>
    </div>
  );
}

export function MeicTradeReportTab({ mode, arm, symbol }: { mode: TradingMode; arm: string | null; symbol: string | null }) {
  const q = useMeicTradeReport(mode);
  const [picked, setPicked] = useState<number | null>(null);
  const data = q.data;
  if (q.isLoading || data === undefined) return <p className="muted">loading the {mode} report…</p>;
  if (data.reason !== null || data.scopes.length === 0) return <p className="muted">{data.reason ?? `no ${mode} trades yet`}</p>;
  const index = Math.min(picked ?? defaultScope(data, arm, symbol), data.scopes.length - 1);
  const report = data.scopes[index];
  if (report === undefined) return null;
  return (
    <>
      <label className="muted">
        scope{" "}
        <select value={index} onChange={(e) => setPicked(Number(e.target.value))}>
          {data.scopes.map((s, i) => (
            <option key={s.scope.name} value={i}>
              {s.scope.name} ({s.footnote.trades})
            </option>
          ))}
        </select>
      </label>
      <TradeReportView report={report} />
    </>
  );
}
