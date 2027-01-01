import type { ReactNode } from "react";
import type { BuilderPayoff } from "@console/shared";
import { fmtCash } from "../../lib/format";
import { Legend } from "../Earnings/EarningsParts";
import { valueAt } from "./TradeShape";

/**
 * The Builder's one graph: what the trade makes or loses at expiry. Placed by the module on real quotes it
 * is in dollars over the strikes; with no quotes to place it on, the same graph draws the rule's own shape,
 * with each leg at its distance and no money on it. Every point is the module's (`cli builder-payoff`).
 */

interface Mark {
  at: number;
  sold: boolean;
  bought: boolean;
  label: string;
}

/** The marks' labels on two rows, the second where the first would crowd the one before it (% of the width). */
function rows(xs: number[], gap: number): number[] {
  const last = [-Infinity, -Infinity];
  return xs.map((x) => {
    const row = x - last[0]! >= gap ? 0 : 1;
    last[row] = x;
    return row;
  });
}

/** One mark for each strike or position. A calendar sells and buys at one strike, so a mark can be both. */
function marks(legs: Array<{ at: number; side: number; label: string }>): Mark[] {
  const by = new Map<number, Mark>();
  for (const g of legs) {
    const m = by.get(g.at);
    by.set(g.at, { at: g.at, sold: g.side < 0 || (m?.sold ?? false), bought: g.side > 0 || (m?.bought ?? false), label: g.label });
  }
  return [...by.values()].sort((a, b) => a.at - b.at);
}

export function PayGraph({ p, stale = false }: { p: BuilderPayoff; stale?: boolean }) {
  const real = p.state === "placed" && (p.curve?.length ?? 0) > 1;
  const curve = real ? p.curve! : (p.sketch?.curve ?? []);
  if (curve.length < 2) return null;
  const at = real
    ? marks((p.legs ?? []).map((g) => ({ at: g.strike, side: g.side, label: String(g.strike) })))
    : marks((p.sketch?.legs ?? []).map((g) => ({ at: g.at, side: g.side, label: g.label })));
  const price = real ? p.spot : 0;
  const xs = curve.map((c) => c[0]);
  const ys = curve.map((c) => c[1]);
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const [top, bottom] = [Math.max(0, ...ys), Math.min(0, ...ys)];
  const X = (v: number) => (100 * (v - x0)) / (x1 - x0 || 1);
  const Y = (v: number) => 8 + (84 * (top - v)) / (top - bottom || 1);
  const line = curve.map(([a, b]) => `${X(a).toFixed(2)},${Y(b).toFixed(2)}`).join(" ");
  const zero = Y(0);
  const area = `0,${zero.toFixed(2)} ${line} 100,${zero.toFixed(2)}`;
  const level = rows(
    at.map((m) => X(m.at)),
    13,
  );
  const live = p.source?.kind === "live";
  const items: Array<[string, string]> = [];
  if (at.some((m) => m.sold)) items.push(["bld-key is-sold", "sold"]);
  if (at.some((m) => m.bought)) items.push(["bld-key is-bought", "bought"]);
  if (price !== undefined)
    items.push([
      "bld-key is-price",
      real ? `${live ? "price now" : "price then"}, ${price.toLocaleString("en-US", { maximumFractionDigits: 2 })}` : "the price",
    ]);
  const said = real
    ? `What it makes or loses at expiry, from ${fmtCash(bottom)} to ${fmtCash(top)} over the prices drawn, sold at ${words(at, true)} and bought at ${words(at, false)}`
    : "The trade's shape at expiry, each leg where its rule puts it, without money";
  return (
    <div className={stale ? "bld-pay is-stale" : "bld-pay"} aria-busy={stale}>
      <div className="bld-plot" role="img" aria-label={said}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <svg x="0" y="0" width="100" height={zero} viewBox={`0 0 100 ${zero}`} preserveAspectRatio="none">
            <polygon className="bld-up" points={area} />
          </svg>
          <svg x="0" y={zero} width="100" height={100 - zero} viewBox={`0 ${zero} 100 ${100 - zero}`} preserveAspectRatio="none">
            <polygon className="bld-down" points={area} />
          </svg>
          <line x1="0" x2="100" y1={zero} y2={zero} />
          <polyline points={line} />
        </svg>
        {price !== undefined && price >= x0 && price <= x1 && <i className="bld-price" style={{ left: `${X(price)}%` }} />}
        {at.map((m) => (
          <i
            key={m.at}
            className={["bld-leg", m.sold && (m.bought ? "is-both" : "is-sold")].filter(Boolean).join(" ")}
            style={{ left: `${X(m.at)}%`, top: `${Y(valueAt(curve, m.at))}%` }}
          />
        ))}
      </div>
      <div className={level.includes(1) ? "bld-strikes is-two" : "bld-strikes"} aria-hidden="true">
        {at.map((m, i) => (
          <span key={m.at} className={level[i] ? "is-low" : undefined} style={{ left: `${X(m.at)}%` }}>
            {m.label}
          </span>
        ))}
      </div>
      <Legend items={items} />
    </div>
  );
}

function words(at: Mark[], sold: boolean): string {
  const some = at.filter((m) => (sold ? m.sold : m.bought)).map((m) => m.label);
  return some.length ? some.join(" and ") : "no strike";
}

/* --- the strategies' shapes ------------------------------------------------------------------- */

/** Each strategy's payoff as its card draws it, on a 40 by 26 box with zero at 13: how it looks, not a price. */
const SHAPES: Record<string, string> = {
  option: "M0 20H18L40 4",
  vertical: "M0 20H14L26 6H40",
  butterfly: "M0 18H12L20 4L28 18H40",
  broken_wing: "M0 14H10L19 4L30 21H40",
  ratio: "M0 14H12L20 4L40 24",
  straddle: "M2 4L20 21L38 4",
  strangle: "M0 4L13 20H27L40 4",
  iron_condor: "M0 20H9L15 6H25L31 20H40",
  iron_fly: "M0 19H10L20 3L30 19H40",
  jade_lizard: "M0 24L14 7H26L32 13H40",
  calendar: "M0 19C10 19 14 4 20 4C26 4 30 19 40 19",
  diagonal: "M0 21C14 21 18 5 24 5C30 5 34 11 40 11",
  covered: "M2 24L24 7H40",
};

export function StrategyShape({ name }: { name: string }): ReactNode {
  const d = SHAPES[name];
  return (
    <svg viewBox="0 0 40 26" aria-hidden="true">
      {d ? (
        <>
          <path className="is-zero" d="M0 13h40" />
          <path d={d} />
        </>
      ) : (
        <path d="M20 7v12M14 13h12" />
      )}
    </svg>
  );
}
