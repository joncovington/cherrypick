/**
 * MEIC's regime cuts in words and rows. The module writes every figure nightly (`cherrypick.core.regimecuts`);
 * this names its cuts, orders them, and puts a cell's net interval on the scale of one condor. Which cuts can
 * be read, and what is thin or fragile, are the writer's flags. Pure, so the rules are pinned without a DOM.
 */
import {
  meicSetApartGroup,
  regimeArmReadable,
  type RegimeArm,
  type RegimeCell,
  type RegimeCrossCell,
  type RegimeCuts,
  type RegimeDimension,
  type RegimeMultiplicity,
} from "@console/shared";

interface DimWords {
  name: string;
  sub: string;
  /** Bucket to its word, in reading order. */
  buckets: Record<string, string>;
  /** The observed values as percent of the price; the others are plain ratios. */
  pct: boolean;
  /** A reading of the market, which every session has, not of the condor chosen. */
  market: boolean;
}

const LEVEL = { low: "low", normal: "normal", high: "high" };
const DIMS: Record<string, DimWords> = {
  gex: {
    name: "Dealer gamma",
    sub: "net GEX",
    buckets: { negative: "negative", near_flip: "near the flip", deep_positive: "positive" },
    pct: true,
    market: true,
  },
  trend: {
    name: "Move from the open",
    sub: "of the price",
    buckets: { flat: "flat", up_from_open: "up", down_from_open: "down" },
    pct: true,
    market: true,
  },
  vol_intraday: { name: "Range so far today", sub: "of the price", buckets: LEVEL, pct: true, market: true },
  vol_realized: { name: "Range, last 5 days", sub: "average, of the price", buckets: LEVEL, pct: true, market: true },
  vol_implied: { name: "IV rank", sub: "30 days", buckets: LEVEL, pct: false, market: true },
  vol_event: {
    name: "Same-day volatility",
    sub: "VIX1D over VIX",
    buckets: { compression: "calm", normal: "normal", event: "event" },
    pct: false,
    market: true,
  },
  skew: {
    name: "Put and call skew",
    sub: "at entry",
    buckets: { flat: "even", put_skew: "puts dearer", call_skew: "calls dearer" },
    pct: true,
    market: false,
  },
  center_offset: {
    name: "Condor's center",
    sub: "against the price",
    buckets: { at_spot: "at the price", below_spot: "below", above_spot: "above" },
    pct: true,
    market: false,
  },
};

const plain = (key: string) => key.replace(/_/g, " ");
export const dimWords = (key: string): { name: string; sub: string } => DIMS[key] ?? { name: plain(key), sub: "" };
export const bucketWord = (dim: string, bucket: string): string =>
  DIMS[dim]?.buckets[bucket] ?? (bucket === "unknown" || bucket === "untagged" ? "not measured" : plain(bucket));

const place = (list: string[], key: string) => list.indexOf(key) + 1 || list.length + 1;
export const orderDims = (keys: readonly string[]): string[] =>
  [...keys].sort((a, b) => place(Object.keys(DIMS), a) - place(Object.keys(DIMS), b));
/** The words' own order (low to high), and what was not measured last. */
export const orderBuckets = (dim: string, keys: readonly string[]): string[] => {
  const known = Object.keys(DIMS[dim]?.buckets ?? {});
  return [...keys].sort((a, b) => place(known, a) - place(known, b));
};

/** The values the bucket was seen at, for a cell's hover: "0.31% to 0.58%". */
export function seenAt(dim: string, c: Pick<RegimeCell, "valueMin" | "valueMax">): string | null {
  if (c.valueMin === null || c.valueMax === null) return null;
  const f = (v: number) => (DIMS[dim]?.pct ? `${(v * 100).toFixed(2)}%` : v.toFixed(2));
  return c.valueMin === c.valueMax ? f(c.valueMin) : `${f(c.valueMin)} to ${f(c.valueMax)}`;
}

/** An arm's cuts by what can be done with them: read, all in one bucket, or too few sessions yet. */
export function armCuts(arm: RegimeArm): { read: string[]; flat: string[]; weak: string[] } {
  const keys = orderDims(Object.keys(arm.dimensions));
  const of = (key: string) => arm.dimensions[key]!;
  return {
    read: keys.filter((k) => !of(k).underpowered && !of(k).degenerate),
    flat: keys.filter((k) => !of(k).underpowered && of(k).degenerate),
    weak: keys.filter((k) => of(k).underpowered),
  };
}

/** Sessions an arm still needs before its first cut can be read: none once one can, null where not said. */
export function armNeeds(arm: RegimeArm): number | null {
  if (regimeArmReadable(arm)) return 0;
  const needed = Object.values(arm.dimensions).flatMap((d) => (d.sessionsNeeded === null ? [] : [d.sessionsNeeded]));
  return needed.length === 0 ? null : Math.min(...needed);
}

/** The arm the tab opens on: the one asked for, else the module's own arm with the most sessions that can be
 *  read, else any that can. */
export function pickArm(arms: readonly RegimeArm[], asked: string | null): RegimeArm | null {
  const byRecord = [...arms].sort((a, b) => b.sessions - a.sessions || b.trades - a.trades);
  return (
    arms.find((a) => a.arm === asked) ??
    byRecord.find((a) => meicSetApartGroup(a.arm) === null && regimeArmReadable(a)) ??
    byRecord.find(regimeArmReadable) ??
    byRecord[0] ??
    null
  );
}

type Cell = RegimeCell | RegimeCrossCell;

/** The cell's interval on one condor: the writer's is on the cell's whole net. */
export function perCondor(c: Cell): [number, number] | null {
  const iv = c.robustness?.netInterval ?? null;
  return iv === null || c.trades === 0 ? null : [iv[0] / c.trades, iv[1] / c.trades];
}

/** Clear of zero or not, by the writer's stamp; null where it gave no interval. */
export function reads(c: Cell): "up" | "down" | "unclear" | null {
  if (c.thin || perCondor(c) === null) return null;
  if (c.robustness?.intervalExcludesZero !== true) return "unclear";
  return (c.netPnl ?? 0) > 0 ? "up" : "down";
}

/** The chart's half width in dollars: the widest interval that no single session decides, on a round number.
 *  A wider bar runs to the edge. */
export function axisOf(cells: readonly RegimeCell[]): number {
  const far = (cs: readonly RegimeCell[]) =>
    Math.max(0, ...cs.filter((c) => !c.thin).flatMap((c) => [...(perCondor(c) ?? []), c.avgPnl ?? 0].map(Math.abs)));
  const most = far(cells.filter((c) => c.fragile !== true)) || far(cells) || 1;
  const step = 10 ** Math.floor(Math.log10(most));
  return ([1, 2, 3, 4, 5, 6, 8, 10].find((m) => m * step >= most) ?? 10) * step;
}

/** Whether more comparisons stand out than luck would give: fewer than one chance in twenty of as many. The
 *  comparisons share sessions, so this is a rough bar, not a test. */
export function beatsLuck(m: Pick<RegimeMultiplicity, "pairedTests" | "pairedBelowAlpha" | "pairedAlpha">): boolean | null {
  const { pairedTests: n, pairedBelowAlpha: k, pairedAlpha: p } = m;
  if (n === 0 || p === null || p <= 0 || p >= 1) return null;
  let under = 0;
  let term = (1 - p) ** n;
  for (let i = 0; i < k; i += 1) {
    under += term;
    term *= ((n - i) / (i + 1)) * (p / (1 - p));
  }
  return 1 - under < 0.05;
}

export interface PairRow {
  dim: string;
  better: string;
  other: string;
  wins: number;
  losses: number;
  /** Per condor, the better kind less the other. */
  diff: number | null;
  p: number | null;
}

/** An arm's same-day comparisons, the kind that did better on more days first in each, least likely by luck first. */
export function pairRows(arm: RegimeArm): PairRow[] {
  const rows = orderDims(Object.keys(arm.dimensions)).flatMap((dim) =>
    arm.dimensions[dim]!.paired.map((q): PairRow => {
      const margin = q.aBetterSessions - q.bBetterSessions || (q.meanDiffPerTrade ?? 0);
      const [better, other, wins, losses] =
        margin >= 0 ? [q.a, q.b, q.aBetterSessions, q.bBetterSessions] : [q.b, q.a, q.bBetterSessions, q.aBetterSessions];
      return {
        dim,
        better,
        other,
        wins,
        losses,
        diff: q.meanDiffPerTrade === null ? null : margin >= 0 ? q.meanDiffPerTrade : -q.meanDiffPerTrade,
        p: q.signTestP,
      };
    }),
  );
  return rows.sort((x, y) => (x.p ?? 2) - (y.p ?? 2));
}

/** The most sessions any arm has met each kind of market in, every kind of the market cuts named, met or not. */
export function marketsMet(cuts: RegimeCuts): Array<{ dim: string; buckets: Array<{ bucket: string; sessions: number }> }> {
  return orderDims(cuts.dimensions)
    .filter((dim) => DIMS[dim]?.market === true)
    .map((dim) => {
      const met = new Map(Object.keys(DIMS[dim]!.buckets).map((b) => [b, 0]));
      for (const a of cuts.arms)
        for (const c of a.dimensions[dim]?.buckets ?? []) met.set(c.bucket, Math.max(met.get(c.bucket) ?? 0, c.sessions));
      return { dim, buckets: orderBuckets(dim, [...met.keys()]).map((bucket) => ({ bucket, sessions: met.get(bucket)! })) };
    });
}

/** The date `n` full market days after `from`. MEIC trades no half day, so one counts for nothing. */
export function sessionAfter(from: string, n: number, off: ReadonlySet<string>): string {
  const d = new Date(`${from}T12:00:00Z`);
  for (let left = n; left > 0;) {
    d.setUTCDate(d.getUTCDate() + 1);
    const weekend = d.getUTCDay() === 0 || d.getUTCDay() === 6;
    if (!weekend && !off.has(d.toISOString().slice(0, 10))) left -= 1;
  }
  return d.toISOString().slice(0, 10);
}
