import { EvidenceTag } from "../../components/EvidenceTag";
import type { ReactNode } from "react";
import type {
  ManageBand,
  ManageDeltaIdeas,
  ManageGuidance,
  ManageGuidanceFigure,
  ManageLimits,
  ManageLiveAccount,
  ManagePortfolio,
  ManagePremium,
} from "@console/shared";
import { Card } from "../../components/DataTable";
import { WarnChip } from "../../components/WarnChip";
import { DivergingBars } from "../../components/grid/DivergingBars";
import { useColumns } from "../../components/columns";
import { TileGrid } from "../../components/performance/TileGrid";
import { fmtCash, fmtMoney, fmtFrac } from "../../lib/format";
import { Tile } from "../Flies/PerformanceTab";
import { limitText, limitValue } from "./LimitsCard";
import { curvePoints, RiskGraph, RiskLegend } from "./ScenarioCards";
import { TradeCards, deltaIdeaModel, hedgeModel } from "./TradeCard";
import { BoxButton, BoxButtons } from "./portfolioBoxContext";
import { HelpSection, HelpWarn, type CardHelpContent } from "../../components/CardHelp";
import { GuideLink } from "../../components/GuideLink";
/**
 * The account read as one book (packages/manage `portfolio.py`), as cards: beta-weighted delta, theta
 * and buying power each as one figure over a line that marks it against its band, the stress figures,
 * where the delta and theta come from, the guidance, and a sized hedge when the delta band is breached.
 *
 * It computes nothing. Every band and every "inside" is the reading's own (`bands`), so the line
 * draws the band manage judged by and cannot disagree with it. The one tone that is not a number's
 * sign is in-band against out-of-band, and that is a flag manage set. Long and short delta carry no
 * tone: neither sign is a verdict. Every figure is modelled (Black-Scholes at each leg's own IV), and
 * the cards say so.
 */

/** A fraction as a percentage, `0.31%`. */
function signed(v: number | null, digits = 1): string {
  return v === null ? "—" : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}`;
}

/** The chip a band reading earns. Null (nothing to place) reads as such, never as "in band". */
export function BandChip({ inside }: { inside: boolean | null }) {
  if (inside === null) return <span className="chip muted">no reading</span>;
  return inside ? <span className="chip">in band</span> : <span className="chip chip-warn">outside band</span>;
}

/* ---------------------------------------------------------------- the dial */

const D = { cx: 110, cy: 100, r: 80, stroke: 14 };

function polar(r: number, theta: number): [number, number] {
  const rad = (theta * Math.PI) / 180;
  return [D.cx - r * Math.cos(rad), D.cy - r * Math.sin(rad)];
}

function arc(a: number, b: number): string {
  const [x1, y1] = polar(D.r, a);
  const [x2, y2] = polar(D.r, b);
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${D.r} ${D.r} 0 0 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

/** A round number at or above `v`, so the dial's ends read as a scale rather than as a measurement. */
function niceCeil(v: number): number {
  if (v <= 0) return 1;
  const step = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * step).find((n) => n >= v) ?? 10 * step;
}

/**
 * A half-circle dial for a figure against a band: the band as a segment on the track and a needle at
 * the value. `signedScale` centres the scale on zero, so long and short read with equal weight (and
 * marks zero); otherwise the scale runs from zero up. The needle clamps to the scale; the number
 * under it never does.
 */
export function BandDial({
  band,
  unit,
  label,
  signedScale = true,
  reach: fixedReach,
  fmt = (v: number) => signed(v),
  tick = (v: number) => signed(v, 0),
}: {
  band: ManageBand;
  unit: string;
  label: string;
  signedScale?: boolean;
  /** The scale's top, where the figure has a natural one (a delta stops at 1); else a round number above the data. */
  reach?: number;
  fmt?: (v: number) => string;
  tick?: (v: number) => string;
}) {
  const { low, high, value } = band;
  if (value === null || low === null || high === null) return <p className="muted">no {label} to place</p>;
  const reach = fixedReach ?? niceCeil(Math.max(Math.abs(low), Math.abs(high), Math.abs(value)) * (signedScale ? 1.15 : 1.4));
  const lo = signedScale ? -reach : 0;
  const theta = (v: number) => ((Math.min(Math.max(v, lo), reach) - lo) / (reach - lo)) * 180;
  const [nx, ny] = polar(D.r - 20, theta(value));
  const [lx, ly] = polar(D.r + 14, theta(low));
  const [hx, hy] = polar(D.r + 14, theta(high));
  const [zx1, zy1] = polar(D.r - D.stroke / 2 - 3, 90);
  const [zx2, zy2] = polar(D.r + D.stroke / 2 + 3, 90);
  const out = band.inside === false;
  const said = `${label} ${fmt(value)} ${unit} · band ${fmt(low)} to ${fmt(high)}`;
  return (
    <div className="pf-dial">
      <svg viewBox="0 0 220 122" role="img" aria-label={said}>
        <title>{said}</title>
        <path d={arc(0, 180)} className="ts-track" strokeWidth={D.stroke} fill="none" strokeLinecap="round" />
        <path d={arc(theta(low), theta(high))} className="pf-dial-band" strokeWidth={D.stroke} fill="none" />
        {signedScale && <line x1={zx1} y1={zy1} x2={zx2} y2={zy2} className="pf-dial-zero" strokeWidth={1.5} />}
        {/* A band edge on a scale end is already labelled by that end. */}
        {low !== lo && (
          <text x={lx} y={ly} className="ts-tick" textAnchor="middle" dominantBaseline="middle">
            {tick(low)}
          </text>
        )}
        {high !== reach && (
          <text x={hx} y={hy} className="ts-tick" textAnchor="middle" dominantBaseline="middle">
            {tick(high)}
          </text>
        )}
        <text x={D.cx - D.r} y={D.cy + 18} className="ts-tick" textAnchor="middle">
          {tick(lo)}
        </text>
        <text x={D.cx + D.r} y={D.cy + 18} className="ts-tick" textAnchor="middle">
          {tick(reach)}
        </text>
        <line x1={D.cx} y1={D.cy} x2={nx} y2={ny} className={out ? "pf-needle-out" : "ts-needle"} strokeWidth={2.5} strokeLinecap="round" />
        <circle cx={D.cx} cy={D.cy} r={4.5} className={out ? "pf-needle-out" : "ts-needle"} />
      </svg>
      <div className={`ts-gauge-value ${out ? "pf-out-text" : ""}`}>
        {fmt(value)} <span className="pf-unit">{unit}</span>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- the band line */

/** Ticks no closer than their labels are wide, in percent of the line: ends against an edge, and zero. */
const END_GAP = 9;
const ZERO_GAP = 13;

/**
 * A figure against a band on one straight line: the band as a zone, a marker at the value, and the
 * band's edges and the scale's ends under it. The marker clamps to the scale; the figure the card
 * leads with never does. Amber comes from the reading's own flag, never from where the marker sits.
 */
export function BandLine({
  band,
  label,
  signedScale = true,
  reach: fixedReach,
  fmt = (v: number) => signed(v),
  tick = fmt,
  highTick,
}: {
  band: ManageBand;
  label: string;
  signedScale?: boolean;
  /** The scale's top, where the figure has a natural one; else a round number above the data. */
  reach?: number;
  fmt?: (v: number) => string;
  tick?: (v: number) => string;
  /** The words for the band's top, where it is a cap and says so. */
  highTick?: string;
}) {
  const { low, high, value } = band;
  if (value === null || low === null || high === null) return <p className="muted">no {label} to place</p>;
  const reach = fixedReach ?? niceCeil(Math.max(Math.abs(low), Math.abs(high), Math.abs(value)) * (signedScale ? 1.15 : 1.4));
  const lo = signedScale ? -reach : 0;
  const at = (v: number) => ((Math.min(Math.max(v, lo), reach) - lo) / (reach - lo)) * 100;
  const pc = (v: number) => `${at(v).toFixed(2)}%`;
  const top = highTick ?? tick(high);
  // The edges come first: two too close to print apart share a label, and an end or a zero that would
  // run into an edge is left out.
  const edges =
    at(high) - at(low) < ZERO_GAP && low !== lo
      ? [{ at: (at(low) + at(high)) / 2, text: `${tick(low)} to ${top}` }]
      : [...(low === lo ? [] : [{ at: at(low), text: tick(low) }]), ...(high === reach ? [] : [{ at: at(high), text: top }])];
  const clear = (x: number, gap: number) => edges.every((e) => Math.abs(e.at - x) >= gap);
  const said = `${label} ${fmt(value)}, band ${fmt(low)} to ${fmt(high)}`;
  return (
    <div className="pa-line" role="img" aria-label={said} title={said}>
      <span className="pa-line-zone" style={{ left: pc(low), width: `${(at(high) - at(low)).toFixed(2)}%` }} />
      <span className={band.inside === false ? "pa-line-mark is-out" : "pa-line-mark"} style={{ left: pc(value) }} />
      {clear(0, END_GAP) && <span className="pa-tick is-start">{signedScale ? tick(lo) : "0"}</span>}
      {signedScale && clear(50, ZERO_GAP) && (
        <span className="pa-tick" style={{ left: "50%" }}>
          0
        </span>
      )}
      {edges.map((e) => (
        <span
          key={e.text}
          className={edges.length === 1 && e.at < ZERO_GAP ? "pa-tick is-edge" : "pa-tick"}
          style={{ left: edges.length === 1 && e.at < ZERO_GAP ? 0 : `${e.at.toFixed(2)}%` }}
        >
          {e.text}
        </span>
      ))}
      {clear(100, END_GAP) && <span className="pa-tick is-end">{high === reach ? top : tick(reach)}</span>}
    </div>
  );
}

/** A card's one figure, what it is, and the sentence that places it. */
export function Lead({ value, unit, children }: { value: ReactNode; unit: string; children?: ReactNode }) {
  return (
    <div className="pa-lead">
      <div className="pf-hero">
        {value}
        <span className="pf-unit"> {unit}</span>
      </div>
      {children ? <p className="pa-sub">{children}</p> : null}
    </div>
  );
}

/** Label and figure on a ruled line each; a row given null is left out. */
export function Sums({ rows }: { rows: Array<{ label: string; value: ReactNode; title?: string } | null> }) {
  return (
    <dl className="lt-sums pa-sums">
      {rows.map((r) =>
        r ? (
          <div key={r.label} title={r.title}>
            <dt>{r.label}</dt>
            <dd>{r.value}</dd>
          </div>
        ) : null,
      )}
    </dl>
  );
}

/** "inside the A to B band", in manage's word for it. */
function placed(inside: boolean | null, low: string, high: string): string {
  return inside === null ? `band ${low} to ${high}, not judged` : `${inside ? "inside" : "outside"} the ${low} to ${high} band`;
}

/* ---------------------------------------------------------------- the cards */

/** A band's fractions as percentages, for a dial whose ticks read "0.3" rather than "0.003". */
export function asPercent(b: ManageBand): ManageBand {
  const x = (v: number | null) => (v === null ? null : v * 100);
  return { low: x(b.low), high: x(b.high), value: x(b.value), inside: b.inside };
}

/**
 * The decimal places that keep a reading apart from its bounds: `base`, or more until the value no
 * longer prints the same as a bound it does not equal. A theta of 0.304% outside a 0.30% ceiling read
 * "0.30" under an "outside band" chip (2026-10-21). Capped at four more places.
 */
export function placesApart(value: number | null, bounds: Array<number | null>, base = 2): number {
  if (value === null) return base;
  for (let d = base; d < base + 4; d++) {
    if (bounds.every((b) => b === null || b === value || b.toFixed(d) !== value.toFixed(d))) return d;
  }
  return base + 4;
}

/** The live figure beside the evaluation's: what the stream says now, with the band's verdict left the
 *  evaluation's. Null when the payload has no whole figure (a leg without fresh greeks). */
export function liveGreekLine(
  kind: "theta" | "bwd",
  live: ManageLiveAccount | null,
  benchmark: string | null,
): { label: string; value: string; title: string } | null {
  if (live === null) return null;
  const v = kind === "theta" ? live.theta : live.bwd;
  if (v === null) return null;
  return {
    label: "live now",
    value: kind === "theta" ? `${fmtCash(v)} per day` : `${signed(v)} ${benchmark ?? "SPY"} sh`,
    title: `${live.legsWithGreeks} of ${live.legsTotal} legs streaming greeks; the band is the evaluation's, and so is its verdict`,
  };
}

/**
 * Income: theta against its band, then the premium target and how far along it is. The months
 * collected and kept, and theta over time, open from it.
 */
export function IncomeParentCard({
  p,
  premium,
  live = null,
}: {
  p: ManagePortfolio;
  premium: ManagePremium | null;
  live?: ManageLiveAccount | null;
}) {
  const band = p.bands?.theta ?? null;
  const pctBand = band ? asPercent(band) : null;
  const places = pctBand ? placesApart(pctBand.value, [pctBand.low, pctBand.high]) : 2;
  const pct = (v: number) => `${v.toFixed(places)}%`;
  const target = premium?.target ?? null;
  const ratio = target?.ratio ?? null;
  // The band reads theta without the legs about to expire; said only where that is another figure.
  const apart = p.thetaExFront !== null && p.frontDte !== null && p.thetaExFront !== p.theta;
  return (
    <Card title="Income" collapseKey="income" className="pa-at-income" help={INCOME_HELP} {...headChips(band, guidanceChips(p, "income"))}>
      <Lead value={fmtCash(p.theta)} unit="theta per day">
        {pctBand && pctBand.value !== null && pctBand.low !== null && pctBand.high !== null
          ? `${pct(pctBand.value)} of net liq per day${apart ? " without the legs about to expire" : ""}, ${placed(pctBand.inside, pct(pctBand.low), pct(pctBand.high))}`
          : null}
      </Lead>
      {pctBand ? (
        <BandLine
          band={pctBand}
          label="theta, percent of net liq per day"
          signedScale={false}
          fmt={pct}
          tick={(v) => (Number.isInteger(v) ? `${v}%` : pct(v))}
        />
      ) : (
        <p className="muted">no band recorded</p>
      )}
      <Sums
        rows={[
          target && target.dollars !== null
            ? {
                label: `target, ${fmtFrac(target.pctNlv, 2)} of net liq`,
                value: `${fmtMoney(target.dollars)} per day`,
              }
            : null,
          target && target.dollars !== null
            ? { label: "reached", value: ratio === null ? "—" : `${(ratio * 100).toFixed(0)}%`, title: "theta against the target" }
            : null,
          p.thetaExFront !== null && p.frontDte !== null
            ? { label: `without legs ${p.frontDte} days or less from expiry`, value: `${fmtCash(p.thetaExFront)} per day` }
            : null,
          liveGreekLine("theta", live, p.benchmark),
        ]}
      />
      <BoxButtons>
        <BoxButton id="overTime">Over time</BoxButton>
        <BoxButton id="pace">Premium by month</BoxButton>
      </BoxButtons>
    </Card>
  );
}

/**
 * Direction: beta-weighted delta against its band, what a 1% move is worth, and the sized hedge's
 * headline while delta is outside the band (manage sizes one only then).
 */
export function DirectionCard({ p, live = null }: { p: ManagePortfolio; live?: ManageLiveAccount | null }) {
  const band = p.bands?.delta ?? null;
  const bench = p.benchmark ?? "SPY";
  const places = band ? placesApart(band.value, [band.low, band.high], 1) : 1;
  const first = p.hedges?.suggestions.find((s) => !s.error) ?? null;
  const times = band && band.leverageLow != null && band.leverageHigh != null;
  return (
    <Card
      title="Direction"
      collapseKey="direction"
      className="pa-at-direction"
      help={directionHelp(p)}
      {...headChips(band, guidanceChips(p, "direction"))}
    >
      <Lead value={signed(band?.value ?? p.bwd, places)} unit={`${bench} shares, beta-weighted`}>
        {band && band.low !== null && band.high !== null ? placed(band.inside, signed(band.low, places), signed(band.high, places)) : null}
      </Lead>
      {band ? (
        <BandLine
          band={band}
          label={`beta-weighted delta, ${bench} shares`}
          fmt={(v) => signed(v, places)}
          tick={(v) => (Number.isInteger(v) ? signed(v, 0) : signed(v, 1))}
        />
      ) : (
        <p className="muted">no band recorded</p>
      )}
      <Sums
        rows={[
          { label: `per 1% ${bench} move`, value: fmtCash(p.bwdDollarsPer1pct) },
          {
            label: "times the account",
            value: timesAccount(p.leverage),
            title: `beta-weighted delta × ${bench} price ÷ net liq: 1.00× moves like an account held all in ${bench}`,
          },
          times
            ? { label: "band, times the account", value: `${timesAccount(band.leverageLow)} to ${timesAccount(band.leverageHigh)}` }
            : null,
          liveGreekLine("bwd", live, p.benchmark),
        ]}
      />
      {first && p.hedges ? (
        <p className="pf-hint pa-hint">
          <span className="chip chip-warn">hedge</span>
          <span>
            <strong>
              {p.hedges.root ?? ""} {first.structure} × {first.units}
            </strong>{" "}
            brings it to {signed(first.after?.bwd ?? null)} sh for {fmtMoney(first.maxLoss)} max loss
          </span>
        </p>
      ) : null}
      <BoxButtons>
        <BoxButton id="overTime">Over time</BoxButton>
        <BoxButton id="deltaIdeas">Ideas</BoxButton>
        <BoxButton id="hedge">A hedge, sized</BoxButton>
      </BoxButtons>
    </Card>
  );
}

/** Every name moved against its own position at once, by its own implied move: the loss a hedge
 *  across names hides from the beta-scaled shocks. Its hover names the worst three. */
function DispersionTile({ p }: { p: ManagePortfolio }) {
  const x = p.dispersion;
  const worst = (x?.names ?? []).filter((n) => (n.pnl ?? 0) < 0).slice(0, 3);
  const how =
    x && x.sigmas !== null && x.horizonDays !== null
      ? `each name moved ${x.sigmas} sigma of its own implied move over ${x.horizonDays === 1 ? "one day" : `${x.horizonDays} days`}, whichever way hurts it, all at once; IV and time held still`
      : "";
  return (
    <Tile
      label="names apart"
      value={fmtCash(x?.pnl ?? null)}
      tone={x?.pnl == null ? "dim" : x.pnl >= 0 ? "pos" : "neg"}
      title={
        x
          ? `${fmtFrac(x.pctNetLiq, 1)} of net liq; ${how}${
              worst.length ? ` · worst: ${worst.map((n) => `${n.underlying} ${n.side ?? ""} ${fmtCash(n.pnl)}`).join(", ")}` : ""
            }${x.leftOut.length ? ` · left out (no IV): ${x.leftOut.join(", ")}` : ""}`
          : "not read on this evaluation"
      }
    />
  );
}

/** A multiple of the account, signed: "+1.23×". */
function timesAccount(v: number | null | undefined): string {
  // `undefined` too: a page state written before the figure existed carries no key at all.
  return v == null || !Number.isFinite(v) ? "—" : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}×`;
}

/**
 * If the market moves: the stress shocks, the break-even move (a tile, with the implied and realized
 * moves on its hover), the implied move, and the risk graph drawn small; the full graph opens from it.
 */
export function StressCard({ p }: { p: ManagePortfolio }) {
  const be = p.breakeven;
  const realised = p.realisedMove !== null && p.benchmarkSpot ? p.realisedMove / p.benchmarkSpot : null;
  const framing = useColumns([
    // Detail-only figures keep the tiles even: four in simple, eight in detail.
    {
      key: "volexp",
      detailOnly: true,
      node: (
        <Tile
          key="volexp"
          label="vol expansion"
          value={fmtCash(p.volExpansion?.pnl ?? null)}
          tone={p.volExpansion?.pnl == null ? "dim" : p.volExpansion.pnl >= 0 ? "pos" : "neg"}
          title={
            p.volExpansion && p.volExpansion.move !== null && p.volExpansion.ivShift !== null
              ? `${p.benchmark ?? "SPY"} ${(p.volExpansion.move * 100).toFixed(0)}% with IVs up ${(p.volExpansion.ivShift * 100).toFixed(0)} points (term-weighted), time held still: ${fmtFrac(p.volExpansion.pctNetLiq, 1)} of net liq`
              : "not read on this evaluation"
          }
        />
      ),
    },
    {
      key: "be",
      node: (
        <Tile
          key="be"
          label="break-even move"
          value={be && be.pct !== null ? fmtFrac(be.pct, 2) : "—"}
          title={
            be && be.pct !== null
              ? `${be.kind === "short_gamma" ? `a ${fmtFrac(be.pct, 2)} move in a day wipes out a day's theta` : `the book needs a ${fmtFrac(be.pct, 2)} move in a day to earn back its theta`} · implied one-day move ${fmtFrac(p.expectedMovePct, 2)}${realised !== null ? ` · realized (30-day) ${fmtFrac(realised, 2)}` : ""}`
              : "theta and gamma do not oppose each other, so there is no break-even move"
          }
        />
      ),
    },
    {
      key: "em",
      detailOnly: true,
      node: (
        <Tile
          key="em"
          label={`${p.benchmark ?? "SPY"} implied 1-day move`}
          value={p.expectedMove === null ? "—" : `±${p.expectedMove.toFixed(2)}`}
          title="points, from its implied volatility index, per calendar day"
        />
      ),
    },
    {
      key: "realised",
      detailOnly: true,
      node: (
        <Tile
          key="realised"
          label="realized move, 30 days"
          value={fmtFrac(realised, 2)}
          title={`${p.benchmark ?? "SPY"}'s realized daily move over 30 days, beside the implied`}
        />
      ),
    },
    {
      key: "vega",
      detailOnly: true,
      node: (
        <Tile
          key="vega"
          label="vega, 30-day weighted"
          value={fmtCash(p.vega30)}
          title="dollars per volatility point, front months weighted up"
        />
      ),
    },
  ]);
  const tiles = [
    ...p.stress.map((s) => (
      <Tile
        key={s.shock}
        label={`${p.benchmark ?? "SPY"} ${s.shock > 0 ? "+" : "−"}${Math.abs(s.shock * 100).toFixed(0)}%`}
        value={fmtCash(s.pnl)}
        tone={s.pnl === null ? "dim" : s.pnl >= 0 ? "pos" : "neg"}
        title={`${fmtFrac(s.pctNetLiq, 1)} of net liq; each name moved by its beta, IV and time held still${
          s.leftOut.length ? `; left out (no beta): ${s.leftOut.join(", ")}` : ""
        }`}
      />
    )),
    <DispersionTile key="dispersion" p={p} />,
    ...framing.map((f) => f.node),
  ].slice(0, 8);
  return (
    <Card
      title="If the market moves"
      collapseKey="if the market moves"
      className="pf-cq"
      help={STRESS_HELP}
      {...headChips(null, guidanceChips(p, "stress"))}
    >
      <div className="pf-stress">
        <div className={`pf-tiles pf-tiles-${tiles.length}`}>{tiles}</div>
        {p.scenarios && curvePoints(p.scenarios).length > 0 ? (
          <div className="pf-graph-wrap">
            <RiskGraph s={p.scenarios} benchmark={p.benchmark ?? "SPY"} spot={p.benchmarkSpot} size="card" />
            <RiskGraph s={p.scenarios} benchmark={p.benchmark ?? "SPY"} spot={p.benchmarkSpot} size="phone" />
            <RiskLegend s={p.scenarios} small />
          </div>
        ) : null}
      </div>
      <BoxButtons>
        <BoxButton id="graph">Risk graph</BoxButton>
      </BoxButtons>
    </Card>
  );
}

const CONTRIBUTION_ROWS = 5;

/** A figure's contribution by name, biggest first; past `limit` the rest are summed into one row, so
 *  the rows add up to the book's figure. `limit` null lists every name. */
export function ContributionBars({
  p,
  figure,
  limit = CONTRIBUTION_ROWS,
}: {
  p: ManagePortfolio;
  figure: "bwd" | "theta";
  limit?: number | null;
}) {
  const sorted = [...p.underlyings].filter((u) => u[figure] !== null).sort((a, b) => Math.abs(b[figure] ?? 0) - Math.abs(a[figure] ?? 0));
  const cut = limit === null ? sorted.length : limit;
  const rows = sorted.slice(0, cut).map((u) => ({
    label: u.underlying,
    doubt: figure === "bwd" && u.betaDoubt !== null,
    value: u[figure] ?? 0,
    title: `${u.underlying}: beta ${u.beta === null ? "—" : u.beta.toFixed(2)} · ${fmtFrac(figure === "bwd" ? u.bwdShare : u.thetaShare, 0)} of the book's gross ${
      figure === "bwd" ? "delta" : "theta without the legs about to expire"
    }${u.betaDoubt ? ` · ${u.betaDoubt}` : ""}`,
  }));
  const rest = sorted.slice(cut);
  if (rest.length > 0) {
    rows.push({
      label: `${rest.length} other${rest.length === 1 ? "" : "s"}`,
      doubt: false,
      value: rest.reduce((s, u) => s + (u[figure] ?? 0), 0),
      title: rest.map((u) => u.underlying).join(", "),
    });
  }
  if (rows.length === 0) return <p className="muted">no modelled positions</p>;
  const most = Math.max(1e-9, ...rows.map((r) => Math.abs(r.value)));
  // With nothing below zero the bars start at the left; else both signs grow from a shared middle.
  const oneWay = rows.every((r) => r.value >= 0);
  return (
    <ul className={oneWay ? "pa-bars" : "pa-bars is-split"}>
      {rows.map((r) => {
        const w = (Math.abs(r.value) / most) * (oneWay ? 100 : 50);
        const from = oneWay ? { left: 0 } : r.value >= 0 ? { left: "50%" } : { right: "50%" };
        return (
          <li key={r.label} title={r.title}>
            <span className="pa-bars-name">
              {r.label}
              {r.doubt ? (
                <span className="pa-doubt" title="its beta is in doubt">
                  {" "}
                  ⚠
                </span>
              ) : null}
            </span>
            <span className="pa-track" aria-hidden="true">
              <span style={{ ...from, width: `${w.toFixed(1)}%` }} />
            </span>
            <span className="pa-bars-num">{figure === "bwd" ? `${signed(r.value)} sh` : fmtCash(r.value)}</span>
          </li>
        );
      })}
    </ul>
  );
}

/** The names whose broker beta disagrees with its own correlation, as the delta card's chip. */
function betaChip(p: ManagePortfolio): ReactNode[] {
  const names = p.underlyings.filter((u) => u.betaDoubt);
  if (names.length === 0) return [];
  return [
    <WarnChip key="beta" label="beta check" title="A beta in doubt">
      <p>The broker's beta disagrees with its own correlation, so the delta of a name marked ⚠ may be misstated.</p>
      <ul className="pf-guide-drivers">
        {names.map((u) => (
          <li key={u.underlying}>
            <span>{u.underlying}</span>
            <span>{u.betaDoubt}</span>
          </li>
        ))}
      </ul>
    </WarnChip>,
  ];
}

/** Where the delta (or theta) comes from: the biggest names, with every name and the broker's model
 *  one click away. The broker button carries the gap, so a large one shows without opening it. */
export function ContributionCard({ p, figure }: { p: ManagePortfolio; figure: "bwd" | "theta" }) {
  const c = p.brokerCheck;
  const gap = c
    ? figure === "bwd"
      ? c.bwdGap === null
        ? null
        : `${signed(c.bwdGap)} sh`
      : c.thetaGap === null
        ? null
        : fmtCash(c.thetaGap)
    : null;
  return (
    <Card
      title={figure === "bwd" ? "Where the delta comes from" : "Where the theta comes from"}
      collapseKey={figure === "bwd" ? "where the delta comes from" : "where the theta comes from"}
      help={contributionHelp(figure)}
      {...headChips(null, figure === "bwd" ? [...betaChip(p), ...guidanceChips(p, "deltaFrom")] : [])}
    >
      <ContributionBars p={p} figure={figure} />
      <BoxButtons>
        <BoxButton id={figure === "bwd" ? "deltaAll" : "thetaAll"}>Every name</BoxButton>
        <BoxButton id="broker">Against the broker's model{gap ? <span className="pf-more-k"> gap {gap}</span> : null}</BoxButton>
      </BoxButtons>
    </Card>
  );
}

/**
 * Our delta and theta against the same sums on the broker's own greeks, over the same legs and betas
 * (`broker_check`). It decides nothing: it is the record of how far our model sits from the broker's,
 * kept before the bands are trusted. Gaps carry no tone, since neither side is the right answer.
 */
export function BrokerCheckBody({ p }: { p: ManagePortfolio }) {
  const c = p.brokerCheck;
  if (!c) return null;
  const sh = (v: number | null) => (v === null ? "—" : `${signed(v)} sh`);
  return (
    <>
      <TileGrid count={6}>
        <Tile label="delta, ours" value={sh(c.bwdOurs)} />
        <Tile label="delta, broker's greeks" value={sh(c.bwdBroker)} />
        <Tile label="delta gap" value={sh(c.bwdGap)} title="ours less the broker's" />
        <Tile label="theta, ours" value={fmtCash(c.thetaOurs)} />
        <Tile label="theta, broker's greeks" value={fmtCash(c.thetaBroker)} />
        <Tile label="theta gap" value={fmtCash(c.thetaGap)} title="ours less the broker's, per day" />
      </TileGrid>
      <DivergingBars
        rows={c.underlyings.slice(0, 8).map((u) => ({
          label: u.underlying,
          value: u.bwdGap,
          title: `${u.underlying}: ${u.legs} legs · theta gap ${fmtCash(u.thetaGap)}/day`,
        }))}
        tone="none"
        format={(v) => `${signed(v)} sh`}
        emptyText="no legs both models priced"
      />
      <p className="muted pf-caption">
        {c.legsCompared} legs on both models, same betas · the broker's greeks are American-exercise with dividends, ours Black-Scholes at
        each leg's own IV
        {c.legsOnBrokerIv ? ` (the broker's IV on ${c.legsOnBrokerIv} with a wide quote)` : ""}
        {c.legsLeftOut.length ? ` · left out of both (one model only): ${c.legsLeftOut.join(", ")}` : ""}
      </p>
      {c.expiring && (
        <>
          <div className="card-subhead">expiring today, not in the figures above</div>
          <TileGrid count={6}>
            <Tile label="delta, ours" value={sh(c.expiring.bwdOurs)} />
            <Tile label="delta, broker's greeks" value={sh(c.expiring.bwdBroker)} />
            <Tile label="delta gap" value={sh(c.expiring.bwdGap)} title="ours less the broker's" />
            <Tile label="theta, ours" value={fmtCash(c.expiring.thetaOurs)} />
            <Tile label="theta, broker's greeks" value={fmtCash(c.expiring.thetaBroker)} />
            <Tile label="theta gap" value={fmtCash(c.expiring.thetaGap)} title="ours less the broker's, per day" />
          </TileGrid>
          <p className="muted pf-caption">
            {c.expiring.legs.join(", ")} · ours takes a leg expiring today at its moneyness, its remaining extrinsic as the day's theta; the
            broker's prices a day left at the quote's IV
          </p>
        </>
      )}
    </>
  );
}

/** The broker check as a card, for a page that shows it on its own. */
export function BrokerCheckCard({ p }: { p: ManagePortfolio }) {
  if (!p.brokerCheck) return null;
  return (
    <Card title="against the broker's model">
      <BrokerCheckBody p={p} />
    </Card>
  );
}

// What each guidance rule is about, for its chip. A rule this page does not know is named from its id.
const GUIDANCE_TOPIC: Record<string, string> = {
  "portfolio.theta": "theta",
  "portfolio.delta": "delta",
  "portfolio.breakeven": "break-even",
  "portfolio.buying_power": "buying power",
  "portfolio.stress": "stress",
  "portfolio.concentration": "concentration",
  "portfolio.earnings_exposure": "earnings",
  "portfolio.expiry_concentration": "one expiry",
  "portfolio.vol_expansion": "vol expansion",
  "portfolio.dispersion": "names apart",
  "portfolio.name_day": "one name",
};

function guidanceTopic(rule: string): string {
  return GUIDANCE_TOPIC[rule] ?? rule.replace(/^portfolio\./, "").replace(/_/g, " ");
}

/** A driver's figure in its own unit: delta in benchmark shares, theta in dollars a day, and a share
 *  of the book as a percentage, named, since a concentration driver carries both shares. */
function driverFigure(f: ManageGuidanceFigure, benchmark: string | null): string {
  switch (f.kind) {
    case "bwd":
      return f.value === null ? "—" : `${signed(f.value)} ${benchmark ? `${benchmark} ` : ""}sh`;
    case "theta":
      return f.value === null ? "—" : `${fmtCash(f.value)}/day`;
    case "bwd_share":
      return `${fmtFrac(f.value, 0)} of delta`;
    case "theta_share":
      // The band's theta: without the legs about to expire, so it is not the theta card's share.
      return `${fmtFrac(f.value, 0)} of theta past the expiring legs`;
    case "vega_30":
      return f.value === null ? "—" : `${fmtCash(f.value)}/vol pt`;
    case "pnl":
      return f.value === null ? "—" : fmtCash(f.value);
  }
}

/** One guidance item, as its chip's hover card holds it: the rule's evidence grade, its reason, and
 *  what drives it. */
function GuidanceItem({ g, benchmark }: { g: ManageGuidance; benchmark: string | null }) {
  return (
    <span className="pf-guide-item" title={g.rule}>
      <span className="pf-guide-top">
        <EvidenceTag evidence={g.evidence} confidence={g.confidence} className="pf-guide-conf" />
      </span>
      <span className="pf-guide-reason">{g.reason}</span>
      {g.drivers.length > 0 && (
        <ul className="pf-guide-drivers">
          {g.drivers.map((d) => (
            <li key={d.underlying}>
              <span>{d.underlying}</span>
              <span>{d.figures.map((f) => driverFigure(f, benchmark)).join(" · ") || "—"}</span>
            </li>
          ))}
        </ul>
      )}
    </span>
  );
}

/** The ruleset's own grades for the portfolio rules, as the caption states them; an evaluation
 *  written before grades states its old confidence (one figure, or the range), and one with no
 *  ruleset states nothing. */
function confidenceText(c: ManagePortfolio["ruleConfidence"], grades: string[] = []): string {
  if (grades.length) return ` (evidence: ${grades.join(", ")})`;
  if (!c) return "";
  return c.low === c.high ? ` at confidence ${c.low}` : ` at confidence ${c.low}–${c.high}`;
}

/** The portfolio cards a guidance item can sit on. The last four are the cards of LimitCards.tsx that say
 *  the item in their own chip (`guidanceItems`), and the expiries'. */
export type GuidanceHome = "income" | "direction" | "deltaFrom" | "stress" | "stressLimit" | "nameDay" | "reports" | "expiries" | "room";

/**
 * The card a guidance rule is about, so its chip sits on the figure it judges. One about a single
 * expiry goes on "what expires when" while the book has expiries to list; a rule this page does not
 * know, and one whose card is not drawn, goes on "if the market moves", so none is ever dropped.
 */
export function guidanceHome(rule: string, p: ManagePortfolio): GuidanceHome {
  switch (rule) {
    case "portfolio.theta":
    case "portfolio.breakeven":
      return "income";
    case "portfolio.delta":
      return "direction";
    case "portfolio.concentration":
      return "deltaFrom";
    case "portfolio.buying_power":
      return "room";
    case "portfolio.expiry_concentration":
      return (p.ladder?.expiries.length ?? 0) > 0 ? "expiries" : "stress";
    case "portfolio.stress":
      return p.bands?.cashStress ? "stressLimit" : "stress";
    case "portfolio.name_day":
      return p.bands?.nameDay ? "nameDay" : "stress";
    case "portfolio.earnings_exposure":
      return (p.ladder?.earnings.trades.length ?? 0) > 0 ? "reports" : "stress";
    default:
      return "stress";
  }
}

function guidanceCaveat(p: ManagePortfolio): string {
  return `Retail heuristic${confidenceText(p.ruleConfidence, p.ruleEvidence ?? [])}: no published evidence stands behind this band.`;
}

/** One card's guidance as the body of a chip that card names itself; empty when nothing fired. */
export function guidanceItems(p: ManagePortfolio, home: GuidanceHome): ReactNode[] {
  const items = p.guidance.filter((g) => guidanceHome(g.rule, p) === home);
  if (items.length === 0) return [];
  return [
    ...items.map((g, i) => <GuidanceItem key={i} g={g} benchmark={p.benchmark} />),
    <span key="caveat" className="warn-card-note">
      {guidanceCaveat(p)}
    </span>,
  ];
}

/**
 * The guidance chips for one card: one chip per rule (two items of one rule, such as two crowded
 * expiries, share a chip and its hover card), amber since every item is a review. The hover card holds
 * each item whole and the rules' evidence caveat. The "if the market moves" card also carries the
 * reading's own caveat when the book could not be modelled whole.
 */
export function guidanceChips(p: ManagePortfolio, home: GuidanceHome): ReactNode[] {
  const byRule = new Map<string, ManageGuidance[]>();
  for (const g of p.guidance) {
    if (guidanceHome(g.rule, p) !== home) continue;
    byRule.set(g.rule, [...(byRule.get(g.rule) ?? []), g]);
  }
  const caveat = guidanceCaveat(p);
  const chips: ReactNode[] = [...byRule].map(([rule, items]) => (
    <WarnChip key={rule} label={`${guidanceTopic(rule)}${items.length > 1 ? ` ×${items.length}` : ""}`} title={guidanceTopic(rule)}>
      {items.map((g, i) => (
        <GuidanceItem key={i} g={g} benchmark={p.benchmark} />
      ))}
      <span className="warn-card-note">{caveat}</span>
    </WarnChip>
  ));
  if (home === "stress" && !p.complete) {
    chips.push(
      <WarnChip key="partial" label="partial" title="Read in part">
        {[...p.unmodelledLegs.map((l) => `${l} (not modelled)`), ...p.noBeta.map((u) => `${u} (no beta)`)].join(", ") ||
          "no benchmark price"}
        : the book's figures leave these out.
      </WarnChip>,
    );
  }
  return chips;
}

/** A card head's chips around a band: "outside band" joins the guidance chips at the top right. Inside
 *  is the sentence under the card's figure, so a card with nothing wrong carries no chip. */
export function headChips(band: { inside: boolean | null } | null, chips: ReactNode[]): { warnings?: ReactNode } {
  const all = band?.inside === false ? [<BandChip key="band" inside={false} />, ...chips] : chips;
  return { warnings: all.length ? all : undefined };
}

/** Which delta-ideas tab opens first: the direction that moves delta toward the band's middle. */
export function deltaIdeasFirst(d: ManageDeltaIdeas): "add" | "cut" {
  if (d.band === null || d.bwd === null) return "add";
  return d.bwd < (d.band[0] + d.band[1]) / 2 ? "add" : "cut";
}

/**
 * The direction card's ideas, one direction at a time: what drives delta, every roll that moves it that
 * way without closing anything (and all of them together), then a new spread as the fallback. Every
 * figure is manage's (`deltaideas.py`).
 */
export function DeltaIdeasBody({ d, direction }: { d: ManageDeltaIdeas; direction: "add" | "cut" }) {
  const bench = d.benchmark ?? "SPY";
  const ideas = d[direction];
  const together = d.together[direction];
  return (
    <>
      <p className="muted pf-caption" style={{ marginTop: 0 }}>
        delta {signed(d.bwd)} {bench} sh
        {d.band ? `, band ${signed(d.band[0])} to ${signed(d.band[1])} (${d.inside ? "inside" : "outside"})` : ""} · priced at mid, which is
        not a fill · nothing is placed
      </p>
      {d.error ? <p className="muted">{d.error}</p> : null}
      {d.drivers.length ? (
        <>
          <h3 className="pf-ideas-title">what drives it</h3>
          <ul className="pf-targets">
            {d.drivers.map((r) => (
              <li key={r.tradeId ?? r.underlying}>
                <span>
                  <strong>{r.underlying}</strong> {r.shape ?? ""} · {r.reason}
                </span>
                <span className="num">{signed(r.bwd)} sh</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <h3 className="pf-ideas-title" style={{ marginTop: "1rem" }}>
        {direction === "add" ? "to add delta" : "to cut delta"}
      </h3>
      {together ? (
        <p className="pf-hint">
          <span className="chip">together</span>
          <span>
            every roll here moves delta {signed(together.bwdChange)} to <strong>{signed(together.afterBwd)} sh</strong> for{" "}
            {fmtCash(together.cash)}
          </span>
        </p>
      ) : null}
      <TradeCards
        models={ideas.map((i) => deltaIdeaModel(i, d.benchmark))}
        empty={`Nothing held, and no spread on the hedge chain, moves delta ${direction === "add" ? "up" : "down"} for a credit.`}
      />
      {d.unquoted.map((u) => (
        <p key={u.tradeId ?? u.underlying} className="muted pf-caption">
          <strong>{u.underlying}</strong> · {u.why}
        </p>
      ))}
    </>
  );
}

/** The sized hedges as trade cards, under the line saying what they are for. */
export function HedgeBody({ p }: { p: ManagePortfolio }) {
  const h = p.hedges;
  if (!h) return null;
  return (
    <>
      <p className="muted pf-caption" style={{ marginTop: 0 }}>
        delta {signed(p.bwd)} sh, needs {signed(h.need)} to reach {signed(h.target)} · {h.root ?? "—"} {h.expiration ?? ""}
        {h.dte !== null ? ` (${h.dte} days)` : ""} · priced at mid, which is not a fill · nothing is placed
      </p>
      {h.error ? (
        <p className="muted">{h.error}</p>
      ) : (
        <>
          {h.suggestions
            .filter((s) => s.error)
            .map((s) => (
              <p key={s.kind} className="muted">
                <strong>{s.structure ?? s.kind}</strong> · {s.error}
              </p>
            ))}
          <TradeCards models={h.suggestions.filter((s) => !s.error).map((s) => hedgeModel(s, h))} />
        </>
      )}
    </>
  );
}

/** One limit as the room card lists it. `past` is manage's judgment that the figure is outside it;
 *  `note` is its quieter word (near the limit, or no figure to judge). */
export interface RoomRow {
  /** The measure's id, manage's own where it is one of its limits. */
  id: string;
  label: string;
  now: string;
  allowed: string;
  past: boolean;
  note: string | null;
  /** The person's own limit, not a band or a cap of the ruleset. */
  yours: boolean;
}

function byBand(id: string, label: string, now: string, allowed: string, inside: boolean | null): RoomRow {
  return { id, label, now, allowed, past: inside === false, note: inside === null ? "no reading" : null, yours: false };
}

/** A cash account's parts of buying power, each judged by its own band. The stress is left to `limits`
 *  where the evaluation lists it there. */
export function cashRoomRows(p: ManagePortfolio, limits: ManageLimits | null = null): RoomRow[] {
  const b = p.bands;
  if (!b || b.buyingPower?.basis !== "cash") return [];
  // Whole percents, or more places where a figure would print the same as the bound it is past.
  const shares = (value: number | null, bound: number | null) => {
    const x = (v: number | null) => (v === null ? null : v * 100);
    const places = placesApart(x(value), [x(bound)], 0);
    const word = (v: number | null) => (v === null ? "—" : `${v.toFixed(places)}%`.replace("-", "−"));
    return { now: word(x(value)), bound: word(x(bound)) };
  };
  const rows: RoomRow[] = [];
  if (b.stockExposure) {
    const x = b.stockExposure;
    const at = shares(x.value, x.high);
    rows.push(byBand("stock_exposure", "stock: short puts at strike, and shares", at.now, `up to ${at.bound}`, x.inside));
  }
  if (b.spreadRisk) {
    const x = b.spreadRisk;
    const at = shares(x.value, x.high);
    rows.push(byBand("spread_risk", "spreads, the most they can lose", at.now, `up to ${at.bound}`, x.inside));
  }
  const s = b.cashStress;
  if (s && !limits?.rows.some((r) => r.id === "stress")) {
    const shock = s.move === null ? "fall" : `${p.benchmark ?? "SPY"} ${s.move > 0 ? "+" : "−"}${Math.abs(Math.round(s.move * 100))}%`;
    const vol = s.ivShift === null ? "" : `, IV +${Math.round(s.ivShift * 100)}`;
    const at = shares(s.value, s.low);
    rows.push(byBand("stress", `${shock}${vol}`, at.now, `${at.bound} or better`, s.inside));
  }
  return rows;
}

/** A limit's label without the divisor its percentage already says: "one name's worst case, KO". */
function limitLabel(label: string): string {
  return label.replace(" / net liq", "").replace(/ \(([^)]+)\)$/, ", $1");
}

/** Your limits, those with one set, as the room card's rows. Buying power is the card's own figure, so
 *  its limit is a row only where it is not the `cap` the card already sets it against. */
function limitRoomRows(limits: ManageLimits | null, cap: number | null): RoomRow[] {
  return (limits?.rows ?? [])
    .filter((r) => (r.low !== null || r.high !== null) && (r.id !== "buying_power" || Math.abs((r.high ?? 0) - (cap ?? 0)) > 1e-9))
    .map((r) => ({
      id: r.id,
      label: limitLabel(r.label),
      now: limitValue(r),
      allowed: limitText(r),
      past: r.state === "over" || r.state === "under",
      note: r.state === "near" || r.state === "unknown" ? r.state : null,
      yours: r.source === "yours",
    }));
}

/** Every limit the room card lists, the ones past it first. */
export function roomRows(p: ManagePortfolio, limits: ManageLimits | null): RoomRow[] {
  const rows = [...cashRoomRows(p, limits), ...limitRoomRows(limits, p.bands?.buyingPower?.high ?? null)];
  return [...rows.filter((r) => r.past), ...rows.filter((r) => !r.past)];
}

/**
 * Room to act: buying power used against its cap, then every limit in a table: the measure, where it is
 * and what is allowed, the ones past their limit first and the only ones in amber. On a cash account
 * the parts its buying power is judged in are rows too. The full list and the ruleset open from it.
 */
export function RoomCard({ p, limits }: { p: ManagePortfolio; limits: ManageLimits | null }) {
  const band = p.bands?.buyingPower ?? null;
  const cash = band?.basis === "cash";
  const pctBand = band ? asPercent(band) : null;
  const places = placesApart(pctBand?.value ?? null, [pctBand?.high ?? null], 0);
  const cap = pctBand?.high == null ? null : `${pctBand.high.toFixed(places)}%`;
  const used = band?.value ?? p.buyingPowerUsedPct;
  const listed = roomRows(p, limits);
  const unset = (limits?.rows ?? []).filter((r) => r.id !== "buying_power" && r.low === null && r.high === null).length;
  const past = listed.filter((r) => r.past).length + (band?.inside === false ? 1 : 0);
  const chips = [
    ...(past > 0
      ? [
          <span key="past" className="chip chip-warn">
            {past} outside
          </span>,
        ]
      : []),
    ...guidanceChips(p, "room"),
  ];
  const full = Math.max(pctBand?.value ?? 0, pctBand?.high ?? 0) > 100 ? undefined : 100;
  return (
    <Card title="Room to act" collapseKey="room to act" className="pa-at-room" help={ROOM_HELP} warnings={chips.length ? chips : undefined}>
      <Lead value={used === null ? "—" : `${(used * 100).toFixed(places)}%`} unit="of net liq used">
        {cap === null
          ? "no VIX reading, so no cap to set it against"
          : `${band?.inside == null ? "against" : band.inside ? "under" : "over"} the ${cap} cap ${
              cash ? "for a cash account, 0DTE included" : band?.vix != null ? `at VIX ${band.vix.toFixed(1)}` : ""
            }`.trimEnd()}
      </Lead>
      {pctBand && cap !== null ? (
        <BandLine
          band={pctBand}
          label="buying power, percent of net liq used"
          signedScale={false}
          reach={full}
          fmt={(v) => `${v.toFixed(places)}%`}
          highTick={`${cap} cap`}
        />
      ) : null}
      {listed.length > 0 ? (
        <table className="pa-limits">
          <thead>
            <tr>
              <th scope="col">Your limits</th>
              <th scope="col">Now</th>
              <th scope="col">Allowed</th>
              <th scope="col">
                <span className="visually-hidden">State</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {listed.map((r) => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                <td>{r.now}</td>
                <td className="pa-allowed">{r.allowed}</td>
                <td className="pa-state">
                  {r.past ? <span className="chip chip-warn">outside</span> : r.note ? <span className="chip muted">{r.note}</span> : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <BoxButtons>
        <BoxButton id="overTime">Over time</BoxButton>
        {unset > 0 ? <BoxButton id="limits">{unset} with no limit set</BoxButton> : null}
        <BoxButton id="limits">Your limits and ruleset</BoxButton>
      </BoxButtons>
    </Card>
  );
}

/* ---------------------------------------------------------------- each card's help (behind its ?) */

export const INCOME_HELP: CardHelpContent = {
  title: "Reading income",
  body: (
    <>
      <HelpSection title="The line">
        <p>
          Theta as a share of net liq per day, against the theta band. The band reads theta without the legs about to expire, so a leg's
          last days do not make the book look better paid than it is.
        </p>
      </HelpSection>
      <HelpSection title="The target">
        <p>
          Theta against the premium pace's target, a share of net liq per day. The months collected and kept are under premium by month.
        </p>
      </HelpSection>
      <HelpSection title="More is not more edge">
        <p>Theta is paid for by gamma: a book earning more per day is also short more movement.</p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};

/** Direction's help, naming what its band is scaled by today. */
export function directionHelp(p: ManagePortfolio): CardHelpContent {
  const basis = p.bands?.delta.basis ?? null;
  return {
    title: "Reading direction",
    body: (
      <>
        <HelpSection title="The line">
          <p>
            Beta-weighted delta: each position's delta times its name's beta, in {p.benchmark ?? "SPY"} shares, using the broker's beta.
            Long and short carry no color, since neither is a verdict.
          </p>
        </HelpSection>
        <HelpSection title="The band">
          <p>
            {basis === "theta"
              ? "Scaled by theta, so a book paid more may lean further."
              : "Scaled by net liq: its floor, used when there is too little theta to scale by."}{" "}
            Amber comes only from manage's own in/out flag, never from where the marker sits.
          </p>
        </HelpSection>
        <HelpSection title="Times the account">
          <p>
            The same delta as a multiple of the account: beta-weighted delta times the {p.benchmark ?? "SPY"} price, over net liq. +1.00×
            moves like an account held all in {p.benchmark ?? "SPY"}, at any account size, so a 1% move is about 1% of net liq. The band is
            stated the same way beside it.
          </p>
        </HelpSection>
        <HelpSection title="Ideas">
          <p>
            What drives delta, and the rolls that move it either way without closing anything: a time spread's weekly short about to expire
            rolled to another strike, or a condor's untested side moved toward the money. Each is priced at mid with the delta it moves, its
            credit and buying power, and flags where it goes against your ruleset or sizing. A new spread comes last. Worked out inside the
            band as well as outside.
          </p>
        </HelpSection>
        <HelpSection title="The hedge line">
          <p>While delta is outside its band, manage sizes a hedge; its headline shows here and the cards open under a hedge, sized.</p>
        </HelpSection>
        <GuideLink to="/help/live#portfolio" />
      </>
    ),
  };
}

export const STRESS_HELP: CardHelpContent = {
  title: "Reading if the market moves",
  body: (
    <>
      <HelpSection title="The shocks">
        <p>
          The whole book repriced with the benchmark down and up, each name moved by its beta, its IV and time held still. A model, not a
          forecast.
        </p>
      </HelpSection>
      <HelpSection title="Names apart">
        <p>
          The shocks move every name together, so a bullish trade on one name and a bearish one on another always cancel there. Here each
          name moves against its own position at once, by its own implied move: what the book loses on the day names stop moving together. A
          deliberate worst case; hover it for the worst names.
        </p>
      </HelpSection>
      <HelpSection title="Break-even move">
        <p>
          The move in a day at which a day's theta is gone (short gamma), or that the book needs to earn its theta back (long gamma). Hover
          it for the implied and realized moves.
        </p>
      </HelpSection>
      <HelpSection title="The graph">
        <p>The book's P&L across moves, now and at the nearest expiry. The full graph, with every figure on hover, is under risk graph.</p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};

export function contributionHelp(figure: "bwd" | "theta"): CardHelpContent {
  return {
    title: figure === "bwd" ? "Where the delta comes from" : "Where the theta comes from",
    body: (
      <>
        <HelpSection title="The bars">
          <p>
            {figure === "bwd"
              ? "Each name's beta-weighted delta, biggest first. A ⚠, and the beta check chip, mark a name whose broker beta disagrees with its own correlation, so its delta may be misstated."
              : "Each name's theta per day, biggest first, without the legs about to expire."}
          </p>
        </HelpSection>
        <HelpSection title="Others">
          <p>The names past the first five are summed into one row, so the rows add up to the book. Every name opens under every name.</p>
        </HelpSection>
        <HelpSection title="Against the broker's model">
          <p>Our figures beside the same sums on the broker's own greeks; its link carries the gap.</p>
        </HelpSection>
      </>
    ),
  };
}

export const ROOM_HELP: CardHelpContent = {
  title: "Reading room to act",
  body: (
    <>
      <HelpSection title="The line">
        <p>
          Buying power used as a share of net liq. On margin the cap rises with VIX, since premium is richer then, and less room means less
          to adjust with when the market moves.
        </p>
        <p>
          A cash account or IRA holds each short put's full strike and each spread's most it can lose, and neither grows when the market
          moves, so it has a flat total cap that keeps cash free to sell after a volatility spike. It is judged in parts under the line: the
          stock the short puts and shares amount to, what the spreads can lose, and a fall with volatility up.
        </p>
        <p>Net liq and buying power are the whole account&apos;s, so they include 0DTE trades the greeks leave out.</p>
      </HelpSection>
      <HelpSection title="Your limits">
        <p>
          Each measure, where it is now and what is allowed, the ones past their limit first and in amber. A measure with no limit set is
          left to the full list, which opens with the ruleset under your limits and ruleset.
        </p>
      </HelpSection>
      <GuideLink to="/help/live#portfolio" />
    </>
  ),
};
