import { useEffect, useMemo, useRef } from "react";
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
import { groupBreaks } from "./breakGroups";
import { dayMonth } from "./SessionCalendar";
import { plural } from "../../lib/format";
import { ARM_COLORS } from "../chart/tokens";
import { canvasPalette as _pal, resolveColor } from "../chart/cssvars";

const PAL = _pal();

/** The palette slot of a card's `i`th line, `firstColour` along, wrapping round the palette. */
export function colourSlot(firstColour: number, i: number): number {
  return (firstColour + i) % ARM_COLORS.length;
}

/**
 * The sessions an arm's line draws: every one before the first session holding a trade with no
 * recorded net (`firstUnscored`, from core). From there the running total is unknown, so the line
 * stops rather than pass over it (#1848). Compared by date, so a session missing from the series
 * because none of its trades has a net still stops it. `sessionNets` itself stays whole.
 */
export function drawnNets(g: ModulePerformanceGroup): Array<[string, number]> {
  const stop = g.firstUnscored?.session ?? null;
  return stop === null ? g.sessionNets : g.sessionNets.filter(([s]) => s < stop);
}

/** One sentence per line that stops short, for under the chart; empty when every line is whole. */
export function unscoredNotes(groups: ModulePerformanceGroup[]): string[] {
  return groups.flatMap((g) => {
    const f = g.firstUnscored;
    if (f?.session == null) return [];
    return [`${g.tag}: n/r from ${f.session}: net not recorded on ${plural(f.records, "trade")}; its line stops before that session.`];
  });
}

/**
 * The line grouped markers ride: the one with the most sessions drawn (the first of those). A line that
 * starts late places a marker by its own count of points, not by date, so markers on it would sit weeks
 * early.
 */
export function markerHost(groups: ModulePerformanceGroup[]): number {
  const lengths = groups.map((g) => drawnNets(g).length);
  return lengths.reduce((best, n, i) => (n > lengths[best]! ? i : best), 0);
}

/** The sessions the break markers are placed over: the marker host's line as drawn. */
export function markerSessions(groups: ModulePerformanceGroup[]): string[] {
  const g = groups[markerHost(groups)];
  return g === undefined ? [] : drawnNets(g).map(([s]) => s);
}

/** An arm's line: the running net after each session it draws. */
export function cumulativePoints(g: ModulePerformanceGroup): Array<{ session: string; value: number }> {
  let cum = 0;
  return drawnNets(g).map(([session, net]) => {
    cum += net;
    return { session, value: cum };
  });
}

/**
 * Cumulative net P&L per arm, one line per tag -- the mount/teardown-once, update-via-setData
 * pattern the Overview's suite equity card established (removed 2026-10-01; this is now its
 * reference), so a 60s refetch updates the existing lines in place rather than discarding whatever
 * pan/zoom the viewer set. `fitContent()` only fires the first time data arrives, same reason.
 *
 * Break markers ride on one line only (not once per series -- lightweight-charts
 * attaches markers to one series, and a marker repeated on every line would double-count the same
 * date visually): the line with the most sessions, the first of those where several tie
 * (`markerHost`). A line that starts late places a marker by its own count of points, not by date, so
 * markers on a shorter line sit weeks early.
 *
 * `firstColour` offsets the line colors, so a second chart on one card names no arm in a color the
 * first used.
 *
 * `grouped` draws one marker per group of breaks close together (`groupBreaks`, over the marked line's
 * sessions), numbered from 1, and lists what each number holds under the chart.
 */
export function CumulativeCard({
  groups,
  breaks,
  firstColour = 0,
  grouped = false,
}: {
  groups: ModulePerformanceGroup[];
  breaks: MeasurementBreak[];
  firstColour?: number;
  grouped?: boolean;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const host = markerHost(groups);
  const notes = unscoredNotes(groups);
  const breakGroups = useMemo(
    () => (grouped && groups.length > 0 ? groupBreaks(breaks, markerSessions(groups)) : []),
    [grouped, breaks, groups],
  );
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  // One markers plugin, on the host line: updated in place, and moved when the host changes.
  const markersRef = useRef<{ tag: string; plugin: ISeriesMarkersPluginApi<Time> } | null>(null);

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

    const wantedTags = new Set(groups.map((g) => g.tag));
    for (const [tag, line] of series) {
      if (!wantedTags.has(tag)) {
        chart.removeSeries(line);
        series.delete(tag);
      }
    }

    groups.forEach((g, i) => {
      const points = cumulativePoints(g).map(({ session, value }) => ({ time: t(session), value }));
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

      // The host line (`markerHost`) carries the break markers -- see the component docstring.
      if (i === host) {
        const marks = grouped
          ? breakGroups.map((gr, n) => ({ time: gr.session, text: String(n + 1) }))
          : breaks.map((b) => ({ time: b.date, text: b.key }));
        const markers: SeriesMarker<Time>[] = marks.map((m) => ({
          time: t(m.time),
          position: "aboveBar",
          color: PAL.amber,
          shape: "circle",
          text: m.text,
        }));
        if (markersRef.current?.tag === g.tag) markersRef.current.plugin.setMarkers(markers);
        else {
          markersRef.current?.plugin.detach();
          markersRef.current = { tag: g.tag, plugin: createSeriesMarkers(line, markers) };
        }
      }
    });

    if (hadNoSeriesYet) chart.timeScale().fitContent();
  }, [groups, breaks, firstColour, grouped, host, breakGroups]);

  return (
    <>
      <div ref={hostRef} style={{ height: "18rem" }}>
        {groups.length === 0 && <p className="muted">not enough session history yet</p>}
      </div>
      {notes.map((note) => (
        <p key={note} className="muted">
          {note}
        </p>
      ))}
      {breakGroups.length > 0 && (
        <>
          <ol className="ar-breaks">
            {breakGroups.map((gr) => (
              <li key={gr.session}>
                <b>{gr.from === gr.to ? dayMonth(gr.from) : `${dayMonth(gr.from)} – ${dayMonth(gr.to)}`}</b> {gr.labels.join(", ")}
              </li>
            ))}
          </ol>
          <p className="muted pf-pointer">
            Changes within three sessions of each other share one numbered marker, drawn on the first session on or after them.
          </p>
        </>
      )}
    </>
  );
}
