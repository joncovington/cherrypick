/**
 * MEIC's changes tab in words and scales: what a reading is called, how far a decision is, and the axes its
 * bars and chart share. Pure, so the rules are pinned without a DOM.
 */
import type { MeicChange, MeicChanges } from "@console/shared";
import { roundAxis, ticksOf } from "./meicRecord";

/** Past this many sessions still to go, no one is waiting for it. */
export const OUT_OF_REACH = 200;
/** This many settings unlike the other arm's, and a gap can no longer say which one made it. */
export const MANY_SETTINGS = 3;

export type Tone = "ok" | "bad" | "";

export function readingOf(c: MeicChange): { word: string; tone: Tone } {
  if (c.state === "later") return { word: "not started", tone: "" };
  if (c.reading === "too_early") return { word: "too early", tone: "" };
  const way = c.direction ?? "even";
  return c.reading === "ready"
    ? { word: `${way}, ready`, tone: way === "better" ? "ok" : way === "worse" ? "bad" : "" }
    : { word: `${way}, leaning`, tone: "" };
}

/** How an arm that no longer runs ended. */
export function endedAs(c: MeicChange, needed: number): { word: string; tone: Tone } {
  if (c.sessions < needed || c.range === null) return { word: "ended early", tone: "" };
  if (c.range[0] > 0) return { word: "better", tone: "ok" };
  if (c.range[1] < 0) return { word: "worse", tone: "bad" };
  return { word: "no clear gap", tone: "" };
}

/** How far a decision is: the words, and the share of the way there (null draws no bar). */
export function progressOf(c: MeicChange, needed: number): { word: string; share: number } {
  if (c.reading === "ready") return { word: "enough", share: 1 };
  if (c.sessions === 0) return { word: "none yet", share: 0 };
  if (c.toGo === null) return { word: c.sessions < needed ? `${String(needed - c.sessions)} to go at least` : "out of reach", share: 0 };
  if (c.toGo > OUT_OF_REACH) return { word: "out of reach", share: c.sessions / (c.sessions + c.toGo) };
  // The size of the gap says enough while its range still holds zero: the next session may settle it.
  if (c.toGo === 0) return { word: "close", share: 0.98 };
  return { word: `${String(c.toGo)} to go`, share: c.sessions / (c.sessions + c.toGo) };
}

/** "2 leaning, 4 too early, 1 not started". */
export function restOf(changes: readonly MeicChange[]): string {
  const later = changes.filter((c) => c.state === "later").length;
  const n = (r: MeicChange["reading"]) => changes.filter((c) => c.state !== "later" && c.reading === r).length;
  return [[n("leaning"), "leaning"] as const, [n("too_early"), "too early"] as const, [later, "not started"] as const]
    .filter(([k]) => k > 0)
    .map(([k, word]) => `${String(k)} ${word}`)
    .join(", ");
}

/** One scale for a card's bars, over the ranges it draws: a wild past study never flattens the arms running. */
export const axisOf = (drawn: readonly MeicChange[], needed: number) =>
  roundAxis(drawn.flatMap((c) => (c.sessions < needed ? [] : [...(c.range ?? []), c.gap ?? 0])));

/** The past ones long enough to read first, then the newest. */
export const pastInOrder = (x: MeicChanges) =>
  [...x.past].sort((a, b) => Number(b.sessions >= x.needed) - Number(a.sessions >= x.needed) || (b.last ?? "").localeCompare(a.last ?? ""));

/** The first sessions' ranges run far past the rest, so the scale is taken without them and they run off it. */
export function pathScale(path: MeicChange["path"]): number[] {
  const settled = path.length > 6 ? path.slice(4) : path;
  return ticksOf(Math.min(...settled.map((p) => p[2])), Math.max(...settled.map((p) => p[3])));
}

/** The session counts named under the chart: the first, every tenth, and the last, none on top of another. */
export function pathLabels(from: number, to: number): number[] {
  const tens: number[] = [];
  for (let n = 10; n < to; n += 10) if (n > from && to - n > (to - from) / 6 && n - from > (to - from) / 12) tens.push(n);
  return to === from ? [from] : [from, ...tens, to];
}

const KINDS: Record<string, string> = {
  stop_rule_changed: "Stop rule",
  stop_changed: "Stops",
  delta_source_changed: "Strike choice",
  process_throttling: "Loop speed",
  gate_changed: "Entry gates",
  credit_floor_changed: "Credit floor",
  config_changed: "Settings",
  arm_added: "Arm added",
};
/** A rule change's kind in plain words; one not known here reads as the log spells it. */
export function kindWord(kind: string): string {
  const spelled = kind.replace(/_/g, " ");
  return KINDS[kind] ?? `${spelled.charAt(0).toUpperCase()}${spelled.slice(1)}`;
}

/** Where a day falls between two others, as a share of the way. */
export function between(day: string, from: string, to: string): number {
  const at = (d: string) => Date.parse(`${d}T12:00:00Z`);
  const span = at(to) - at(from);
  return span <= 0 ? 0 : Math.min(1, Math.max(0, (at(day) - at(from)) / span));
}

/** The first of each month inside a span, with where it falls. */
export function monthsIn(from: string, to: string): Array<{ day: string; at: number }> {
  const out: Array<{ day: string; at: number }> = [];
  const d = new Date(`${from.slice(0, 7)}-01T12:00:00Z`);
  for (;;) {
    const day = d.toISOString().slice(0, 10);
    if (day > to) return out;
    if (day >= from) out.push({ day, at: between(day, from, to) });
    d.setUTCMonth(d.getUTCMonth() + 1);
  }
}
