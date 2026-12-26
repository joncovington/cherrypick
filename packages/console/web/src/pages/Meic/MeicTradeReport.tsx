import { useState } from "react";
import type { Nr, TradeReport, TradeReportIdea, TradeReportWithheld, TradingMode } from "@console/shared";
import { useMeicTradeReport } from "../../lib/api";
import { Card, DataCard, PnlCell, fmtMoney } from "../../components/DataTable";
import { AXIS_FONT, CHART_GRID, CHART_GRID_STRONG } from "../../components/Charts";
import { niceTicks } from "../../components/chart/scales";
import { SessionCalendar } from "../../components/performance/SessionCalendar";
import { Tile } from "../../components/performance/Tile";
import { TileGrid } from "../../components/performance/TileGrid";
import { fmtCash } from "../../lib/format";
import { CardWait } from "../../components/CardWait";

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

function pct(v: Nr, digits = 0): string {
  return v === NR ? NR : v === null ? "—" : `${(v * 100).toFixed(digits)}%`;
}

function ratio(v: Nr): string {
  return v === NR ? NR : v === null ? "—" : v.toFixed(2);
}

function isWithheld(s: unknown): s is TradeReportWithheld {
  return typeof s === "object" && s !== null && (s as { withheld?: unknown }).withheld === true;
}

/** The running net, a point a trade in close order, its outliers labelled on the line. */
export function TradeLine({ points }: { points: TradeReport["cumulative"]["points"] }) {
  if (points.length < 2) return <p className="muted">not enough trades yet</p>;
  const width = 1150;
  const height = 280;
  const m = { l: 62, r: 12, t: 50, b: 50 };
  const ys = points.map((p) => p.running);
  const lo0 = Math.min(0, ...ys);
  const hi0 = Math.max(0, ...ys);
  const pad = (hi0 - lo0 || 1) * 0.1;
  const lo = lo0 - pad;
  const hi = hi0 + pad;
  const X = (i: number) => m.l + (i / (points.length - 1)) * (width - m.l - m.r);
  const Y = (v: number) => m.t + ((hi - v) / (hi - lo || 1)) * (height - m.t - m.b);
  const line = points.map((p, i) => `${X(i).toFixed(1)},${Y(p.running).toFixed(1)}`).join(" ");
  // Labels that sit close along the line are stepped apart, so a cluster of losses stays readable.
  const labelled = points.map((p, i) => ({ p, i })).filter(({ p }) => p.label);
  const step = new Map<number, number>();
  labelled.forEach(({ i }, k) => {
    const prev = labelled[k - 1];
    const near = prev !== undefined && X(i) - X(prev.i) < 260;
    step.set(i, near ? (step.get(prev.i) ?? 0) + 1 : 0);
  });
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="running net by trade" className="tr-chart">
      {niceTicks(lo, hi, 4).map((v) => (
        <g key={v}>
          <line x1={m.l} y1={Y(v)} x2={width - m.r} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
          <text x={4} y={Y(v) + 3} {...AXIS_FONT}>
            {fmtMoney(v)}
          </text>
        </g>
      ))}
      <polyline points={line} fill="none" stroke="var(--accent)" strokeWidth={1.6} />
      {points.map((p, i) =>
        p.label ? (
          <g key={`${p.label}-${i}`}>
            {(step.get(i) ?? 0) > 0 && (
              <line
                x1={X(i)}
                y1={Y(p.running)}
                x2={X(i)}
                y2={(p.net < 0 ? Y(p.running) + 6 : Y(p.running) - 6) + (p.net < 0 ? 1 : -1) * 14 * (step.get(i) ?? 0)}
                stroke={CHART_GRID_STRONG}
              />
            )}
            <circle cx={X(i)} cy={Y(p.running)} r={4} fill={p.net < 0 ? "var(--neg)" : "var(--pos)"} />
            <text
              x={X(i)}
              y={(p.net < 0 ? Y(p.running) + 16 : Y(p.running) - 8) + (p.net < 0 ? 1 : -1) * 14 * (step.get(i) ?? 0)}
              textAnchor={i > points.length * 0.8 ? "end" : i < points.length * 0.2 ? "start" : "middle"}
              {...AXIS_FONT}
              fontSize={11}
            >
              {`${p.label} ${fmtCash(p.net)}`}
            </text>
          </g>
        ) : null,
      )}
      <text x={m.l} y={height - 6} {...AXIS_FONT}>
        {points[0]?.session ?? ""}
      </text>
      <text x={width - m.r} y={height - 6} textAnchor="end" {...AXIS_FONT}>
        {`${points[points.length - 1]?.session ?? ""} · ${points.length} trades`}
      </text>
    </svg>
  );
}

/** Every trade's net, worst to best, one bar a trade. */
export function SortedBars({ trades }: { trades: TradeReport["trades_sorted"] }) {
  if (trades.length === 0) return <p className="muted">no trades yet</p>;
  const width = 1150;
  const height = 200;
  const m = { l: 62, r: 12, t: 10, b: 20 };
  const ys = trades.map((t) => t.net);
  const lo = Math.min(0, ...ys);
  const hi = Math.max(0, ...ys);
  const Y = (v: number) => m.t + ((hi - v) / (hi - lo || 1)) * (height - m.t - m.b);
  const w = (width - m.l - m.r) / trades.length;
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="every trade's net, sorted" className="tr-chart">
      {niceTicks(lo, hi, 4).map((v) => (
        <g key={v}>
          <line x1={m.l} y1={Y(v)} x2={width - m.r} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
          <text x={4} y={Y(v) + 3} {...AXIS_FONT}>
            {fmtMoney(v)}
          </text>
        </g>
      ))}
      {trades.map((t, i) => (
        <rect
          key={i}
          x={m.l + i * w}
          width={Math.max(w - (w > 3 ? 1 : 0), 0.5)}
          y={Math.min(Y(t.net), Y(0))}
          height={Math.max(Math.abs(Y(t.net) - Y(0)), 0.5)}
          fill={t.net < 0 ? "var(--neg)" : "var(--pos)"}
        >
          <title>{`${t.label ?? ""} ${fmtCash(t.net)}`}</title>
        </rect>
      ))}
      <text x={m.l} y={height - 6} {...AXIS_FONT}>
        worst
      </text>
      <text x={width - m.r} y={height - 6} textAnchor="end" {...AXIS_FONT}>
        {`best · ${trades.length} trades`}
      </text>
    </svg>
  );
}

const HISTORY_PAGE = 100;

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
  const [allHistory, setAllHistory] = useState(false);
  const bands = report.bands;
  const newest = [...report.history].reverse();
  const history = allHistory ? newest : newest.slice(0, HISTORY_PAGE);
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
          <Tile label="top-3 losses' share" value={pct(h.top3_loss_share, 1)} title="the three largest losses ÷ all losses" />
          <Tile label="max drawdown" value={money(h.max_drawdown)} title="over session nets" />
          <Tile
            label={h.counterfactual_label}
            value={money(h.counterfactual_net)}
            title="every loss floored at this multiple of its entry credit"
          />
        </TileGrid>
      </Card>
      <Card title="Cumulative net P&L, by trade" className="lv-12">
        <TradeLine points={report.cumulative.points} />
        {report.cumulative.stops_before && (
          <p className="muted">stops before {report.cumulative.stops_before}: a trade there has no net (n/r)</p>
        )}
      </Card>
      <Card title="Which days made money?" className="lv-12">
        <SessionCalendar days={report.calendar} loopLog={false} />
      </Card>
      <Card title="Every trade, sorted" className="lv-12">
        <SortedBars trades={report.trades_sorted} />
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
            <div key={t.name} className="table-scroll tr-band">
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
        className="lv-12 tr-history"
        headers={["trade", "entry", "exit", "gross", "fees", "settlement", "slippage", "ended", "net"]}
        numFrom={1}
        loading={false}
        rowCount={report.history.length}
        footer={
          report.history.length > HISTORY_PAGE ? (
            <button type="button" className="link-button" onClick={() => setAllHistory((v) => !v)}>
              {allHistory ? `newest ${HISTORY_PAGE} only` : `show all ${report.history.length} (newest ${HISTORY_PAGE} shown)`}
            </button>
          ) : undefined
        }
      >
        {history.map((r, i) => (
          <tr key={`${r.label ?? ""}-${i}`}>
            <td>{r.label}</td>
            <td>{fmtCash(r.entry)}</td>
            <td>{fmtCash(r.exit)}</td>
            <td>{fmtCash(r.gross)}</td>
            <td>{r.fees === null ? NR : fmtMoney(r.fees)}</td>
            <td>{r.settlement === null ? NR : fmtMoney(r.settlement)}</td>
            <td title={r.slippage_basis === "in_gross" ? "inside the gross; shown as a measure" : undefined}>
              {r.slippage === null ? NR : fmtMoney(r.slippage)}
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
            <td>
              <PnlCell v={r.net} />
            </td>
          </tr>
        ))}
      </DataCard>
    </div>
  );
}

/** The tab: the scope the header picks (paper: the arm, else the pooled `arms`; live: the arm and
 *  symbol), chosen by the server from the mode's file. The scopes the file holds are listed above it. */
export function MeicTradeReportTab({ mode, arm, symbol }: { mode: TradingMode; arm: string | null; symbol: string | null }) {
  const q = useMeicTradeReport(mode, arm, mode === "live" ? symbol : null);
  const data = q.data;
  if (q.isLoading || data === undefined) return <CardWait shape="page" />;
  if (data.report === null) return <p className="muted">{data.reason ?? `no ${mode} trades yet`}</p>;
  const shown = data.report.scope.name;
  return (
    <>
      <p className="muted tr-scopes">
        {data.scopes.map((s) => (
          <span
            key={s.name}
            className={`chip ${s.name === shown ? "chip-ok" : ""}`}
            title={s.name === shown ? "shown: pick another in the header's arm select" : "pick it in the header's arm select"}
          >
            {s.name} · {s.trades}
          </span>
        ))}
      </p>
      <TradeReportView report={data.report} />
    </>
  );
}
