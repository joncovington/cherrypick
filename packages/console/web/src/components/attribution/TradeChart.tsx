import type { AttributionStep, AttributionTrade } from "@console/shared";
import { FACTORS, cumulative, fmtCashGrouped, secondsAfter, toneOf } from "../../lib/attribution";
import { etTimeOfDay, parseSuiteTs } from "../../lib/etTime";
import { niceTicks } from "../chart/scales";

const W = 1000;
const H = 200;

/**
 * Each factor's running total from entry to exit: one line per factor over the whole time the trade was
 * held, so the stretches with no recorded quote (before the first mark, after the last) are shaded and
 * the figures above are never read as covering more of the trade than they do. A side that was stopped
 * is a dashed line at its time. The legend carries each factor's total.
 */
export function TradeChart({ trade, steps }: { trade: AttributionTrade; steps: readonly AttributionStep[] }) {
  const cum = cumulative(steps);
  const span = secondsAfter(trade.entryTime, trade.exitTime);
  const offset = steps.length > 0 ? secondsAfter(trade.entryTime, steps[0]!.t0) : null;
  if (cum === null || span === null || span <= 0 || offset === null) return <p className="muted">no path to draw</p>;
  const all = [0, ...FACTORS.flatMap((f) => cum.series[f.key])];
  const raw0 = Math.min(...all);
  const raw1 = Math.max(...all);
  const pad = (raw1 - raw0) * 0.06 || 1;
  const lo = raw0 - pad;
  const hi = raw1 + pad;
  const X = (sec: number) => Math.min(W, Math.max(0, (sec / span) * W));
  const Y = (v: number) => (H * (hi - v)) / (hi - lo);
  const first = secondsAfter(trade.entryTime, trade.firstMark) ?? offset;
  const last = secondsAfter(trade.entryTime, trade.lastMark) ?? span;
  const stops = trade.exits
    .filter((e) => e.reason === "per_side_stop")
    .map((e) => ({ side: e.side, x: secondsAfter(trade.entryTime, e.time) }));
  const ticks = niceTicks(lo, hi, 4);
  const origin = parseSuiteTs(trade.entryTime) ?? 0;
  const clockTicks = [0, 1, 2, 3, 4].map((i) => ({
    at: i,
    label: etTimeOfDay(origin + (span * 1000 * i) / 4)
      .slice(0, 5)
      .padStart(5, "0"),
  }));
  return (
    <div className="ga-chart">
      <div className="ga-legend">
        {FACTORS.map((f) => (
          <span key={f.key}>
            <i style={{ background: f.colour }} />
            {f.label} <b className={`num ${toneOf(trade[f.key])}`}>{fmtCashGrouped(trade[f.key])}</b>
          </span>
        ))}
      </div>
      <div className="ga-plot">
        <div className="ga-yax num" aria-hidden="true">
          <span>{fmtCashGrouped(hi).replace("+", "")}</span>
          <span>{fmtCashGrouped(lo).replace("+", "")}</span>
        </div>
        <svg
          viewBox={`0 0 ${String(W)} ${String(H)}`}
          preserveAspectRatio="none"
          role="img"
          aria-label="cumulative marked P&L by factor, from entry to exit"
        >
          <rect x={0} y={0} width={X(first)} height={H} className="ga-nodata" />
          <rect x={X(last)} y={0} width={W - X(last)} height={H} className="ga-nodata" />
          {ticks.map((v) => (
            <line key={v} x1={0} x2={W} y1={Y(v)} y2={Y(v)} className={v === 0 ? "ga-zero" : "ga-grid"} vectorEffect="non-scaling-stroke" />
          ))}
          {stops.map((s) =>
            s.x === null ? null : (
              <line key={s.side} x1={X(s.x)} x2={X(s.x)} y1={0} y2={H} className="ga-stop" vectorEffect="non-scaling-stroke" />
            ),
          )}
          {FACTORS.map((f) => (
            <path
              key={f.key}
              d={`M${cum.at.map((a, i) => `${X(offset + a).toFixed(1)},${Y(cum.series[f.key][i]!).toFixed(1)}`).join(" L")}`}
              fill="none"
              stroke={f.colour}
              strokeWidth={2}
              strokeDasharray={f.key === "residual" ? "4 3" : undefined}
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </svg>
      </div>
      <div className="ga-xax num" aria-hidden="true">
        {clockTicks.map((t) => (
          <span key={t.at}>{t.label}</span>
        ))}
      </div>
    </div>
  );
}
