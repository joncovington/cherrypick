/** Automations › decisions in words and places: what a square is called, which one opens, and where a reading is
 *  drawn. What each decision was, and why, is the module's (`cli decided`). */
import type {
  AutomationDecidedCell,
  AutomationDecidedOne,
  AutomationDecidedRow,
  AutomationDecidedRule,
  AutomationDecisionKind,
  AutomationEnded,
  AutomationsDecided,
  AutomationTry,
} from "@console/shared";
import { endedWords } from "./automationsClosed";
import { clock12 } from "./earningsToday";
import { ordinal, plural } from "./format";

/** In the order the bar and the legend draw them. */
export const KINDS: ReadonlyArray<{ id: AutomationDecisionKind; words: string }> = [
  { id: "entered", words: "entered" },
  { id: "full", words: "already full" },
  { id: "rule", words: "its rules said no" },
  { id: "unplaced", words: "no trade to place" },
  { id: "no_data", words: "no data" },
  { id: "pending", words: "still to decide" },
];
export const kindWords = (k: string): string => KINDS.find((x) => x.id === k)?.words ?? "not due";

const lower = (s: string) => (/^[A-Z]{2}/.test(s) ? s : s.charAt(0).toLowerCase() + s.slice(1));

/** "its rules said no, stochastic too low"; the reason alone is enough where it is the kind again. */
export function saidOf(kind: AutomationDecisionKind | null, out: string | null): string {
  const words = kind === null ? "not due" : kindWords(kind);
  const why = out === null ? null : lower(out);
  return why === null || why === words ? words : `${words}, ${why}`;
}

/** A square, as it is read out and hovered. */
export function cellWords(c: AutomationDecidedCell): string {
  const closed = c.ended - c.rolled;
  return [
    saidOf(c.kind, c.out),
    ...(closed > 0 ? [`${plural(closed, "trade")} ended`] : []),
    ...(c.rolled > 0 ? [`${plural(c.rolled, "trade")} rolled`] : []),
  ].join(", ");
}

/** 825 as "1:45 PM". */
export const minuteWords = (m: number): string =>
  clock12(`${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`);

/** "1:00 to 1:04 PM"; one minute is itself. */
export function spanWords(a: number, b: number): string {
  const [from, to] = [minuteWords(a), minuteWords(b)];
  if (a === b) return from;
  return from.slice(-2) === to.slice(-2) ? `${from.slice(0, -3)} to ${to}` : `${from} to ${to}`;
}

/* --- the square picked ---------------------------------------------------------------------- */

export interface Picked {
  row: AutomationDecidedRow;
  cell: AutomationDecidedCell;
}

/** Which decision of a day opens when none is named: the ones with most to say first. */
const FIRST: Array<AutomationDecisionKind | null> = ["rule", "unplaced", "no_data", "full", "entered", "pending", null];

/** The one the address names where the page shows it; else that automation's or that day's own, else the latest. */
export function pickedOf(t: AutomationsDecided, name: string | null, date: string | null): Picked | null {
  const all = t.rows.flatMap((row) => row.cells.map((cell) => ({ row, cell })));
  const on = (day: string) => all.filter((p) => p.cell.session === day);
  const latest = (ps: Picked[]) => ps.reduce<string | null>((d, p) => (d === null || p.cell.session > d ? p.cell.session : d), null);
  const day = date !== null && on(date).length > 0 ? date : (latest(all.filter((p) => p.cell.kind !== null)) ?? latest(all));
  if (day === null) return null;
  const there = on(day);
  return there.find((p) => p.row.name === name) ?? FIRST.flatMap((k) => there.filter((p) => p.cell.kind === k))[0] ?? null;
}

/** The last column drawn (exclusive) of `size`: where the reader left it, or else the newest that show the pick. */
export function lastColumn(n: number, size: number, at: number, left: number | null): number {
  if (left !== null) return Math.max(Math.min(size, n), Math.min(n, left));
  return at < 0 || at >= n - size ? n : Math.min(n, Math.max(size, at + Math.ceil(size / 2)));
}

/* --- one decision --------------------------------------------------------------------------- */

export interface Tile {
  from: number;
  to: number;
  tries: number;
  entered: boolean;
  read: string | null;
  word: string;
}
/** Tiles drawn; the tries before them are counted. */
export const TILES = 10;

/** Its tries a minute at a time, with a run that read the same and went the same as one. */
export function tilesOf(tries: readonly AutomationTry[]): { tiles: Tile[]; before: number } {
  const out: Tile[] = [];
  for (const t of tries) {
    const last = out.at(-1);
    if (last !== undefined && !t.entered && !last.entered && last.read === t.read && last.word === t.word) {
      last.to = t.minute;
      last.tries += 1;
    } else out.push({ from: t.minute, to: t.minute, tries: 1, entered: t.entered, read: t.read, word: t.word });
  }
  const tiles = out.slice(-TILES);
  return { tiles, before: tries.length - tiles.reduce((n, t) => n + t.tries, 0) };
}

const ORDINAL = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"];
/** "on its third try". */
export function tryWords(n: number): string {
  return `on its ${ORDINAL[n - 1] ?? ordinal(n)} try`;
}

/** What the "Due" row needed: its window, and room for one more. */
export function dueWords(d: Pick<AutomationDecidedOne, "window" | "maxOpen">, room: boolean): string | null {
  const when = d.window === null ? null : spanWords(...d.window);
  const held = !room || d.maxOpen === null ? null : d.maxOpen === 1 ? "none held" : `fewer than ${d.maxOpen} held`;
  return [when, held].filter((x) => x !== null).join(", ") || null;
}

/* --- that day, in order --------------------------------------------------------------------- */

export type LogRow =
  | { at: number; kind: "decision"; row: AutomationDecidedRow; cell: AutomationDecidedCell }
  | { at: number; kind: "end"; trade: AutomationEnded };

/** Every decision and every trade that ended that day, by the clock; a settlement is booked before the open.
 *  `times` is when each was first decided, as recorded; without it, when its window opens now. */
export function dayLog(t: AutomationsDecided, day: string, times: Record<string, number>): LogRow[] {
  const made = t.rows.flatMap((row) =>
    row.cells
      .filter((c) => c.session === day && c.kind !== null)
      .map((cell): LogRow => {
        const at = cell.kind === "entered" ? (cell.minute ?? times[row.name]) : (times[row.name] ?? cell.minute);
        return { at: at ?? 9999, kind: "decision", row, cell };
      }),
  );
  const over = (t.ends.find((e) => e.session === day)?.trades ?? []).map((trade): LogRow => ({
    at: trade.minute ?? -1,
    kind: "end",
    trade,
  }));
  const name = (r: LogRow) => (r.kind === "end" ? r.trade.name : r.row.name);
  return [...made, ...over].sort((a, b) => a.at - b.at || name(a).localeCompare(name(b)));
}

/** "settled its Jan 19 trade", "closed its Jan 13 trade, on its closing day". */
export function endWords(e: AutomationEnded, day: string): string {
  if (e.reason === "settlement") return `settled its ${day} trade`;
  return e.reason === "roll" ? `rolled its ${day} trade` : `closed its ${day} trade, ${endedWords(e.reason)}`;
}

/* --- one rule on every session -------------------------------------------------------------- */

/** The heights to draw between: the rule's own scale, or what its readings and its range take in, with some air. */
export function ruleScale(r: Pick<AutomationDecidedRule, "scale" | "points" | "bounds">): { lo: number; hi: number } {
  if (r.scale !== null) return { lo: r.scale[0], hi: r.scale[1] };
  const all = [...r.points.flatMap((p) => (p.value === null ? [] : [p.value])), ...r.bounds.map((b) => b.value)];
  const [lo, hi] = [Math.min(...all), Math.max(...all)];
  const air = (hi - lo || Math.abs(hi) || 1) * 0.12;
  return { lo: lo - air, hi: hi + air };
}

/** The end of the range a reading stands against: the nearer. */
export const against = (v: number, r: Pick<AutomationDecidedRule, "bounds">): number | null =>
  r.bounds.reduce<number | null>((n, b) => (n === null || Math.abs(b.value - v) < Math.abs(n - v) ? b.value : n), null);

/** A few of `n` places, the first and the last among them. */
export function ticksOf(n: number, most = 4): number[] {
  if (n <= most) return Array.from({ length: n }, (_, i) => i);
  return Array.from({ length: most }, (_, i) => Math.round((i * (n - 1)) / (most - 1)));
}
