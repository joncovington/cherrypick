import { useEffect, useRef } from "react";
import { AreaSeries, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { canvasPalette } from "../chart/cssvars";

const PAL = canvasPalette();

/** The fall below the high after each session, filled from the line up to zero. */
export function UnderwaterChart({ depths }: { depths: Array<[string, number]> }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const areaRef = useRef<ISeriesApi<"Area"> | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (el === null) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { color: "transparent" }, textColor: PAL.textMuted, fontFamily: PAL.numFace },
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
    area.setData(depths.map(([session, depth]) => ({ time: (Date.parse(session + "T00:00:00Z") / 1000) as UTCTimestamp, value: depth })));
    if (fresh) chartRef.current?.timeScale().fitContent();
  }, [depths]);

  return <div ref={hostRef} style={{ height: "9rem" }} />;
}
