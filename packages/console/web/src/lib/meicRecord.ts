/**
 * MEIC's performance tab in figures and scales: the net so far and how far below its high it sat, the net by
 * day, week or month, and round axes. Pure, so the rules are pinned without a DOM.
 */
import type { MeicRecord, MeicRecordArm, MeicRecordDay } from "@console/shared";

const round2 = (v: number) => Math.round(v * 100) / 100;

export interface PathPoint {
  date: string;
  net: number;
  /** The net of every session up to and including this one. */
  soFar: number;
  /** How far below its highest point so far, at most 0. It starts from zero, so a first loss is below it. */
  below: number;
}

/** The net session by session, up to the first day whose fees were never recorded. */
export function pathOf(days: readonly MeicRecordDay[]): PathPoint[] {
  const out: PathPoint[] = [];
  let soFar = 0;
  let high = 0;
  for (const d of days) {
    if (d.net === null) break;
    soFar += d.net;
    high = Math.max(high, soFar);
    // Rounded as it is shown, never as it is added: cents lost each day would end off the net.
    out.push({ date: d.date, net: round2(d.net), soFar: round2(soFar), below: round2(soFar - high) });
  }
  return out;
}

export interface PathFacts {
  /** Where it was furthest below its high; 0 when it never was. */
  deepest: number;
  at: number;
  /** Sessions since the high, 0 at it. */
  since: number;
  worst: PathPoint;
  /** The average of the worst tenth of sessions, at least one. */
  worstTenth: number;
}

export function pathFacts(path: readonly PathPoint[]): PathFacts | null {
  if (path.length === 0) return null;
  let at = 0;
  let since = 0;
  path.forEach((p, i) => {
    if (p.below < path[at]!.below) at = i;
    since = p.below === 0 ? 0 : since + 1;
  });
  const byNet = [...path].sort((a, b) => a.net - b.net);
  const tail = byNet.slice(0, Math.max(1, Math.floor(path.length / 10)));
  return {
    deepest: path[at]!.below,
    at,
    since,
    worst: byNet[0]!,
    worstTenth: round2(tail.reduce((t, p) => t + p.net, 0) / tail.length),
  };
}

export type Span = "day" | "week" | "month";

export interface Period {
  /** The day, the week's Monday, or the month's first day. */
  start: string;
  net: number | null;
  condors: number;
}

function startOf(span: Span, iso: string): string {
  if (span === "day") return iso;
  if (span === "month") return `${iso.slice(0, 7)}-01`;
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}

/** The days added up by `span`, in order. A span holding a day without a net has none. */
export function periodsOf(days: readonly MeicRecordDay[], span: Span): Period[] {
  const by = new Map<string, Period>();
  for (const d of days) {
    const start = startOf(span, d.date);
    const p = by.get(start) ?? { start, net: 0, condors: 0 };
    by.set(start, { start, condors: p.condors + d.condors, net: p.net === null || d.net === null ? null : p.net + d.net });
  }
  return [...by.values()].map((p) => ({ ...p, net: p.net === null ? null : round2(p.net) })).sort((a, b) => a.start.localeCompare(b.start));
}

/** A round half width that holds every figure given. */
export function roundAxis(values: readonly number[]): number {
  const most = Math.max(0, ...values.map(Math.abs)) || 1;
  const step = 10 ** Math.floor(Math.log10(most));
  return ([1, 1.5, 2, 3, 4, 5, 6, 8, 10].find((m) => m * step >= most) ?? 10) * step;
}

/** Round gridlines from at or below `lo` to at or above `hi`, zero among them, six or fewer steps. */
export function ticksOf(lo: number, hi: number): number[] {
  const [a, b] = [Math.min(0, lo), Math.max(0, hi)];
  const rough = Math.max(b - a, 1) / 5;
  const unit = 10 ** Math.floor(Math.log10(rough));
  const step = ([1, 2, 2.5, 5, 10].find((m) => m * unit >= rough) ?? 10) * unit;
  const from = Math.floor(a / step);
  const to = Math.max(Math.ceil(b / step), from + 1);
  return Array.from({ length: to - from + 1 }, (_, i) => (from + i) * step);
}

/** A gridline in full, so none reads as a figure it is not at: "+$2.5k", "-$1.25k". */
export function tickWord(v: number): string {
  if (v === 0) return "$0";
  const a = Math.abs(v);
  return `${v < 0 ? "-" : "+"}$${a >= 1000 ? `${String(round2(a / 1000))}k` : String(a)}`;
}

/** The arms the tab counts: its own and still trading, or, in an era whose arms have all retired, those. */
export function countedArms<A extends Pick<MeicRecordArm, "group" | "retired">>(arms: readonly A[]): { counted: A[]; retired: A[] } {
  const own = arms.filter((a) => a.group === null);
  const trading = own.filter((a) => !a.retired);
  return trading.length === 0 ? { counted: own, retired: [] } : { counted: trading, retired: own.filter((a) => a.retired) };
}

/** Each rule change on the first session it applied to, those of one session together. */
export function changesOn(
  path: ReadonlyArray<Pick<PathPoint, "date">>,
  changes: MeicRecord["own"]["changes"],
): Array<{ i: number; date: string; words: string; all: string }> {
  const out = new Map<number, { i: number; date: string; words: string[] }>();
  for (const c of changes) {
    const i = path.findIndex((p) => p.date >= c.date);
    if (i <= 0) continue;
    const m = out.get(i) ?? { i, date: c.date, words: [] };
    const words = c.key.replace(/_/g, " ");
    out.set(i, { ...m, words: m.words.includes(words) ? m.words : [...m.words, words] });
  }
  return [...out.values()].map((m) => ({
    ...m,
    words: m.words.length > 1 ? `${String(m.words.length)} rules changed` : m.words[0]!,
    all: m.words.join(", "),
  }));
}
