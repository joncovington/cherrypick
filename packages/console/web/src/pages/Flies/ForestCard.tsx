import { useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { TradingMode } from "@console/shared";
import { useQuote } from "../../lib/useQuote";
import { fmtMoney } from "../../components/DataTable";
import { fliesQuery, type FliesFilter, getJson } from "../../lib/api";
import { AXIS_MUTED } from "../../components/Charts";
import { ARM_COLORS, SPOT_COLOR } from "../../components/chart/tokens";
import { niceTicks } from "../../components/chart/scales";
import { SpotMarker, HoverReadout } from "../../components/chart/Tooltip";
import { useHoverX } from "../../components/chart/useHoverX";
import { useMeasure } from "../../lib/useMeasure";
import { Card } from "../../components/DataTable";
import { HelpSection, type CardHelpContent } from "../../components/CardHelp";
import { FilterGroup, FilterSortButton, FilterSortPanel, FilterSummary, FilterSwitch } from "../../components/FilterSort";
import { ChoiceGroup, FliesLayout, TabLink } from "./FliesFilter";
import { Section } from "../../components/Section";
import { CHART_GRID, CHART_GRID_STRONG } from "../../components/Charts";
import { extendFlat, visibleYRange } from "../../components/chart/payoffWindow";

interface StructureCurve {
  kind: string;
  side: string;
  center: number;
  stranded: boolean;
  pnl: number[];
}

interface BookFloor {
  worst: number;
  worstAt: number | null;
  worstTail: "below" | "above" | null;
  /** Every separate stretch at the worst, low to high; absent on a payload older than the field. */
  worstPlaces?: Array<{ lo: number; hi: number; tail: "below" | "above" | null }>;
  floorHolds: boolean;
  locked: boolean;
  band: [number, number] | null;
  bandOpen: { below: boolean; above: boolean };
  bands: Array<[number, number]>;
  /** Whether the lowest zone runs off the scan grid below, and the highest off it above. */
  bandsOpen: { below: boolean; above: boolean };
  unboundedBelow: boolean;
}

interface PayoffCurve {
  empty: boolean;
  positions: number;
  prices: number[];
  pnl: number[];
  structures: StructureCurve[];
  centers: number[];
  wing: number;
  floor: BookFloor;
}

interface Forest {
  mode: TradingMode;
  tradeDate: string | null;
  /** The day's traded underlying — drives the live-spot subscription. */
  symbol: string | null;
  /** `history`: flies' config no longer holds the arm (`core.registry`); false where it cannot say. */
  arms: Array<{ arm: string; curve: PayoffCurve; history: boolean }>;
  settlement: { price: number; source: string | null } | null;
  lastTickSpot: number | null;
}

function useForest(mode: TradingMode, filter: FliesFilter) {
  return useQuery<Forest>({
    queryKey: ["flies-forest", mode, filter],
    queryFn: async () => {
      return getJson<Forest>(`/api/flies/forest?${fliesQuery(mode, filter)}`);
    },
    refetchInterval: 30_000,
  });
}

/** Nearest grid index to a price. */
function nearestIndex(prices: number[], price: number): number {
  let best = 0;
  prices.forEach((p, i) => {
    if (Math.abs(p - price) < Math.abs(prices[best]! - price)) best = i;
  });
  return best;
}

/**
 * Each arm whose curve equals an earlier arm's point for point (a past experiment's book before it
 * diverged), mapped to the arm it is identical to. It is drawn dashed and named as identical, so a
 * line hidden under another line is never mistaken for a missing one, or for a divergence that has
 * not happened. An arm the config no longer holds is always the twin, never the base, whatever order
 * the arms sort in; with several experiments on one base (2026-09-17) each is named as the base's
 * twin, never as each other's, because twins are only ever matched against arms that are not twins.
 * Where the config cannot say, nothing is history and the first in name order is the base.
 */
export function twinsOf(arms: Forest["arms"]): Map<string, string> {
  const twinOf = new Map<string, string>();
  const bases = [...arms].sort((a, b) => Number(a.history) - Number(b.history));
  bases.forEach((a, i) => {
    const base = bases.slice(0, i).find((b) => !twinOf.has(b.arm) && sameCurve(a.curve, b.curve));
    if (base !== undefined) twinOf.set(a.arm, base.arm);
  });
  return twinOf;
}

/**
 * The floor sentence, without the arm name (rendered beside it in the arm's own colour). It says
 * only what the floor actually knows: a band that runs off the scan grid is open on that side,
 * not bounded there; a flat worst case is "at or below" its inner end, not at an arbitrary grid
 * point; and a book whose worst equals its best is locked — nothing price does can change it.
 */
export function floorSentence(c: PayoffCurve): string {
  const f = c.floor;
  if (c.empty) return "no positions";
  if (f.locked) return `locked at ${fmtMoney(f.worst)} at every price — nothing price does can change this book`;
  if (f.floorHolds) return `floor holds everywhere; worst case ${fmtMoney(f.worst)}`;
  let worst = `worst case ${fmtMoney(f.worst)}`;
  // Every place the worst is reached, not one of them: a stranded vertical's low and a tail are
  // routinely the same dollar figure, and naming only one reads as "safe everywhere else".
  const places = (f.worstPlaces ?? []).map((w) => {
    if (w.tail === "below") return `at or below ${w.hi.toFixed(0)}`;
    if (w.tail === "above") return `at or above ${w.lo.toFixed(0)}`;
    const lo = w.lo.toFixed(0);
    const hi = w.hi.toFixed(0);
    return lo === hi ? `at ${lo}` : `from ${lo} to ${hi}`;
  });
  if (places.length > 0) {
    worst += ` ${places.length > 1 ? `${places.slice(0, -1).join(", ")} and ${places[places.length - 1]!}` : places[0]!}`;
  } else if (f.worstAt !== null) {
    const at = f.worstAt.toFixed(0);
    worst += f.worstTail === "below" ? ` at or below ${at}` : f.worstTail === "above" ? ` at or above ${at}` : ` at ${at}`;
  }
  if (f.band === null) return `${worst}; negative everywhere.`;
  // Several separate windows. `band` is only the one around the price, so describing it alone and
  // calling the rest "outside that band" named the other windows as losses -- on 2026-09-23 that
  // was three profitable windows out of four. Every window is listed, an end the scan ran off is
  // named as open rather than as an edge, and the losses are placed where they actually are.
  if (f.bands.length > 1) {
    const last = f.bands.length - 1;
    const windows = f.bands.map(([a, b], i) =>
      i === 0 && f.bandsOpen.below
        ? `below ${b.toFixed(0)}`
        : i === last && f.bandsOpen.above
          ? `above ${a.toFixed(0)}`
          : `${a.toFixed(0)}–${b.toFixed(0)}`,
    );
    const losses = ["between them"];
    if (!f.bandsOpen.below) losses.push(`below ${f.bands[0]![0].toFixed(0)}`);
    if (!f.bandsOpen.above) losses.push(`above ${f.bands[last]![1].toFixed(0)}`);
    const where = losses.length > 1 ? `${losses.slice(0, -1).join(", ")} and ${losses[losses.length - 1]}` : losses[0];
    return `${worst}, profitable only in ${f.bands.length} separate windows (${windows.join(", ")}), and loses ${where}.`;
  }
  const [lo, hi] = f.band;
  const where = f.bandOpen.above
    ? `profitable from ${lo.toFixed(0)} upward`
    : f.bandOpen.below
      ? `profitable up to ${hi.toFixed(0)}`
      : `profitable between ${lo.toFixed(0)} and ${hi.toFixed(0)}`;
  const outside = f.unboundedBelow ? "loses outside that band" : "bounded outside that band";
  return `${worst}, ${where}, and ${outside}.`;
}

const money0 = (w: string) => (Number(w) >= 1000 ? `$${Number(w) / 1000}k` : `$${w}`);

export const FOREST_HELP: CardHelpContent = {
  title: "Reading the forest",
  body: (
    <>
      <HelpSection title="The curves">
        <p>
          One curve per arm: what its book pays at expiry across the price. The dashed lines mark the centres, and the amber line is spot
          now or, once the day has settled, the settlement print that decided every payoff. A single arm is filled green above zero and red
          below it. An arm drawn dashed is identical to an earlier one, point for point.
        </p>
      </HelpSection>
      <HelpSection title="The window">
        <p>
          The price window is centred on the books' own centres, padded by at least the widest wing, with spot always kept inside; the x
          width is a minimum. The y range is fitted to what is visible, and the range you pick is a per-side minimum.
        </p>
      </HelpSection>
      <HelpSection title="Structures">
        <p>On a single arm, each completed fly and each stranded vertical can be drawn on its own, under the book's sum.</p>
      </HelpSection>
    </>
  ),
};

const X_WIDTHS = ["auto", "50", "100", "500", "1000"] as const;
const Y_WIDTHS = ["auto", "250", "500", "1000", "5000"] as const;

const TENT_COLOR = "var(--pos)";
/** Orange, not red: red already means "the book loses here" in the fill. */
const STRANDED_COLOR = "var(--chart-orange)";

function structureLabel(s: StructureCurve): string {
  const shape = s.stranded ? `stranded ${s.side} vertical` : s.kind === "fly" ? `${s.side} fly` : s.kind.replace("_", " ");
  return `${shape} ${s.center.toFixed(0)}`;
}

/** Point-for-point equal curves: a past experiment's book before it diverged from its base. */
function sameCurve(a: PayoffCurve, b: PayoffCurve): boolean {
  return a.prices.length === b.prices.length && a.prices.every((p, i) => p === b.prices[i] && a.pnl[i] === b.pnl[i]);
}

/**
 * The profit forest, matching the flies dashboard's canvas rendering: x-window
 * centred on the books' own centres (width tiers are minimums, spot always
 * kept inside), y fitted to what is visible (range tiers are per-side
 * minimums), curves extended flat to the window edges, single-arm green/red
 * fill, per-arm centre dashlines, labelled spot line, hover readout, legend.
 */
export function ForestCard({
  mode,
  filter,
  variant = "full",
  height = 320,
  to,
}: {
  mode: TradingMode;
  filter: FliesFilter;
  /** `hero` drops the controls and the per-arm sentences to sit in a grid cell. */
  variant?: "full" | "hero";
  height?: number;
  /** The page that holds this payoff's detail (the hero links to the books). */
  to?: string;
}) {
  const { data, isLoading } = useForest(mode, filter);
  const [xwidth, setXwidth] = useState<(typeof X_WIDTHS)[number]>("auto");
  const [ywidth, setYwidth] = useState<(typeof Y_WIDTHS)[number]>("auto");
  const [showParts, setShowParts] = useState(true);
  const [panel, setPanel] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  // The chart is drawn at its container's width rather than at a fixed 1150 that scales: at a
  // third of the page the 9px axis labels would render at 3px, and `niceTicks` would be spacing
  // ticks for a width this chart does not have. 1150 remains the fallback, which is what a server
  // render and the first paint before the observer fires both get.
  const [hostRef, width] = useMeasure<HTMLDivElement>(1150);
  // Two of these can be on one page now (the session hero and the forest tab), and a duplicate
  // clip-path id would have the first one's rect clipping the second one's plot.
  const clipId = useId();
  const pad = { l: 62, r: 12, t: 20, b: 26 };
  const { fx: hoverX, onMouseMove: onHoverMove, onMouseLeave: onHoverLeave } = useHoverX(width, pad.l, pad.r);
  // Subscribe the day's actual underlying (SPX days must not show an XSP
  // quote); no symbol on file → no live spot line rather than a wrong-scale one.
  const symbol = data?.symbol ?? null;
  const quote = useQuote(symbol ?? "");
  const liveSpot = quote?.last ?? (quote?.bid !== undefined && quote?.ask !== undefined ? (quote.bid + quote.ask) / 2 : null);

  // A settled day marks the SETTLEMENT print (the number that decided every
  // payoff); only an unsettled current day marks the live spot.
  const settled = data?.settlement ?? null;
  const spot = settled !== null ? settled.price : liveSpot;
  const spotTag = settled !== null ? "settled" : "spot";

  const allArms = data?.arms ?? [];
  const shown = allArms.filter((a) => !a.curve.empty && a.curve.prices.length > 0);
  const colorOf = (arm: string) => ARM_COLORS[allArms.findIndex((a) => a.arm === arm) % ARM_COLORS.length]!;
  const twinOf = twinsOf(shown);
  // Per-structure overlay only on a single arm: the point is to read one book's flat sum back
  // into its tents and its stranded verticals, and several arms' parts on top of each other
  // would say nothing.
  const parts = shown.length === 1 && showParts ? shown[0]!.curve.structures : [];

  let body = null;
  let legendRow = null;
  if (shown.length > 0) {
    // X window: the day's traded CENTRES padded by at least the widest wing in view, so no
    // tent is ever cut mid-slope, and stretched to keep spot (or the settlement print)
    // inside — a spot line the chart can't show is worse than a wider window when price
    // walks away from the structures.
    let cMin = Infinity;
    let cMax = -Infinity;
    let maxWing = 0;
    for (const a of shown) {
      const anchors = a.curve.centers.length > 0 ? a.curve.centers : a.curve.prices;
      for (const k of anchors) {
        cMin = Math.min(cMin, k);
        cMax = Math.max(cMax, k);
      }
      maxWing = Math.max(maxWing, a.curve.wing);
    }
    if (spot !== null) {
      cMin = Math.min(cMin, spot);
      cMax = Math.max(cMax, spot);
    }
    const buffer = Math.max(maxWing, (cMax - cMin) * 0.08, 3);
    const mid = (cMin + cMax) / 2;
    const naturalHalf = (cMax - cMin) / 2 + buffer;
    const half = xwidth === "auto" ? naturalHalf : Math.max(Number(xwidth) / 2, naturalHalf);
    const xMin = mid - half;
    const xMax = mid + half;

    // Y fits the visible range; a fixed tier is a per-side minimum. The structure overlay is
    // part of that range when shown: a locked book is a flat line whose parts are the whole
    // story, and fitting y to the line alone would clip every one of them to nothing.
    let yLo = 0;
    let yHi = 0;
    for (const a of shown) {
      const r = visibleYRange(a.curve.prices, a.curve.pnl, xMin, xMax);
      yLo = Math.min(yLo, r.min);
      yHi = Math.max(yHi, r.max);
    }
    for (const s of parts) {
      const r = visibleYRange(shown[0]!.curve.prices, s.pnl, xMin, xMax);
      yLo = Math.min(yLo, r.min);
      yHi = Math.max(yHi, r.max);
    }
    if (ywidth !== "auto") {
      yLo = Math.min(yLo, -Number(ywidth));
      yHi = Math.max(yHi, Number(ywidth));
    }
    const span = yHi - yLo || 1;
    const yMin = yLo - span * 0.1;
    const yMax = yHi + span * 0.1;

    const X = (v: number) => pad.l + ((v - xMin) / (xMax - xMin || 1)) * (width - pad.l - pad.r);
    const Y = (v: number) => height - pad.b - ((v - yMin) / (yMax - yMin || 1)) * (height - pad.t - pad.b);
    const zero = Y(0);
    const plotTop = pad.t;
    const plotBottom = height - pad.b;

    const hoverPrice = hoverX !== null ? xMin + ((hoverX - pad.l) / (width - pad.l - pad.r)) * (xMax - xMin) : null;

    body = (
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="profit forest"
        style={{ width: "100%", height: "auto", display: "block" }}
        onMouseMove={onHoverMove}
        onMouseLeave={onHoverLeave}
      >
        <defs>
          <clipPath id={clipId}>
            <rect x={pad.l} y={plotTop} width={width - pad.l - pad.r} height={plotBottom - plotTop} />
          </clipPath>
        </defs>
        {/* grid + ticks */}
        {niceTicks(yMin, yMax, 5).map((v) => (
          <g key={`y${v}`}>
            <line x1={pad.l} y1={Y(v)} x2={width - pad.r} y2={Y(v)} stroke={Math.abs(v) < 1e-9 ? CHART_GRID_STRONG : CHART_GRID} />
            <text x={4} y={Y(v) + 3} fontSize={9} fill={AXIS_MUTED} fontFamily="Consolas, monospace">
              {fmtMoney(v)}
            </text>
          </g>
        ))}
        {niceTicks(xMin, xMax, 6).map((v) => (
          <g key={`x${v}`}>
            <line x1={X(v)} y1={pad.t} x2={X(v)} y2={height - pad.b} stroke={CHART_GRID} />
            {/* a tick label under the axis title would collide with it — the gridline still shows */}
            {X(v) < width - pad.r - 64 && (
              <text x={X(v)} y={height - 8} fontSize={9} fill={AXIS_MUTED} textAnchor="middle" fontFamily="Consolas, monospace">
                {v.toFixed(0)}
              </text>
            )}
          </g>
        ))}
        <text x={width - pad.r} y={height - 8} fontSize={9} fill={AXIS_MUTED} textAnchor="end">
          Strike Price
        </text>
        <text
          x={10}
          y={pad.t + (height - pad.t - pad.b) / 2}
          fontSize={9}
          fill={AXIS_MUTED}
          textAnchor="middle"
          transform={`rotate(-90 10 ${pad.t + (height - pad.t - pad.b) / 2})`}
        >
          P&L ($)
        </text>

        {/* single-arm green/red fill — the "cannot lose here" claim */}
        {shown.length === 1 &&
          (() => {
            const c = shown[0]!.curve;
            const { xs, ys } = extendFlat(c.prices, c.pnl, xMin, xMax);
            const poly = (sign: 1 | -1, fill: string) => {
              const pts = [
                `${X(xs[0]!).toFixed(1)},${zero.toFixed(1)}`,
                ...xs.map((x, i) => `${X(x).toFixed(1)},${Y(sign > 0 ? Math.max(ys[i]!, 0) : Math.min(ys[i]!, 0)).toFixed(1)}`),
                `${X(xs[xs.length - 1]!).toFixed(1)},${zero.toFixed(1)}`,
              ];
              return <polygon key={sign} points={pts.join(" ")} fill={fill} />;
            };
            return (
              <>
                {poly(1, "color-mix(in srgb, var(--pos) 28%, transparent)")}
                {poly(-1, "color-mix(in srgb, var(--neg) 24%, transparent)")}
              </>
            );
          })()}

        {/* per-structure overlay: each tent and each stranded vertical on its own, under the book
            sum, clipped to the plot and labelled at its centre so a dashed line can be read back
            to a position without guessing */}
        {parts.length > 0 && (
          <g clipPath={`url(#${clipId})`}>
            {parts.map((s, i) => {
              const prices = shown[0]!.curve.prices;
              const { xs, ys } = extendFlat(prices, s.pnl, xMin, xMax);
              const color = s.stranded ? STRANDED_COLOR : TENT_COLOR;
              const atCenter = s.pnl[nearestIndex(prices, s.center)]!;
              const labelY = Math.max(plotTop + 9, Math.min(plotBottom - 3, Y(atCenter) - 5));
              return (
                <g key={`part-${i}`}>
                  <polyline
                    points={xs.map((x, j) => `${X(x).toFixed(1)},${Y(ys[j]!).toFixed(1)}`).join(" ")}
                    fill="none"
                    stroke={color}
                    strokeWidth={s.stranded ? 1.3 : 1}
                    strokeDasharray="4 2"
                    opacity={0.85}
                  />
                  {s.center >= xMin && s.center <= xMax && (
                    <text x={X(s.center) + 3} y={labelY} fontSize={8.5} fill={color} opacity={0.9} fontFamily="Consolas, monospace">
                      {structureLabel(s)}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        )}

        {/* centre dashlines + curves */}
        {shown.map((a) => (
          <g key={a.arm}>
            {a.curve.centers.map((k) =>
              k >= xMin && k <= xMax ? (
                <line
                  key={k}
                  x1={X(k)}
                  y1={pad.t}
                  x2={X(k)}
                  y2={height - pad.b}
                  stroke={colorOf(a.arm)}
                  strokeDasharray="3 3"
                  opacity={0.35}
                />
              ) : null,
            )}
            {(() => {
              const { xs, ys } = extendFlat(a.curve.prices, a.curve.pnl, xMin, xMax);
              const twin = twinOf.has(a.arm);
              return (
                <polyline
                  points={xs.map((x, i) => `${X(x).toFixed(1)},${Y(ys[i]!).toFixed(1)}`).join(" ")}
                  fill="none"
                  stroke={colorOf(a.arm)}
                  strokeWidth={shown.length === 1 ? 1.8 : 1.4}
                  strokeDasharray={twin ? "6 4" : undefined}
                />
              );
            })()}
          </g>
        ))}

        {/* spot/settlement line: solid amber with an outlined amber tag at the top */}
        {spot !== null && spot >= xMin && spot <= xMax && (
          <SpotMarker
            x={X(spot)}
            label={`${spotTag} ${spot.toFixed(2)}`}
            top={pad.t}
            bottom={height - pad.b}
            left={pad.l}
            right={pad.r}
            width={width}
          />
        )}

        {/* hover crosshair + readout */}
        {hoverX !== null && hoverPrice !== null && (
          <>
            <line x1={hoverX} y1={pad.t} x2={hoverX} y2={height - pad.b} stroke={CHART_GRID_STRONG} />
            <HoverReadout
              x={hoverX}
              width={width}
              lines={[
                `at ${hoverPrice.toFixed(0)}`,
                ...shown.map((a) => `${a.arm}  ${fmtMoney(a.curve.pnl[nearestIndex(a.curve.prices, hoverPrice)]!)}`),
                ...parts.map((s) => `  ${structureLabel(s)}  ${fmtMoney(s.pnl[nearestIndex(shown[0]!.curve.prices, hoverPrice)]!)}`),
              ]}
              lineColor={(i) => {
                if (i === 0) return "var(--text)";
                if (i <= shown.length) return colorOf(shown[i - 1]!.arm);
                return parts[i - 1 - shown.length]!.stranded ? STRANDED_COLOR : TENT_COLOR;
              }}
            />
          </>
        )}
      </svg>
    );

    legendRow = (
      <div className="forest-legend">
        {shown.map((a) => {
          const twin = twinOf.get(a.arm);
          return (
            <span key={a.arm}>
              <i
                className={twin !== undefined ? "forest-dash" : undefined}
                style={twin !== undefined ? { color: colorOf(a.arm) } : { background: colorOf(a.arm) }}
              />{" "}
              {a.arm}
              {twin !== undefined && <span className="muted"> (identical to {twin})</span>}
            </span>
          );
        })}
        {parts.length > 0 && (
          <>
            <span>
              <i className="forest-dash" style={{ color: TENT_COLOR }} /> completed flies
            </span>
            <span>
              <i className="forest-dash" style={{ color: STRANDED_COLOR }} /> stranded verticals
            </span>
          </>
        )}
        <span>
          <i className="forest-dash" style={{ background: AXIS_MUTED }} /> centres
        </span>
        <span>
          <i style={{ background: SPOT_COLOR }} /> {settled !== null ? "settlement" : "spot now"}
        </span>
      </div>
    );
  }

  // The measured element wraps the chart rather than being the card, so the width read is the
  // plot's own and not the card's padding box.
  const chart = (
    <div ref={hostRef} className="forest-host">
      {body}
    </div>
  );

  const sentences = (
    <div style={{ marginTop: "0.5rem" }}>
      {shown.map((a) => (
        <p key={a.arm} className="muted" style={{ margin: "0.15rem 0", fontSize: 12 }}>
          <span className={a.curve.floor.floorHolds ? "pnl-pos" : "pnl-neg"}>●</span> <span style={{ color: colorOf(a.arm) }}>{a.arm}</span>
          {twinOf.has(a.arm) ? <span className="muted"> (identical to {twinOf.get(a.arm)})</span> : null} — {floorSentence(a.curve)}
        </p>
      ))}
      {settled !== null && (
        <p className="muted" style={{ margin: "0.15rem 0", fontSize: 12 }}>
          Settled at <strong>{settled.price.toFixed(2)}</strong>
          {settled.source !== null ? ` (${settled.source.replace(/_/g, " ")})` : ""}
          {data?.lastTickSpot != null &&
            ` — last intraday tick was ${data.lastTickSpot.toFixed(2)}, ${Math.abs(data.lastTickSpot - settled.price).toFixed(2)} ${data.lastTickSpot >= settled.price ? "above" : "below"} the close.`}
        </p>
      )}
    </div>
  );

  if (variant === "hero") {
    // One arm shown means the floor sentence IS the caveat, and it is the sentence that carries
    // the price band. Several arms have several floors, which will not fit one line, so the foot
    // counts them and the forest tab keeps the sentences.
    const only = shown.length === 1 ? shown[0] : undefined;
    const holds = shown.filter((a) => a.curve.floor.floorHolds).length;
    return (
      <Card
        title="payoff at expiry"
        className="fl-w8"
        help={FOREST_HELP}
        controls={data?.tradeDate != null ? <span className="card-asof">{data.tradeDate}</span> : null}
      >
        {isLoading ? (
          <span className="skeleton skeleton-text" style={{ width: "50%" }} />
        ) : shown.length === 0 ? (
          <p className="muted">no positions on this day</p>
        ) : (
          <>
            {chart}
            {legendRow}
            <p className="muted fl-state">
              {only !== undefined
                ? `${only.arm} — ${floorSentence(only.curve)}`
                : `${String(shown.length)} arms · ${String(holds)} whose floor holds everywhere`}
            </p>
          </>
        )}
        {to !== undefined ? (
          <div className="pf-mores pf-push">
            <TabLink to={to}>the forest</TabLink>
          </div>
        ) : null}
      </Card>
    );
  }

  const changed = (xwidth !== "auto" ? 1 : 0) + (ywidth !== "auto" ? 1 : 0) + (showParts ? 0 : 1);
  const reset = () => {
    setXwidth("auto");
    setYwidth("auto");
    setShowParts(true);
  };
  return (
    <FliesLayout>
      <Section concept="dir" tag="payoff" question="What does each arm pay at expiry?">
        <Card
          title={`the profit forest${data?.tradeDate !== null && data !== undefined ? ` — ${data.tradeDate}` : ""}`}
          help={FOREST_HELP}
          controls={<FilterSortButton changed={changed} open={panel} onOpen={() => setPanel(!panel)} anchor={anchor} />}
        >
          <FilterSummary
            parts={[
              `x width ${xwidth}`,
              `y range ${ywidth === "auto" ? "auto" : money0(ywidth)}`,
              shown.length === 1 ? (showParts ? "structures shown" : "structures hidden") : "structures: single arm only",
            ]}
            changed={changed}
            onOpen={() => setPanel(true)}
            onReset={reset}
          />
          {isLoading ? (
            <span className="skeleton skeleton-text" style={{ width: "50%" }} />
          ) : shown.length === 0 ? (
            <p className="muted">no positions on this day</p>
          ) : (
            <>
              {chart}
              {legendRow}
              {sentences}
            </>
          )}
        </Card>
        <FilterSortPanel open={panel} onClose={() => setPanel(false)} onReset={reset} anchor={anchor}>
          <FilterGroup title="x width" note="the price window; spot always stays inside">
            <ChoiceGroup label="x width" value={xwidth} options={X_WIDTHS.map((w) => ({ id: w, label: w }))} onChange={setXwidth} />
          </FilterGroup>
          <FilterGroup title="y range" note="a per-side minimum, in dollars">
            <ChoiceGroup
              label="y range"
              value={ywidth}
              options={Y_WIDTHS.map((w) => ({ id: w, label: w === "auto" ? "auto" : money0(w) }))}
              onChange={setYwidth}
            />
          </FilterGroup>
          <FilterGroup title="structures">
            <FilterSwitch
              label="Show tents and stranded verticals"
              description="Each fly and each stranded vertical on its own, under the book sum"
              on={showParts}
              disabled={shown.length !== 1}
              title={shown.length === 1 ? undefined : "Single arm only: several arms' parts on top of each other would say nothing"}
              onChange={setShowParts}
            />
          </FilterGroup>
        </FilterSortPanel>
      </Section>
    </FliesLayout>
  );
}
