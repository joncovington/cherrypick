/** Automations › positions in words and places: a trade's strikes as a phrase, the line its symbol's trades share, and
 *  the stretches its graphs draw. Every figure is the module's (`cli open`). */
import type {
  AutomationDayLeg,
  AutomationDayNextExit,
  AutomationOpenNear,
  AutomationOpenPath,
  AutomationOpenTrade,
  AutomationsOpen,
} from "@console/shared";

export type Order = "soonest" | "nearest" | "most" | "best" | "worst";
export const ORDERS: Array<{ id: Order; label: string }> = [
  { id: "soonest", label: "soonest to close" },
  { id: "nearest", label: "nearest a sold strike" },
  { id: "most", label: "most it can lose" },
  { id: "best", label: "best net first" },
  { id: "worst", label: "worst net first" },
];

/** One with no figure goes last, whichever way the list runs. The module's own order is soonest first. */
export function ordered(trades: readonly AutomationOpenTrade[], by: Order): AutomationOpenTrade[] {
  if (by === "soonest") return [...trades];
  const key: Record<Exclude<Order, "soonest">, (t: AutomationOpenTrade) => number | null> = {
    nearest: (t) => t.near?.pct ?? null,
    most: (t) => (t.maxLoss === null ? null : -t.maxLoss),
    best: (t) => (t.net === null ? null : -t.net),
    worst: (t) => t.net,
  };
  const at = (t: AutomationOpenTrade) => key[by](t) ?? Infinity;
  return [...trades].sort((a, b) => (at(a) === at(b) ? 0 : at(a) - at(b)));
}

const RIGHT: Record<string, string> = { P: "put", C: "call" };
type Strike = Pick<AutomationDayLeg, "right" | "side" | "strike">;
const named = (legs: readonly Strike[]) => {
  const seen = new Set<string>();
  const list = [...legs].sort((a, b) => (a.strike ?? 0) - (b.strike ?? 0));
  for (const l of list) seen.add(`${l.strike ?? "n/r"} ${RIGHT[l.right ?? ""] ?? l.right ?? ""}`.trim());
  return [...seen].join(", ");
};

/** "2445 put, 2500 call" where the same strikes are sold and bought on two dates, else what it sold and what it owns. */
export function strikeWords(legs: readonly Strike[]): string {
  if (legs.length === 0) return "strikes n/r";
  const sold = legs.filter((l) => (l.side ?? 0) < 0);
  const own = legs.filter((l) => (l.side ?? 0) >= 0);
  const apart = own.filter((l) => !sold.some((s) => s.strike === l.strike && s.right === l.right));
  if (sold.length === 0) return `owns ${named(own)}`;
  if (own.length > 0 && apart.length === 0) return named(sold);
  return `sold ${named(sold)}${apart.length === 0 ? "" : `, owns ${named(apart)}`}`;
}

const TOUCHING = 0.05;
/** It sold a strike and its symbol has no price, so how near it is cannot be said. */
export const unplaced = (t: Pick<AutomationOpenTrade, "near" | "legs">): boolean =>
  t.near === null && t.legs.some((l) => (l.side ?? 0) < 0);

export function nearWords(t: Pick<AutomationOpenTrade, "near" | "legs">): string {
  const n = t.near;
  if (n === null) return unplaced(t) ? "no price yet" : "none sold";
  const side = RIGHT[n.right]!;
  if (Math.abs(n.pct) < TOUCHING) return `at the ${side}`;
  return `${side} ${Math.abs(n.pct).toFixed(1)}% ${n.past ? "past" : "away"}`;
}

/** "above the put it sold": a put is passed from above, a call from below. */
export const sidePhrase = (n: AutomationOpenNear): string =>
  `${(n.right === "P") !== n.past ? "above" : "below"} the ${RIGHT[n.right]!} it sold`;

const ACTS: Record<AutomationDayNextExit["how"], [string, string]> = {
  close: ["close", "closes"],
  roll: ["roll", "rolls"],
  settle: ["expire", "expires"],
};
/** What a set of trades does on its day: "close", "close or roll"; "rolls" for one. */
export const comesDue = (hows: ReadonlyArray<AutomationDayNextExit["how"]>, n = 2): string =>
  (hows.length === 0 ? (["close"] as const) : hows).map((h) => ACTS[h][n === 1 ? 1 : 0]).join(" or ");

/** "Thu, Jan 21". */
export const ended = (session: string): string =>
  new Date(`${session}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });

export interface Scale {
  lo: number;
  hi: number;
}

/** One line for each symbol, over every strike and price its open trades have. */
export function priceScales(doc: Pick<AutomationsOpen, "trades" | "prices">): Record<string, Scale> {
  const seen: Record<string, number[]> = {};
  for (const t of doc.trades) {
    const at = (seen[t.symbol] ??= []);
    at.push(...t.legs.flatMap((l) => l.strike ?? []), ...(t.entrySpot === null ? [] : [t.entrySpot]));
    const now = doc.prices[t.symbol]?.spot;
    if (now !== undefined) at.push(now);
  }
  return Object.fromEntries(
    Object.entries(seen)
      .filter(([, v]) => v.length > 0)
      .map(([s, v]) => {
        const [lo, hi] = [Math.min(...v), Math.max(...v)];
        const pad = (hi - lo || Math.abs(hi) * 0.02 || 1) * 0.06;
        return [s, { lo: lo - pad, hi: hi + pad }];
      }),
  );
}
export const toPlace = (v: number, s: Scale): number => (100 * (v - s.lo)) / (s.hi - s.lo);

/* --- the graphs ----------------------------------------------------------------------------- */

const FULL_DAY = 390;

/** Where a mark stands across the graph, in percent: each trading day an equal share, a half day's rest left empty. */
export const placeIn = (p: Pick<AutomationOpenPath, "openMinute" | "sessions">, day: number, minute: number): number =>
  (100 * (day + Math.min(1, Math.max(0, (minute - p.openMinute) / FULL_DAY)))) / p.sessions.length;

/** One series of the path as the lines to draw, [x, value]: broken at each night, at a mark without it and at a missed
 *  stretch, so no line stands for prices nobody recorded. */
export function runs(p: AutomationOpenPath, which: "price" | "net"): Array<Array<[number, number]>> {
  const out: Array<Array<[number, number]>> = [];
  let last: { day: number; minute: number } | null = null;
  for (const [day, minute, price, net] of p.points) {
    const v = which === "price" ? price : net;
    if (v === null) {
      last = null;
      continue;
    }
    if (last === null || last.day !== day || minute - last.minute > p.gapMinutes) out.push([]);
    out[out.length - 1]!.push([placeIn(p, day, minute), v]);
    last = { day, minute };
  }
  return out;
}

const LABELS = 5;
/** The days named under the graphs: all of a few, else every second, third, ... */
export function dayTicks(n: number): number[] {
  const step = Math.ceil(n / LABELS);
  return Array.from({ length: Math.ceil(n / step) }, (_, i) => i * step);
}
