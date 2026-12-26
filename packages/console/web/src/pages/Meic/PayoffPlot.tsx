import { useId, useState, type PointerEvent, type ReactNode } from "react";
import { fmtDollarsShort } from "../../lib/format";
import { labelAtTop, type PayoffWindow } from "../../lib/meicArms";

/** Payoffs at expiry over one price axis: the arms tab's books and the forest's. */

export interface PayoffLine {
  key: string;
  pnl: number[];
  colour: string;
  width?: number;
}

const axisMoney = (v: number) => (v === 0 ? "$0" : `${v < 0 ? "-" : "+"}${fmtDollarsShort(v).replace(/\.0(?=K)/, "")}`);
export const fmtPrice = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 });

export function PayoffPlot({
  prices,
  lines,
  w,
  spot,
  symbol,
  label,
  faint = [],
  fill = false,
  dot,
  read,
}: {
  prices: number[];
  lines: PayoffLine[];
  w: PayoffWindow;
  spot: number | null;
  symbol: string | null;
  label: string;
  /** Lines behind the rest: each condor under its book. */
  faint?: number[][];
  /** Shade the first line's gain and loss. */
  fill?: boolean;
  /** A mark on the spot, at this many dollars. */
  dot?: number | null;
  /** What the pointer reads at a grid point; none without it. */
  read?: (i: number) => ReactNode;
}) {
  const id = useId();
  const [over, setOver] = useState<number | null>(null);
  const [lo, hi] = [prices[w.from]!, prices[w.to]!];
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((w.top - v) / (w.top - w.bottom)) * 100;
  const pc = (v: number) => `${v.toFixed(2)}%`;
  const points = (pnl: number[]) =>
    pnl
      .slice(w.from, w.to + 1)
      .map((v, i) => `${x(prices[w.from + i]!).toFixed(2)},${y(v).toFixed(2)}`)
      .join(" ");
  const at = spot !== null && spot >= lo && spot <= hi ? x(spot) : null;
  const late = at !== null && at > 62;
  const lifted =
    at !== null &&
    labelAtTop(
      prices,
      lines.map((l) => l.pnl),
      w,
      spot!,
      late,
    );
  const zero = y(0);
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const price = lo + ((e.clientX - r.left) / r.width) * (hi - lo);
    let best = w.from;
    for (let i = w.from; i <= w.to; i++) if (Math.abs(prices[i]! - price) < Math.abs(prices[best]! - price)) best = i;
    setOver(best);
  };
  const i = over === null || read === undefined ? null : Math.min(Math.max(over, w.from), w.to);
  return (
    <div className="abd-chart" role="img" aria-label={label}>
      <div
        className="abd-plot"
        onPointerMove={read && move}
        onPointerDown={read && move}
        onPointerLeave={read && ((e) => e.pointerType === "mouse" && setOver(null))}
      >
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {w.dollars.map((t) => (
            <line
              key={t}
              x1={0}
              x2={100}
              y1={y(t)}
              y2={y(t)}
              className={t === 0 ? "abd-zero" : "abd-grid"}
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {fill && lines[0] !== undefined && (
            <>
              <clipPath id={`${id}-up`}>
                <rect x={0} y={0} width={100} height={zero} />
              </clipPath>
              <clipPath id={`${id}-down`}>
                <rect x={0} y={zero} width={100} height={100 - zero} />
              </clipPath>
              {(["up", "down"] as const).map((k) => (
                <polygon
                  key={k}
                  className={`fo-${k}`}
                  clipPath={`url(#${id}-${k})`}
                  points={`0,${zero.toFixed(2)} ${points(lines[0]!.pnl)} 100,${zero.toFixed(2)}`}
                />
              ))}
            </>
          )}
          {faint.map((pnl, k) => (
            <polyline key={k} points={points(pnl)} fill="none" className="fo-faint" vectorEffect="non-scaling-stroke" />
          ))}
          {lines.map((l) => (
            <polyline
              key={l.key}
              points={points(l.pnl)}
              fill="none"
              stroke={l.colour}
              strokeWidth={l.width ?? 1.75}
              strokeLinejoin="round"
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>
        {w.dollars.map((t) => (
          <span key={t} className="abd-y" style={{ top: pc(y(t)) }}>
            {axisMoney(t)}
          </span>
        ))}
        {w.strikes.map((t) => (
          <span key={t} className="abd-x" style={{ left: pc(x(t)) }}>
            {fmtPrice(t)}
          </span>
        ))}
        {at !== null && (
          <span
            className={["abd-spot", late ? "is-late" : "", lifted ? "is-lifted" : ""].filter(Boolean).join(" ")}
            style={{ left: pc(at) }}
          >
            <b>
              {symbol} {fmtPrice(spot!)}
            </b>
          </span>
        )}
        {at !== null && dot != null && <i className="fo-dot" style={{ left: pc(at), top: pc(y(dot)) }} />}
        {i !== null && (
          <span className={x(prices[i]!) > 55 ? "fo-read is-late" : "fo-read"} style={{ left: pc(x(prices[i]!)) }}>
            <span>
              <b>{fmtPrice(prices[i]!)}</b>
              {read!(i)}
            </span>
          </span>
        )}
      </div>
    </div>
  );
}
