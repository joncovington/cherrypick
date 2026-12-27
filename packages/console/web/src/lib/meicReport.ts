/**
 * MEIC's report tab in words and choices: what each group is called, what the worst tenth holds more of, and
 * which groups are clear of zero. Pure, so the rules are pinned without a DOM.
 */
import type { MeicEnding, MeicGroup, MeicReportStudies, MeicSplit, MeicSplitKey, MeicTrend } from "@console/shared";

export const SPLIT_NAME: Record<MeicSplitKey, string> = {
  entry: "Entry time",
  vix: "VIX, prior close",
  gamma: "Dealer gamma",
  trend: "SPX trend",
  iv: "IV percentile",
  delta: "Short delta",
  width: "Wing width",
  ending: "How it ended",
};
/** The list's order: what was known at entry, then what was not. */
const ORDER: readonly MeicSplitKey[] = ["entry", "vix", "gamma", "trend", "iv", "delta", "width", "ending"];
export const inOrder = (splits: readonly MeicSplit[]) => [...splits].sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key));

export const ENDED: Record<MeicEnding, string> = {
  expired: "expired worthless",
  stopped: "stopped",
  settled: "settled in the money",
  early: "closed early",
  part: "one side still held",
};
const TREND: Record<Exclude<MeicTrend, "none">, string> = { uptrend: "uptrend", range: "sideways", downtrend: "downtrend" };
const VIX: Record<string, string> = { low: "18 and under", elevated: "18 to 25", high: "25 to 35", crisis: "over 35" };

const hourWord = (h: number) => (h === 12 ? "noon" : `${String(h > 12 ? h - 12 : h)}:00`);
const EDGES = { iv: [0.25, 0.5, 0.75], delta: [0.05, 0.1, 0.15, 0.2] };
function edgeWord(kind: keyof typeof EDGES, key: string): string {
  const edges = EDGES[kind];
  const say = (v: number) => (kind === "iv" ? `${String(v * 100)}%` : v.toFixed(2));
  if (key === "over") return `${say(edges[edges.length - 1]!)} and over`;
  const i = edges.indexOf(Number(key));
  return i <= 0 ? `under ${say(edges[0]!)}` : `${say(edges[i - 1]!).replace("%", "")} to ${say(edges[i]!)}`;
}

/** What a group is called in its split's list. */
export function groupWord(split: MeicSplitKey, key: string): string {
  if (key === "none") return split === "vix" ? "no earlier close" : split === "trend" ? "not read" : "not recorded";
  if (split === "entry") return `${hourWord(Number(key))} to ${hourWord(Number(key) + 1)}`;
  if (split === "vix") return VIX[key] ?? key;
  if (split === "trend") return TREND[key as keyof typeof TREND] ?? key;
  if (split === "iv" || split === "delta") return edgeWord(split, key);
  if (split === "width") return `${key} ${key === "1" ? "point" : "points"}`;
  if (split === "ending") return ENDED[key as MeicEnding] ?? key;
  return key;
}

const recorded = (g: MeicGroup) => g.key !== "none";
export const isClear = (g: Pick<MeicGroup, "sign">) => g.sign === "up" || g.sign === "down";
/** "2 of 4": the groups clear of zero, of those a reading was recorded for. */
export const clearIn = (s: MeicSplit) => ({
  clear: s.groups.filter((g) => recorded(g) && isClear(g)).length,
  of: s.groups.filter(recorded).length,
});

export interface Trait {
  split: MeicSplitKey;
  key: string;
  /** Shares, 0 to 100. */
  worst: number;
  all: number;
}

/** What the worst tenth holds more of than the whole does, the widest gap first. What is known only at the end
 *  is left out, since a loss always ended badly, and so is wing width, since a wider wing always loses more dollars. */
export function traitsOf(splits: readonly MeicSplit[], condors: number, worst: number, most = 5): Trait[] {
  if (condors === 0 || worst === 0) return [];
  return splits
    .filter((s) => !s.after && s.key !== "width")
    .flatMap((s) =>
      s.groups
        .filter(recorded)
        .map((g) => ({ split: s.key, key: g.key, worst: (g.inWorst / worst) * 100, all: (g.condors / condors) * 100 })),
    )
    .filter((t) => t.worst - t.all >= 1)
    .sort((a, b) => b.worst - b.all - (a.worst - a.all))
    .slice(0, most);
}

export interface Lead {
  split: MeicSplitKey;
  g: MeicGroup;
}

/** The groups a rule could be made of: read before entry, and on enough sessions to have a range. */
const testable = (splits: readonly MeicSplit[]): Lead[] =>
  splits.filter((s) => !s.after).flatMap((s) => s.groups.filter((g) => recorded(g) && g.range !== null).map((g) => ({ split: s.key, g })));

/** Those clear of zero, the furthest first, out of how many, and how many of that many a 90% range calls clear when nothing is there. */
export function leadsOf(splits: readonly MeicSplit[]): { leads: Lead[]; of: number; byLuck: number } {
  const all = testable(splits);
  const leads = all.filter(({ g }) => isClear(g)).sort((a, b) => Math.abs(b.g.perCondor!) - Math.abs(a.g.perCondor!));
  return { leads, of: all.length, byLuck: all.length / 10 };
}
export const luckWords = (byLuck: number) =>
  byLuck < 1 ? "fewer than one would be by luck alone" : `about ${String(Math.round(byLuck))} would be by luck alone`;

const STATUS: Record<string, { word: string; tone: string }> = {
  passed: { word: "passed", tone: "chip-ok" },
  failed: { word: "failed", tone: "" },
  no_verdict: { word: "no verdict", tone: "" },
  provisional: { word: "provisional", tone: "" },
  declared: { word: "waiting", tone: "" },
  running: { word: "running", tone: "" },
  retired: { word: "retired", tone: "" },
};

/** What the register holds on a split: its newest study leads, and the rest are named with it. */
export function standingOf(split: MeicSplitKey, studies: MeicReportStudies["studies"]): { word: string; tone: string; said: string } {
  const mine = studies.filter((s) => s.split === split).sort((a, b) => b.id - a.id);
  const say = (s: string) => STATUS[s]?.word ?? s.replace(/_/g, " ");
  const newest = mine[0];
  if (newest === undefined) return { word: "no study listed", tone: "", said: "no study in the register is listed for this split" };
  return {
    word: `item ${String(newest.id)} ${say(newest.status)}`,
    tone: STATUS[newest.status]?.tone ?? "",
    said: mine.map((s) => `Item ${String(s.id)}, ${say(s.status)}: ${s.title}`).join("\n"),
  };
}

/** The steps of the sorted chart as polygon points: each net stands from its place to the next one's. */
export function stepsOf(curve: ReadonlyArray<readonly [number, number]>, n: number, y: (v: number) => number, lost: boolean): string {
  const mine = curve.flatMap(([at, net], i) => (net <= 0 === lost ? [{ from: at, to: curve[i + 1]?.[0] ?? n, net }] : []));
  if (mine.length === 0) return "";
  const x = (i: number) => ((i / n) * 100).toFixed(2);
  const base = y(0).toFixed(2);
  const steps = mine.map((s) => `${x(s.from)},${y(s.net).toFixed(2)} ${x(s.to)},${y(s.net).toFixed(2)}`);
  return `${x(mine[0]!.from)},${base} ${steps.join(" ")} ${x(mine[mine.length - 1]!.to)},${base}`;
}

/** The closed trades holding one condor, that session's worst first, so it is on the first page. */
export function tradeHref(mode: string, day: string, id: string): string {
  return `/meic/history?${new URLSearchParams({ mode, from: day, to: day, trade: id, sort: "worst" }).toString()}`;
}
export function lossesHref(mode: string, first: string, last: string): string {
  return `/meic/history?${new URLSearchParams({ mode, from: first, to: last, outcome: "losses" }).toString()}`;
}
