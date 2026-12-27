/** The exits tab's arithmetic over its one read (`/api/meic/exits`). Pure, so the rules are pinned without a DOM. */
import type { MeicExits, MeicStop, MeicTouches } from "@console/shared";

/** Bars the stop chart draws at most: past it, neighbors in the sorted order share one. */
export const MAX_BARS = 90;

/** Stops sorted by what they saved, as bars: one each, or the average of a run of neighbors. */
export function stopBars(stops: readonly MeicStop[], max: number = MAX_BARS): Array<{ diff: number; stops: MeicStop[] }> {
  if (stops.length <= max) return stops.map((s) => ({ diff: s.diff, stops: [s] }));
  return Array.from({ length: max }, (_, i) => {
    const run = stops.slice(Math.floor((i * stops.length) / max), Math.floor(((i + 1) * stops.length) / max));
    return { diff: run.reduce((t, s) => t + s.diff, 0) / run.length, stops: run };
  });
}

/** The stops at either end, or all of them where there are too few to have two ends. */
export function extremes(stops: readonly MeicStop[], each = 3): MeicStop[] {
  return stops.length <= each * 2 ? [...stops] : [...stops.slice(0, each), ...stops.slice(-each)];
}

/** No answer yet: too few sessions for an interval, or one that still holds zero. */
export function noReading(perStop: MeicExits["perStop"]): boolean {
  return perStop === null || (perStop.ci95[0] <= 0 && perStop.ci95[1] >= 0);
}

export type TouchSum = Pick<MeicTouches, "worthless" | "settled" | "stopped" | "early"> & { sides: number };

/** The touched sides of the arms that hold, or of those with a stop. */
export function touchSum(touches: readonly MeicTouches[], hasStop: boolean): TouchSum {
  const sum = { worthless: 0, settled: 0, stopped: 0, early: 0, sides: 0 };
  for (const t of touches) {
    if (t.hasStop !== hasStop) continue;
    for (const k of ["worthless", "settled", "stopped", "early"] as const) {
      sum[k] += t[k];
      sum.sides += t[k];
    }
  }
  return sum;
}

/** First touches and stops by the hour (ET), every hour of the session between the first and the last. */
export function byHour(x: Pick<MeicExits, "touches" | "stops">): Array<{ hour: number; touched: number; stopped: number }> {
  const touched = new Map<number, number>();
  const stopped = new Map<number, number>();
  const add = (m: Map<number, number>, hour: number, n: number) => m.set(hour, (m.get(hour) ?? 0) + n);
  for (const t of x.touches) for (const h of t.hours) add(touched, h.hour, h.n);
  for (const s of x.stops) if (s.at !== null) add(stopped, Math.min(15, Number(s.at.slice(11, 13))), 1);
  const hours = [...touched.keys(), ...stopped.keys()];
  if (hours.length === 0) return [];
  const from = Math.min(...hours);
  return Array.from({ length: Math.max(...hours) - from + 1 }, (_, i) => ({
    hour: from + i,
    touched: touched.get(from + i) ?? 0,
    stopped: stopped.get(from + i) ?? 0,
  }));
}
