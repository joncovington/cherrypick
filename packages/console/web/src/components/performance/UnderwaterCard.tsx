import { useEffect, useRef } from "react";
import { AreaSeries, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import type { Underwater } from "@console/shared";
import { fmtMoney } from "../../lib/format";
import { canvasPalette } from "../chart/cssvars";
import { Tile } from "./Tile";
import { TileGrid } from "./TileGrid";

const PAL = canvasPalette();

/**
 * One arm's drawdown, under its cumulative chart on the same dates: how far below its highest net so
 * far it sat after each session, with the current, deepest and typical falls and the mean days from a
 * high to a new one. Every figure is core's (`core.analysis.underwater`); the page only draws them.
 */
export function UnderwaterCard({ u }: { u: Underwater }) {
  const loss = (v: number) => (v === 0 ? "dim" : "neg");
  // Never below its high: a chart of a flat zero drew a red band that read as a loss.
  const fell = u.max < 0;
  return (
    <div className="uw">
      <p className="uw-head">drawdown · below the highest net so far, by session</p>
      <TileGrid count={4}>
        <Tile label="current drawdown" value={fmtMoney(u.current)} tone={loss(u.current)} afterFees />
        <Tile label="max drawdown (session)" value={fmtMoney(u.max)} tone={loss(u.max)} n={u.series.length} nUnit="sessions" />
        <Tile
          label="typical drawdown"
          value={fmtMoney(u.typical)}
          tone={loss(u.typical)}
          title="the median depth of every fall below a high, the open one included"
          n={u.episodes}
          nUnit={u.episodes === 1 ? "fall" : "falls"}
        />
        <Tile
          label="days to a new high"
          value={u.recovery_days === null ? "—" : String(Math.round(u.recovery_days))}
          tone="dim"
          title="mean calendar days from a high to the session that regained it, over the falls that recovered; one still open is left out"
          n={u.closed}
          nUnit="recovered"
        />
      </TileGrid>
      {fell ? <UnderwaterChart u={u} /> : <p className="muted uw-none">Never below its high at a session's close in this window.</p>}
    </div>
  );
}

/** The fall below the high after each session, filled from the line up to zero. */
function UnderwaterChart({ u }: { u: Underwater }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const areaRef = useRef<ISeriesApi<"Area"> | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (el === null) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { color: "transparent" }, textColor: PAL.textMuted },
      grid: { vertLines: { color: PAL.grid }, horzLines: { color: PAL.grid } },
      rightPriceScale: { borderColor: PAL.gridMid, scaleMargins: { top: 0.02, bottom: 0.05 } },
      timeScale: { borderColor: PAL.gridMid },
    });
    // Filled from the line up to zero: the fall below the high, never above it.
    areaRef.current = chart.addSeries(AreaSeries, {
      lineColor: PAL.neg,
      topColor: `${PAL.neg}55`,
      bottomColor: `${PAL.neg}10`,
      invertFilledArea: true,
      lineWidth: 1,
      priceLineVisible: false,
      title: "below the high",
    });
    chartRef.current = chart;
    return () => {
      chart.remove();
      chartRef.current = null;
      areaRef.current = null;
    };
  }, []);

  useEffect(() => {
    const area = areaRef.current;
    if (area === null) return;
    const fresh = area.data().length === 0;
    area.setData(u.series.map(([session, depth]) => ({ time: (Date.parse(session + "T00:00:00Z") / 1000) as UTCTimestamp, value: depth })));
    if (fresh) chartRef.current?.timeScale().fitContent();
  }, [u]);

  return <div ref={hostRef} style={{ height: "9rem" }} />;
}
