import type { EarningsHistoryReport, EarningsHistoryStats } from "./types/earningsCalendar.js";

/**
 * The earnings reaction chart's stats strip, summed over the reports it is given: the chart passes the
 * reports on screen (the 8 / 12 / all toggle), so the figures follow what is drawn. Only a report with
 * a straddle and a full reaction counts.
 */

function mean(xs: number[]): number | null {
  return xs.length === 0 ? null : xs.reduce((a, b) => a + b, 0) / xs.length;
}

function median(xs: number[]): number | null {
  if (xs.length === 0) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? (s[m] as number) : ((s[m - 1] as number) + (s[m] as number)) / 2;
}

export function historyStats(reports: EarningsHistoryReport[]): EarningsHistoryStats {
  const scored = reports.filter(
    (r) => r.straddlePct !== null && r.straddlePct > 0 && r.closePct !== null && r.highPct !== null && r.lowPct !== null,
  );
  const n = scored.length;
  const share = (pred: (r: EarningsHistoryReport) => boolean) => (n === 0 ? null : scored.filter(pred).length / n);
  return {
    n,
    avgStraddlePct: mean(scored.map((r) => r.straddlePct as number)),
    avgMovePct: mean(scored.map((r) => Math.abs(r.closePct as number))),
    closedInside: share((r) => Math.abs(r.closePct as number) <= (r.straddlePct as number)),
    tradedInside: share((r) => (r.highPct as number) <= (r.straddlePct as number) && (r.lowPct as number) >= -(r.straddlePct as number)),
    medianRatio: median(scored.map((r) => Math.abs(r.closePct as number) / (r.straddlePct as number))),
  };
}
