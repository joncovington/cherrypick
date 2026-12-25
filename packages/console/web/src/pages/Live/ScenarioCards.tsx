import { useState, type ReactNode } from "react";
import type { ManageIdea, ManageLadder, ManageMatrixHorizon, ManagePortfolio, ManageScenarios } from "@console/shared";
import { AXIS_FONT, CHART_GRID, CHART_GRID_STRONG, niceTicks } from "../../components/Charts";
import { Card } from "../../components/DataTable";
import { fmtCash } from "../../lib/format";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { BandChip, BandDial, asPercent } from "./PortfolioCards";
import { dayMonth } from "./TradeCard";
import { BoxButton, BoxButtons, expiryBoxId, usePortfolioBox } from "./portfolioBoxContext";
import { WarnChip } from "../../components/WarnChip";

/**
 * The book's scenarios, drawn: buying power against its VIX-scaled cap, the expiry ladder with the
 * earnings exposure, the risk graph and the risk matrix. Every number is packages/manage's
 * (`portfolio.scenarios`, `portfolio.ladder`, `bands.buying_power`); nothing here reprices or
 * decides. P&L takes its tone from its sign, as everywhere; the cap's in/out is manage's flag.
 */

/** Whole dollars, signed: `-$1,570`, `+$34`. Scenario P&L is modelled; cents would claim precision. */
function wholeCash(v: number | null): string {
  if (v === null) return "—";
  const r = Math.round(v);
  return `${r < 0 ? "-" : r > 0 ? "+" : ""}$${Math.abs(r).toLocaleString("en-US")}`;
}

function movePct(m: number): string {
  if (m === 0) return "0";
  return `${m > 0 ? "+" : "−"}${Math.abs(m * 100).toFixed(Math.abs(m * 100) < 1 ? 1 : 0)}%`;
}

/* ---------------------------------------------------------------- buying power */

export function BuyingPowerCard({ p }: { p: ManagePortfolio }) {
  const band = p.bands?.buyingPower ?? null;
  const short = (v: number) => `${Math.round(v)}`;
  return (
    <Card title="buying power" controls={band && <BandChip inside={band.inside} />}>
      {band && band.high !== null ? (
        <BandDial
          band={asPercent(band)}
          unit="% of net liq used"
          label="buying power"
          signedScale={false}
          fmt={(v) => v.toFixed(0)}
          tick={short}
        />
      ) : (
        <p className="muted">no VIX reading, so no cap to set it against</p>
      )}
      {band?.basis === "cash" ? (
        <p className="muted pf-caption">
          cash account: up to {band.high === null ? "—" : `${Math.round(band.high * 100)}%`} in use · its holds never grow when the market
          moves, so the rest is kept free to sell after a volatility spike
        </p>
      ) : (
        <p className="muted pf-caption">
          {band?.vix != null
            ? `VIX ${band.vix.toFixed(1)} allows up to ${band.high === null ? "—" : `${Math.round(band.high * 100)}%`}`
            : "VIX unknown"}{" "}
          · the cap rises with VIX, since premium is richer · less room means less to adjust with when the market moves
        </p>
      )}
    </Card>
  );
}

/* ---------------------------------------------------------------- expiry ladder */

export const LADDER_HELP: CardHelpContent = {
  title: "Reading the expiry ladder",
  body: (
    <>
      <HelpSection title="Each bar">
        <p>What the trades whose nearest short expires that day can still lose, modelled from today's marks.</p>
      </HelpSection>
      <HelpSection title="Theta under each date">
        <p>
          The theta of the legs expiring that day, so a long leg that outlasts its trade's short shows on its own date. A date with only
          such legs says "long legs only"; its downside is counted under the trade's short.
        </p>
      </HelpSection>
      <HelpSection title="Earnings">
        <p>
          Trades whose name reports before their short expires are listed under the bars by report date. The earnings chip has their share
          of theta and downside.
        </p>
      </HelpSection>
    </>
  ),
};

/** "15 Jan", with its year once the list runs past the first date's. */
function expiryDay(iso: string, firstYear: string): string {
  const year = iso.slice(0, 4);
  return year === firstYear ? dayMonth(iso) : `${dayMonth(iso)} ${year}`;
}

function count(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

/** The name in a trade's ID, `KO-261216-1`; an ID in another shape reads as it is. */
function tradeName(id: string): string {
  return id.replace(/-\d{6}-\d+$/, "");
}

/** An expiry's date: opens its trades where the tab has them, plain text elsewhere. */
function ExpiryDate({ expiration, children }: { expiration: string; children: ReactNode }) {
  const box = usePortfolioBox();
  const id = expiryBoxId(expiration);
  if (!box.has(id)) return <span>{children}</span>;
  return (
    <button type="button" className="pa-date" onClick={() => box.open(id)}>
      {children}
    </button>
  );
}

/** What each expiry can still lose, then the trades whose name reports before their short expires. */
export function LadderCard({ ladder, warnings }: { ladder: ManageLadder | null; warnings?: ReactNode }) {
  if (!ladder) return null;
  const e = ladder.earnings;
  const rows = ladder.expiries.filter((x) => x.trades.length > 0 || (x.theta ?? 0) !== 0);
  const most = Math.max(1, ...rows.map((x) => Math.abs(x.downside ?? 0)));
  const firstYear = rows[0]?.expiration.slice(0, 4) ?? "";
  const withTrades = ladder.expiries.filter((x) => x.trades.length > 0);
  const chips = (
    <>
      {warnings}
      {e.trades.length > 0 ? (
        <WarnChip label="earnings" title="Reports before the short expires">
          {count(e.trades.length, "trade")} {e.trades.length === 1 ? "reports" : "report"} before the short expires:{" "}
          {e.thetaShare === null ? "—" : `${Math.round(e.thetaShare * 100)}%`} of theta, {wholeCash(e.downside)} of downside (
          {e.trades.join(", ")}).
        </WarnChip>
      ) : null}
    </>
  );
  const hasChips = e.trades.length > 0 || (Array.isArray(warnings) ? warnings.length > 0 : Boolean(warnings));
  return (
    <Card title="What expires when" collapseKey="what expires when" help={LADDER_HELP} warnings={hasChips ? chips : undefined}>
      {rows.length === 0 ? (
        <p className="muted">no expiries</p>
      ) : (
        <>
          <div className="pa-cols" aria-hidden="true">
            <span>Expiry</span>
            <span>Downside</span>
          </div>
          <ul className="pa-bars pa-expiries">
            {rows.map((x) => {
              const own = x.trades.length > 0;
              return (
                <li
                  key={x.expiration}
                  title={
                    own
                      ? `${x.trades.join(", ")} · can still lose ${wholeCash(x.downside)}${
                          x.downsideUnknown ? ` (+${x.downsideUnknown} not modelled)` : ""
                        } · theta of the legs expiring then ${fmtCash(x.theta)}/day`
                      : `no trade's nearest short expires then: these are the later legs of trades listed under their short, whose downside is counted there · their theta ${fmtCash(x.theta)}/day`
                  }
                >
                  <span className="pa-bars-name">
                    <ExpiryDate expiration={x.expiration}>{expiryDay(x.expiration, firstYear)}</ExpiryDate>
                    <small>
                      {own ? count(x.trades.length, "trade") : "long legs only"}, theta {fmtCash(x.theta)}
                    </small>
                  </span>
                  <span className="pa-track is-loss" aria-hidden="true">
                    {own ? <span style={{ right: 0, width: `${((Math.abs(x.downside ?? 0) / most) * 100).toFixed(1)}%` }} /> : null}
                  </span>
                  <span className={`pa-bars-num ${own && x.downside !== null && Math.round(x.downside) < 0 ? "pnl-neg" : "muted"}`}>
                    {own ? wholeCash(x.downside) : "—"}
                  </span>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {e.byDate.length > 0 ? (
        <>
          <div className="pa-cols" aria-hidden="true">
            <span>Reports before its short expires</span>
            <span>Downside</span>
          </div>
          <ul className="pa-bars pa-reports">
            {e.byDate.map((d) => (
              <li key={d.date}>
                <span className="pa-bars-name">
                  {[...new Set(d.trades.map(tradeName))].join(", ")}
                  <small>
                    {expiryDay(d.date, firstYear)}, {count(d.trades.length, "trade")}
                  </small>
                </span>
                <span className={`pa-bars-num ${d.downside !== null && Math.round(d.downside) < 0 ? "pnl-neg" : "muted"}`}>
                  {wholeCash(d.downside)}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {/* Each expiry's trades as position cards, in a lightbox that steps from one expiry to the next. */}
      <BoxButtons>{withTrades[0] ? <BoxButton id={expiryBoxId(withTrades[0].expiration)}>Each expiry</BoxButton> : null}</BoxButtons>
    </Card>
  );
}

/* ---------------------------------------------------------------- risk graph */

const RG_FULL = { w: 1150, h: 260, l: 64, r: 96, t: 14, b: 26 };
// The card's copy, and the one a phone draws in its place: each a box near the width it is shown at, so
// its labels keep their size. The legend under them names the curves.
const RG_CARD = { w: 560, h: 236, l: 58, r: 14, t: 12, b: 30 };
const RG_PHONE = { w: 290, h: 220, l: 54, r: 8, t: 12, b: 28 };
const CURVE_COLOR = ["var(--text-muted)", "var(--accent-text)"];

/** Every figure the graph has to draw; none when it has fewer than two moves. */
export function curvePoints(s: ManageScenarios): number[] {
  if (s.graph.moves.length < 2) return [];
  return s.graph.curves.flatMap((c) => c.pnl.filter((v): v is number => v !== null));
}

export function RiskGraph({
  s,
  benchmark,
  spot,
  size = "full",
}: {
  s: ManageScenarios;
  benchmark: string;
  spot: number | null;
  size?: "full" | "card" | "phone";
}) {
  const RG = size === "full" ? RG_FULL : size === "card" ? RG_CARD : RG_PHONE;
  const { moves, curves } = s.graph;
  const ys = curvePoints(s);
  if (ys.length === 0) return <p className="muted">no curve to draw</p>;
  const lo0 = Math.min(0, ...ys);
  const hi0 = Math.max(0, ...ys);
  const pad = (hi0 - lo0 || 1) * 0.08;
  const lo = lo0 - pad;
  const hi = hi0 + pad;
  const x0 = moves[0]!;
  const x1 = moves[moves.length - 1]!;
  const X = (m: number) => RG.l + ((m - x0) / (x1 - x0)) * (RG.w - RG.l - RG.r);
  const Y = (v: number) => RG.t + ((hi - v) / (hi - lo)) * (RG.h - RG.t - RG.b);
  const label = (c: { horizonDays: number }) => (c.horizonDays === 0 ? "now" : `at nearest expiry (+${c.horizonDays}d)`);
  const xTicks = moves.filter((m) => (size === "phone" ? m === x0 || m === 0 || m === x1 : Math.abs(Math.round(m * 100) % 5) === 0));
  const step = moves.length > 1 ? moves[1]! - moves[0]! : 0.01;
  return (
    <svg
      viewBox={`0 0 ${RG.w} ${RG.h}`}
      role="img"
      aria-label={`${benchmark} risk graph`}
      className={size === "full" ? "pf-graph" : `pf-graph pa-graph-${size}`}
    >
      {niceTicks(lo, hi, size === "phone" ? 4 : 5).map((v) => (
        <g key={v}>
          <line x1={RG.l} y1={Y(v)} x2={RG.w - RG.r} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
          <text x={RG.l - 6} y={Y(v) + 3} textAnchor="end" {...AXIS_FONT}>
            {wholeCash(v)}
          </text>
        </g>
      ))}
      <line x1={X(0)} y1={RG.t} x2={X(0)} y2={RG.h - RG.b} stroke={CHART_GRID_STRONG} strokeDasharray="3 3" />
      {xTicks.map((m) => (
        <text
          key={m}
          x={X(m)}
          y={RG.h - 8}
          textAnchor={size === "full" ? "middle" : m === x0 ? "start" : m === x1 ? "end" : "middle"}
          {...AXIS_FONT}
        >
          {size !== "full" && m === 0 ? `${benchmark} now` : movePct(m)}
        </text>
      ))}
      {curves.map((c, i) => {
        const pts = c.pnl
          .map((v, j) => (v === null ? null : `${X(moves[j]!).toFixed(1)},${Y(v).toFixed(1)}`))
          .filter((x): x is string => x !== null)
          .join(" ");
        const last = c.pnl[c.pnl.length - 1];
        return (
          <g key={c.horizonDays}>
            <polyline points={pts} fill="none" stroke={CURVE_COLOR[i % 2]} strokeWidth={2} strokeLinejoin="round" />
            {size === "full" && last != null && (
              <text x={RG.w - RG.r + 6} y={Y(last) + 3} className="pf-graph-label">
                {c.horizonDays === 0 ? "now" : `+${c.horizonDays}d`}
              </text>
            )}
          </g>
        );
      })}
      {/* The hover layer: one column per move, wider than any mark, naming every curve's figure there. */}
      {moves.map((m, j) => (
        <rect
          key={m}
          x={X(m) - (X(x0 + step) - X(x0)) / 2}
          y={RG.t}
          width={X(x0 + step) - X(x0)}
          height={RG.h - RG.t - RG.b}
          fill="transparent"
        >
          <title>
            {`${benchmark} ${movePct(m)}${spot ? ` (${(spot * (1 + m)).toFixed(2)})` : ""}\n${curves
              .map((c) => `${label(c)}: ${wholeCash(c.pnl[j] ?? null)}`)
              .join("\n")}`}
          </title>
        </rect>
      ))}
    </svg>
  );
}

export function RiskGraphCard({ p }: { p: ManagePortfolio }) {
  if (!p.scenarios) return null;
  return (
    <Card title="risk graph">
      <RiskGraphBody p={p} />
    </Card>
  );
}

/** Which curve is which, in the curves' own colours: over the full graph, under the card's small one. */
export function RiskLegend({ s, small = false }: { s: ManageScenarios; small?: boolean }) {
  return (
    <div className={small ? "pf-legend pf-legend-small" : "pf-legend"}>
      {s.graph.curves.map((c, i) => (
        <span key={c.horizonDays}>
          <span className="pf-swatch" style={{ background: CURVE_COLOR[i % 2] }} />
          {c.horizonDays === 0 ? "Now" : `Nearest expiry, ${c.horizonDays} days on`}
        </span>
      ))}
    </div>
  );
}

/** The full risk graph with its legend and caption: the card's, and the portfolio tab's lightbox. */
export function RiskGraphBody({ p }: { p: ManagePortfolio }) {
  const s = p.scenarios;
  if (!s) return null;
  const benchmark = p.benchmark ?? "SPY";
  return (
    <>
      <RiskLegend s={s} />
      <RiskGraph s={s} benchmark={benchmark} spot={p.benchmarkSpot} />
      <p className="muted pf-caption">
        the whole book's modelled P&L as {benchmark} moves, each name by its beta · legs expiring by the later curve are worth their
        intrinsic value · hover for figures{s.leftOut.length ? ` · left out (no beta): ${s.leftOut.join(", ")}` : ""}
      </p>
    </>
  );
}

/** The scenario cards: buying power beside the expiry ladder, then the graph and the matrix full width. */
export function ScenarioCards({ p }: { p: ManagePortfolio }) {
  return (
    <>
      <div className="cards cards-pairs">
        <BuyingPowerCard p={p} />
        <LadderCard ladder={p.ladder} />
      </div>
      <RiskGraphCard p={p} />
      <RiskMatrixCard p={p} />
    </>
  );
}

/* ---------------------------------------------------------------- risk matrix */

/** "IV +5 pts", "IV −2.3 pts", "IV unchanged": a shift in vol points for a 30-day option. */
function ivText(shift: number): string {
  if (Math.abs(shift) < 0.0005) return "IV unchanged";
  const pts = Math.round(Math.abs(shift) * 1000) / 10;
  return `IV ${shift > 0 ? "+" : "−"}${Number.isInteger(pts) ? pts.toFixed(0) : pts.toFixed(1)} pts`;
}

const DEFAULT_HORIZON_DAYS = 7;

function horizonLabel(days: number): string {
  return days === 0 ? "now" : `+${days} days`;
}

export function RiskMatrixCard({ p }: { p: ManagePortfolio }) {
  const [chosen, setChosen] = useState<number | null>(null);
  const s = p.scenarios;
  if (!s) return null;
  const benchmark = p.benchmark ?? "SPY";
  // An evaluation from before the horizons carries only the time-held-still matrix.
  const horizons: ManageMatrixHorizon[] =
    s.horizons.length > 0 ? s.horizons : [{ horizonDays: 0, windowDays: null, matrix: s.matrix, realistic: null }];
  // The card opens a week on, the decay in; a ruleset without a 7-day horizon opens on its first.
  const pick = (days: number | null) => (days === null ? -1 : horizons.findIndex((x) => x.horizonDays === days));
  const at = [pick(chosen), pick(DEFAULT_HORIZON_DAYS), 0].find((i) => i >= 0)!;
  const h = horizons[at]!;
  const real = h.realistic;
  const all = [...h.matrix.flatMap((r) => r.pnl), ...(real?.pnl ?? [])].filter((v): v is number => v !== null);
  const maxAbs = Math.max(1, ...all.map(Math.abs));
  const shade = (v: number | null) => {
    // A zero (rounded to the dollar) has no sign, so no tone: it is neither a gain nor a loss.
    if (v === null || Math.round(v) === 0) return undefined;
    const alpha = Math.round((0.03 + 0.42 * (Math.abs(v) / maxAbs) ** 0.6) * 100);
    return `color-mix(in srgb, var(${v >= 0 ? "--pos" : "--neg"}) ${alpha}%, transparent)`;
  };
  const ofNetLiq = (v: number | null) => (p.netLiq != null && v !== null ? ` (${((v / p.netLiq) * 100).toFixed(1)}% of net liq)` : "");
  const since = s.realistic?.since?.slice(0, 4) ?? null;
  const realTitle = (j: number) => {
    const m = s.moves[j]!;
    const mult = real?.vixMultiple[j] ?? null;
    const n = real?.windows[j] ?? null;
    const shift = real?.ivShift[j] ?? null;
    const head = `${benchmark} ${movePct(m)}, IV as history moves it`;
    if (m === 0) return `${head}: IV unchanged · ${wholeCash(real?.pnl[j] ?? null)}${ofNetLiq(real?.pnl[j] ?? null)}`;
    if (mult === null || shift === null) return `${head}: too few ${h.windowDays}-day windows with a move this size (${n ?? 0})`;
    return `${head}: over ${n} windows of ${h.windowDays} trading days${since ? ` since ${since}` : ""} with a move this size, VIX ended ×${mult.toFixed(2)} (median), so ${ivText(shift)} · ${wholeCash(real?.pnl[j] ?? null)}${ofNetLiq(real?.pnl[j] ?? null)}`;
  };
  const lines: MatrixLine[] = [...h.matrix]
    .sort((a, b) => b.ivShift - a.ivShift)
    .map((r) => ({
      key: String(r.ivShift),
      label: ivText(r.ivShift),
      short: Math.abs(r.ivShift) < 0.0005 ? "same" : ivText(r.ivShift).replace(" pts", ""),
      real: false,
      ivStill: r.ivShift === 0,
      pnl: r.pnl,
      title: (j) =>
        `${benchmark} ${movePct(s.moves[j]!)}, ${ivText(r.ivShift)}: ${wholeCash(r.pnl[j] ?? null)}${ofNetLiq(r.pnl[j] ?? null)}`,
    }));
  if (real) {
    lines.push({
      key: "history",
      label: "IV as history moves it",
      short: "history",
      about: "IV moved with the market as VIX has moved over past windows like this one",
      real: true,
      ivStill: false,
      pnl: real.pnl,
      title: realTitle,
    });
  }
  return (
    <Card
      title="Risk matrix"
      collapseKey="risk matrix"
      className="pf-cq"
      help={matrixHelp(s, h, since, p.ideas.length > 0)}
      warnings={
        <>
          {!real && s.realistic?.error ? (
            <WarnChip label="no history row" title="No history row">
              {s.realistic.error}
            </WarnChip>
          ) : null}
          {/* With one horizon there is no toggle to say which the grid is: a chip says it. */}
          {horizons.length === 1 && (
            <span className="chip" title={h.horizonDays === 0 ? "time held still" : `${h.horizonDays} days on, nothing done meanwhile`}>
              {horizonLabel(h.horizonDays)}
            </span>
          )}
          {horizons.length > 1 && (
            <span className="mode-toggle pf-horizons" role="group" aria-label="horizon">
              {horizons.map((x, i) => (
                <button
                  key={x.horizonDays}
                  type="button"
                  className={i === at ? "mode-btn active" : "mode-btn"}
                  aria-pressed={i === at}
                  onClick={() => setChosen(x.horizonDays)}
                  title={
                    x.horizonDays === 0
                      ? "time held still: what the book risks, without the decay it is paid"
                      : `${x.horizonDays} days on, nothing done meanwhile: the decay is in`
                  }
                >
                  {horizonLabel(x.horizonDays)}
                </button>
              ))}
            </span>
          )}
        </>
      }
    >
      <div className="table-scroll pa-matrix-wide">
        <table className="pf-matrix">
          <thead>
            <tr>
              <th scope="col">{benchmark} moves</th>
              {s.moves.map((m) => (
                <th key={m} scope="col">
                  {movePct(m)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.map((r) => (
              <tr key={r.key} className={r.real ? "pf-matrix-real" : undefined}>
                <th scope="row" title={r.about}>
                  {r.label}
                </th>
                {s.moves.map((m, j) => (
                  <MatrixCell key={m} line={r} j={j} still={m === 0 && r.ivStill} shade={shade} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* On a phone the grid turns on its side: a move a line, an IV shift a column, so it all fits. */}
      <table className="pf-matrix pa-matrix-narrow">
        <thead>
          <tr>
            <th scope="col">{benchmark}</th>
            {lines.map((r) => (
              <th key={r.key} scope="col" title={r.about}>
                {r.short}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {s.moves.map((m, j) => (
            <tr key={m}>
              <th scope="row">{movePct(m)}</th>
              {lines.map((r) => (
                <MatrixCell key={r.key} line={r} j={j} still={m === 0 && r.ivStill} shade={shade} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <BoxButtons>{p.ideas.length > 0 ? <BoxButton id="ideas">Ideas ({p.ideas.length})</BoxButton> : null}</BoxButtons>
    </Card>
  );
}

/** One IV shift across the moves: a row of the grid, a column of it on a phone. */
interface MatrixLine {
  key: string;
  label: string;
  short: string;
  about?: string;
  real: boolean;
  /** The row with IV unchanged, whose cell at no move is the origin. */
  ivStill: boolean;
  pnl: Array<number | null>;
  title: (j: number) => string;
}

function MatrixCell({
  line,
  j,
  still,
  shade,
}: {
  line: MatrixLine;
  j: number;
  still: boolean;
  shade: (v: number | null) => string | undefined;
}) {
  const v = line.pnl[j] ?? null;
  return (
    <td style={{ background: shade(v) }} className={still ? "pf-matrix-origin" : undefined} title={line.title(j)}>
      {wholeCash(v)}
    </td>
  );
}

/* ---------------------------------------------------------------- the matrix ideas (a lightbox) */

function Change({
  before,
  after,
  money = wholeCash,
}: {
  before: number | null;
  after: number | null;
  money?: (v: number | null) => string;
}) {
  const tone =
    before === null || after === null || Math.round(after) === Math.round(before) ? "" : after > before ? "pf-better" : "pf-worse";
  return (
    <span>
      {money(before)} → <span className={tone}>{money(after)}</span>
    </span>
  );
}

function IdeaCard({ idea, benchmark }: { idea: ManageIdea; benchmark: string }) {
  const e = idea.effect;
  const ends =
    e && e.moves.length > 1
      ? [0, e.moves.length - 1].map((j) => ({ m: e.moves[j]!, before: e.before[j] ?? null, after: e.after[j] ?? null }))
      : [];
  const theta = (v: number | null) => (v === null ? "—" : `$${Math.round(v).toLocaleString("en-US")}`);
  return (
    <section className="md-card pf-idea" title={idea.trades.join(", ")}>
      <h4 className="pf-idea-head">{idea.header}</h4>
      <p className="pf-idea-sub">{idea.subheader}</p>
      <p className="pf-guide-reason">{idea.explanation}</p>
      {e && (
        <>
          <p className="muted pf-idea-change">
            {e.change}, {e.basis === "realistic" ? "on the history row" : "IV unchanged"}, now:
          </p>
          <ul className="pf-guide-drivers">
            <li>
              <span>worst cell</span>
              <Change before={e.worstBefore} after={e.worstAfter} />
            </li>
            {ends.map((x) => (
              <li key={x.m}>
                <span>
                  {benchmark} {movePct(x.m)}
                </span>
                <Change before={x.before} after={x.after} />
              </li>
            ))}
            <li>
              <span>theta per day</span>
              <Change before={e.thetaBefore} after={e.thetaAfter} money={theta} />
            </li>
          </ul>
        </>
      )}
    </section>
  );
}

export function MatrixIdeas({ ideas, benchmark }: { ideas: ManageIdea[]; benchmark: string }) {
  if (ideas.length === 0) return null;
  return (
    <div className="pf-ideas">
      <div className="pf-guide-grid">
        {ideas.map((i) => (
          <IdeaCard key={i.key} idea={i} benchmark={benchmark} />
        ))}
      </div>
      <p className="muted pf-caption">green is better than now, red worse</p>
    </div>
  );
}

/** The matrix's help: how the grid, its history row and the ideas are made. */
export function matrixHelp(s: ManageScenarios, h: ManageMatrixHorizon, since: string | null, ideas: boolean): CardHelpContent {
  return {
    title: "How the matrix is made",
    body: (
      <>
        {ideas ? (
          <HelpWarn title="The ideas have no published evidence">
            <p>
              They are read off the book by fixed thresholds of ours. Each figure reprices today's legs under the change; nothing here sizes
              or places a trade.
            </p>
          </HelpWarn>
        ) : null}
        <HelpSection title="Each cell">
          <p>
            The whole book's modelled P&L at that move of the benchmark and that shift in implied volatility, each name moving by its beta.{" "}
            {h.horizonDays === 0
              ? "Time is held still: what the book risks, without the decay it is paid."
              : `${h.horizonDays} days on with nothing done: the decay is in, and legs expiring by then are worth their intrinsic value.`}
          </p>
        </HelpSection>
        <HelpSection title="The IV rows">
          <p>
            The shift is for a 30-day option
            {s.ivShiftWeighting === "term"
              ? ", scaled to each leg by √(30 / days left), so front months move most."
              : ", applied to every leg alike."}{" "}
            In a selloff IV usually rises, so the top left is the corner to read.
          </p>
        </HelpSection>
        <HelpSection title="IV as history moves it">
          <p>
            The last row moves IV as VIX has moved over past {h.windowDays ?? "—"}-day stretches{since ? ` since ${since}` : ""} with a move
            that size: today's VIX times the median ratio. Too few such stretches leaves a cell blank. Hover a cell for its count.
          </p>
        </HelpSection>
      </>
    ),
  };
}
