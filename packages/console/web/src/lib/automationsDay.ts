/** Automations › today in words: the groups its list is drawn in, and dates and times as the page writes them.
 *  Every state, count and figure is the module's (`cli day`); these only place and name them. */
import type {
  AutomationDayAhead,
  AutomationDayAheadItem,
  AutomationDayCard,
  AutomationDayPosition,
  AutomationDecisionKind,
  AutomationsDay,
} from "@console/shared";
import { clock12 } from "./earningsToday";

export type DayGroup = AutomationDecisionKind | "off";

/** In the order the list draws them. */
export const DAY_GROUPS: Array<{ id: DayGroup; label: string; why: string }> = [
  { id: "entered", label: "Entered", why: "Its rules passed and it opened a trade." },
  { id: "pending", label: "Still to decide", why: "Its entry time has not come, or has not passed yet." },
  {
    id: "full",
    label: "Already full",
    why: "It was due, but it or its group already holds the most it may. That is not a rule saying no.",
  },
  { id: "rule", label: "Its rules said no", why: "It was due, and one of its entry rules was not met." },
  {
    id: "unplaced",
    label: "No trade to place",
    why: "Its rules passed, but no expiry or strike matched, a leg had no price, or the trade was too big for its budget.",
  },
  {
    id: "no_data",
    label: "No data",
    why: "It was due, but a price or a reading it needs was missing. This is a fault, not a decision.",
  },
  { id: "off", label: "Not due", why: "It does not enter on this day, but it had a trade open." },
];

/** A card's group is its decision's, never its trades': a full one still holds something. */
export const groupOf = (c: AutomationDayCard): DayGroup => (c.due && c.decision !== null ? c.decision.kind : "off");

export const byGroup = (cards: readonly AutomationDayCard[]) =>
  DAY_GROUPS.map((g) => ({ ...g, cards: cards.filter((c) => groupOf(c) === g.id) })).filter((g) => g.cards.length > 0);

/** The one shown when none is picked: the first that holds or traded something, in the list's order. */
export function firstPick(cards: readonly AutomationDayCard[]): AutomationDayCard | undefined {
  const listed = byGroup(cards).flatMap((g) => g.cards);
  return listed.find((c) => c.positions.length > 0) ?? listed[0];
}

export const isOpen = (v: AutomationDayPosition): boolean => v.state === "entered" || v.state === "held";

/** "4 of 5", or the count alone for one with no limit. */
export const openOf = (c: Pick<AutomationDayCard, "open" | "maxOpen">): string =>
  c.maxOpen === null ? String(c.open) : `${c.open} of ${c.maxOpen}`;

/** "1:00 to 1:04 PM" from "13:00–13:04". */
export function windowWords(window: string): string {
  const [from, to] = window.split("–").map(clock12);
  if (from === undefined || to === undefined) return window;
  return from.slice(-2) === to.slice(-2) ? `${from.slice(0, -3)} to ${to}` : `${from} to ${to}`;
}
export const windowStart = (window: string): string => clock12(window.split("–")[0]!);

export const toMinute = (hhmm: string): number => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

/** The newest minute any open trade was marked, and the trades a settling estimate is older than. */
export function markedAt(doc: AutomationsDay): string | null {
  const times = doc.cards
    .flatMap((c) => c.positions)
    .filter(isOpen)
    .flatMap((v) => v.mark?.time ?? []);
  return times.length === 0 ? null : times.reduce((a, b) => (b > a ? b : a));
}

/** Underlyings that missed the same stretch, together: [symbols, from, to]. */
export function gaps(doc: AutomationsDay): Array<{ symbols: string[]; from: string; to: string }> {
  const out = new Map<string, { symbols: string[]; from: string; to: string }>();
  for (const [sym, p] of Object.entries(doc.paths).sort(([a], [b]) => a.localeCompare(b))) {
    if (!p?.gap) continue;
    const { from, to } = p.gap;
    const at = out.get(`${from}|${to}`) ?? { symbols: [], from, to };
    at.symbols.push(sym);
    out.set(`${from}|${to}`, at);
  }
  return [...out.values()];
}

/** What is still to come today while anything is, else the next session. */
export function nextUp(doc: AutomationsDay): { today: boolean; list: AutomationDayAhead } | null {
  if (doc.later !== null && doc.later.items.length > 0) return { today: true, list: doc.later };
  return doc.ahead === null || doc.ahead.items.length === 0 ? null : { today: false, list: doc.ahead };
}

export const isFull = (i: AutomationDayAheadItem): boolean => i.kind === "due" && i.maxOpen != null && (i.holds ?? 0) >= i.maxOpen;

/** Where each short strike's label sits, in percent from the top: its own height, moved only as far as it takes
 *  to keep two from overlapping. */
export function spreadLabels(at: number[], gap: number): number[] {
  const order = at.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y);
  const out = [...at];
  let last = -Infinity;
  for (const o of order) {
    last = Math.max(o.y, last + gap);
    out[o.i] = last;
  }
  const over = Math.max(0, last - 100);
  return out.map((y) => y - over);
}

/** A graph of the day's path: its scale takes in a strike only while the path keeps a quarter of the height, so
 *  one sold far away is named at the edge rather than flattening the day. */
export function graphScale(path: readonly number[], strikes: readonly number[]): { lo: number; hi: number } {
  let lo = Math.min(...path);
  let hi = Math.max(...path);
  const most = 4 * Math.max(hi - lo, hi * 0.001);
  const near = [...strikes].sort((a, b) => Math.max(lo - a, a - hi) - Math.max(lo - b, b - hi));
  for (const k of near) {
    const [l, h] = [Math.min(lo, k), Math.max(hi, k)];
    if (h - l > most) continue;
    lo = l;
    hi = h;
  }
  const pad = (hi - lo || 1) * 0.08;
  return { lo: lo - pad, hi: hi + pad };
}
