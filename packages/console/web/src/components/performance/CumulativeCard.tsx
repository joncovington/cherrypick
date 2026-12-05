import { useEffect, useRef } from "react";
import {
  createChart,
  createSeriesMarkers,
  LineSeries,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { ModulePerformanceGroup, MeasurementBreak } from "../../lib/api";
import type { BreakGroup } from "./breakGroups";
import { ARM_COLORS } from "../chart/tokens";
import { canvasPalette as _pal, resolveColor } from "../chart/cssvars";

const PAL = _pal();

/** The palette slot of a card's `i`th line, `firstColour` along, wrapping round the palette. */
export function colourSlot(firstColour: number, i: number): number {
  return (firstColour + i) % ARM_COLORS.length;
}

/**
 * The line grouped markers ride: the one with the most sessions (the first of those). A line that starts
 * late places a marker by its own count of points, not by date, so markers on it would sit weeks early.
 */
export function markerHost(groups: ModulePerformanceGroup[]): number {
  return groups.reduce((best, g, i) => (g.sessionNets.length > groups[best]!.sessionNets.length ? i : best), 0);
}

/**
 * Cumulative net P&L per arm, one line per tag -- the mount/teardown-once, update-via-setData
 * pattern the Overview's suite equity card established (removed 2026-10-01; this is now its
 * reference), so a 60s refetch updates the existing lines in place rather than discarding whatever
 * pan/zoom the viewer set. `fitContent()` only fires the first time data arrives, same reason.
 *
 * Break markers ride on the FIRST group's line only (not once per series -- lightweight-charts
 * attaches markers to one series, and a marker repeated on every line would double-count the same
 * date visually). The first group is deliberately the module's own first-listed tag (usually
 * `control`), not chosen by net or sample size, so which line carries the markers stays stable
 * across polls.
 *
 * `firstColour` offsets the line colors, so a second chart on one card names no arm in a color the
 * first used.
 *
 * `grouped`, where given, takes the breaks' place: one marker per group, numbered from 1, the page
 * listing what each number holds (`groupBreaks`), on the line with the most sessions.
 */
export function CumulativeCard({
  groups,
  breaks,
  firstColour = 0,
  grouped,
}: {
  groups: ModulePerformanceGroup[];
  breaks: MeasurementBreak[];
  firstColour?: number;
  grouped?: BreakGroup[];
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);

  useEffect(() => {
    const el = hostRef.current;
    if (el === null) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { color: "transparent" }, textColor: PAL.textMuted },
      grid: { vertLines: { color: PAL.grid }, horzLines: { color: PAL.grid } },
      // Extra top margin: break markers render `aboveBar`, and with no headroom a marker aligned
      // near a line's local peak collides with the card's own header.
      rightPriceScale: { borderColor: PAL.gridMid, scaleMargins: { top: 0.15, bottom: 0.05 } },
      timeScale: { borderColor: PAL.gridMid },
    });
    chartRef.current = chart;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current.clear();
      markersRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (chart === null || groups.length === 0) return;
    const t = (session: string) => (Date.parse(session + "T00:00:00Z") / 1000) as UTCTimestamp;
    const series = seriesRef.current;
    const hadNoSeriesYet = series.size === 0;
    const host = grouped === undefined ? 0 : markerHost(groups);
    grouped === undefined ? 0 : groups.reduce((best, g, i) => (g.sessionNets.length > groups[best]!.sessionNets.length ? i : best), 0);

    const wantedTags = new Set(groups.map((g) => g.tag));
    for (const [tag, line] of series) {
      if (!wantedTags.has(tag)) {
        chart.removeSeries(line);
        series.delete(tag);
      }
    }

    groups.forEach((g, i) => {
      let cum = 0;
      const points = g.sessionNets.map(([session, net]) => {
        cum += net;
        return { time: t(session), value: cum };
      });
      let line = series.get(g.tag);
      if (line === undefined) {
        line = chart.addSeries(LineSeries, {
          color: resolveColor(ARM_COLORS[colourSlot(firstColour, i)]!),
          lineWidth: 1,
          title: g.tag,
          priceLineVisible: false,
        });
        series.set(g.tag, line);
      }
      line.setData(points);

      // The first group's own series carries the break markers -- see the component docstring.
      if (i === host) {
        const markers: SeriesMarker<Time>[] =
          grouped !== undefined
            ? grouped.map((gr, n) => ({
                time: t(gr.session),
                position: "aboveBar",
                color: PAL.amber,
                shape: "circle",
                text: String(n + 1),
              }))
            : breaks.map((b) => ({
                time: t(b.date),
                position: "aboveBar",
                color: PAL.amber,
                shape: "circle",
                text: b.key,
              }));
        markersRef.current = createSeriesMarkers(line, markers);
      }
    });

    if (hadNoSeriesYet) chart.timeScale().fitContent();
  }, [groups, breaks, firstColour, grouped]);

  return (
    <div ref={hostRef} style={{ height: "18rem" }}>
      {groups.length === 0 && <p className="muted">not enough session history yet</p>}
    </div>
  );
}
