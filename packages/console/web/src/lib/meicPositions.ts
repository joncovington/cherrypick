/**
 * MEIC's positions tab, worked out: how near each open condor is to a short strike and to its stop, and the
 * buying power an arm had open through the day.
 */
import type { MeicOpenBook, MeicOpenCondor, MeicOpenSpan } from "@console/shared";
import { etMinuteOfDay } from "./etTime";
import { OPEN } from "./meicAttempts";

export type SideName = "put" | "call";
export const SIDES: readonly SideName[] = ["put", "call"];

export interface Near {
  side: SideName;
  /** Points from the index to the short strike; at or under zero it has been reached. */
  points: number;
}

/** The short strike the index is closest to, of the sides still held. */
export function nearestShort(c: MeicOpenCondor, spot: number | null): Near | null {
  if (spot === null) return null;
  const gaps = SIDES.flatMap((side): Near[] => {
    const { held, strike } = c[side];
    return !held || strike === null ? [] : [{ side, points: side === "put" ? spot - strike : strike - spot }];
  });
  return gaps.sort((a, b) => a.points - b.points)[0] ?? null;
}

/** The held side closest to its stop, as the share of the way there: its cost now over the cost that closes it.
 *  `share` is null while the side has no mark. Null for an arm that holds to settlement. */
export function nearestStop(c: MeicOpenCondor): { side: SideName; share: number | null } | null {
  const { stopAt } = c;
  if (stopAt === null || stopAt <= 0) return null;
  const held = SIDES.filter((s) => c[s].held);
  if (held.length === 0) return null;
  // A condor is marked whole or not at all, so one side without a cost leaves nothing to compare.
  if (held.some((s) => c[s].cost === null)) return { side: held[0]!, share: null };
  const side = held.reduce((a, b) => (c[b].cost! > c[a].cost! ? b : a));
  return { side, share: c[side].cost! / stopAt };
}

export const stoppedSide = (c: MeicOpenCondor): SideName | null => SIDES.find((s) => !c[s].held) ?? null;

export const SHOWN = ["All", "With a stop", "A side stopped"] as const;
export type Shown = (typeof SHOWN)[number];
export const isShown = (c: MeicOpenCondor, shown: Shown): boolean =>
  shown === "All" || (shown === "With a stop" ? c.stopAt !== null : stoppedSide(c) !== null);

/** The columns that sort, by the figure each one shows. */
export const POSITION_SORTS = ["entered", "arm", "condor", "near", "stop", "entry", "close", "fees", "net"] as const;
export type PositionSort = (typeof POSITION_SORTS)[number];

export function sortCondors(
  condors: MeicOpenCondor[],
  spots: MeicOpenBook["spots"],
  by: PositionSort,
  dir: "asc" | "desc",
): MeicOpenCondor[] {
  const of = (c: MeicOpenCondor): number | string | null => {
    const spot = spots[c.symbol] ?? null;
    switch (by) {
      case "entered":
        return c.enteredAt;
      case "arm":
        return c.arm;
      case "condor":
        return c.put.strike;
      case "near": {
        // Over the index, so SPX's points and XSP's compare.
        const n = nearestShort(c, spot);
        return n === null || spot === null ? null : n.points / spot;
      }
      case "stop":
        return nearestStop(c)?.share ?? null;
      case "fees":
        return c.fees === null ? null : -c.fees;
      default:
        return c[by];
    }
  };
  const sign = dir === "asc" ? 1 : -1;
  // What has no figure goes last either way; a tie keeps the order they were entered in.
  return [...condors].sort((a, b) => {
    const [x, y] = [of(a), of(b)];
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    return x < y ? -sign : x > y ? sign : 0;
  });
}

/** The price line one symbol's condors are drawn along: every short strike and the index, with room either side. */
export function priceLine(condors: MeicOpenCondor[], spot: number | null): { lo: number; hi: number } | null {
  const all = [...condors.flatMap((c) => SIDES.map((s) => c[s].strike)), spot].filter((v): v is number => v !== null);
  if (all.length === 0) return null;
  const [lo, hi] = [Math.min(...all), Math.max(...all)];
  const pad = Math.max((hi - lo) * 0.06, hi * 0.0002);
  return { lo: lo - pad, hi: hi + pad };
}

export interface Lane {
  /** The level from each minute on, starting at the open. */
  steps: Array<{ minute: number; used: number }>;
  used: number;
  most: number;
  mostHeld: number;
}

/**
 * What an arm had open through the day, to minute `end`. A condor counts in full from its entry until it leaves
 * the book. An order not filled yet counts as buying power and not as a condor.
 */
export function laneOf(spans: MeicOpenSpan[], end: number): Lane {
  const events = spans.flatMap((s) => {
    const from = etMinuteOfDay(s.from);
    if (from === null || from >= end) return [];
    const to = s.to === null ? null : etMinuteOfDay(s.to);
    const held = s.working ? 0 : 1;
    return [
      { minute: Math.max(from, OPEN), used: s.buyingPower, held },
      // One that leaves at the bell was open to the end of the lane.
      ...(to === null || to >= end ? [] : [{ minute: Math.max(to, from, OPEN), used: -s.buyingPower, held: -held }]),
    ];
  });
  // What leaves in a minute frees its room before what enters takes it.
  events.sort((a, b) => a.minute - b.minute || a.used - b.used);
  const steps = [{ minute: OPEN, used: 0 }];
  let [used, held, most, mostHeld] = [0, 0, 0, 0];
  for (const e of events) {
    used = Math.round((used + e.used) * 100) / 100;
    held += e.held;
    most = Math.max(most, used);
    mostHeld = Math.max(mostHeld, held);
    const last = steps[steps.length - 1]!;
    if (last.minute === e.minute) last.used = used;
    else steps.push({ minute: e.minute, used });
  }
  return { steps, used, most, mostHeld };
}

/** The stretches with anything open. */
export function openStretches(lane: Lane, end: number): Array<{ from: number; to: number }> {
  const out: Array<{ from: number; to: number }> = [];
  lane.steps.forEach((s, i) => {
    if (s.used <= 0) return;
    const to = lane.steps[i + 1]?.minute ?? end;
    const last = out[out.length - 1];
    if (last !== undefined && last.to === s.minute) last.to = to;
    else out.push({ from: s.minute, to });
  });
  return out;
}
