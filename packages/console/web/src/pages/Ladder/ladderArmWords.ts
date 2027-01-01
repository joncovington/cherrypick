/** One ladder arm's page in words and places. No dollar is worked out here: prices, percents and sums arrive from the module. */
import type { LadderArms, LadderArmsRow, LadderChange, LadderChanges, LadderLotApart, LadderRuleChange } from "@console/shared";
import { plural } from "../../lib/format";
import { nearestBuy, stopped } from "./LadderArmsTab";
import { pct, ruleSide } from "../../lib/ladderWords";
import { buysWords } from "./LadderChangesTab";
import { lotSize } from "./LadderLots";
import { spreadLabels } from "./LadderParts";

const p2 = (v: number) => v.toFixed(2);
const list = (xs: string[]) => (xs.length < 2 ? (xs[0] ?? "") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)!}`);

/* ---------------------------------------------------------------- the rule */

export type Said = [head: string, more: string];

/** Where it buys, when it sells and how much it may hold: a line each, with what goes under it. Null for an arm that is off. */
export function ruleSaid(a: Pick<LadderArmsRow, "rule" | "room" | "levels" | "lots">): { buys: Said; sells: Said; room: Said } | null {
  if (a.rule === null) return null;
  const { entry, target } = a.rule;
  const [drop, sell] = [ruleSide(a.rule, "drop"), ruleSide(a.rule, "gain")];
  const d = pct(drop.flat);
  const buys: Record<string, Said> = {
    session: [`${d} steps under yesterday's close`, "one lot at each step, every session"],
    once: [`${d} under yesterday's close`, "at most one buy a day in each fund"],
    chain: [`${d} under the last lot bought`, "under yesterday's close when none is open"],
    close_reset: [`${d} steps under the latest 4 PM close`, "the levels move at 4 PM, not overnight"],
  };
  const gain = `${pct(sell.flat)} over cost`;
  /** With each fund the arm trades by a percentage of its own after it. */
  const own = ([head, more]: Said, funds: string[]): Said => [head, [more, ...funds].filter((x) => x !== "").join("; ")];
  const sells: Said =
    target.hold_days === null
      ? [gain, "no stop, no time limit"]
      : [
          `${gain} to day ${String(target.hold_days)}`,
          `then breakeven, then ${pct(target.floor ?? 0)} of cost from day ${String((target.breakeven_days ?? 0) + 1)}`,
        ];
  const funds = Object.keys(a.levels);
  const caps = [...new Set((a.room?.per_fund ?? []).map((f) => f.lots))];
  // The total counts the lots of a fund it no longer trades, which the limit per fund does not.
  const dropped = a.lots.some((l) => !funds.includes(l.symbol));
  const each = caps.length === 1 ? caps[0]! : null;
  // With such a lot held, the limit across funds is said only where it is the one that bites.
  const total = a.room === null || (dropped && (each === null || a.room.lots >= each * funds.length)) ? null : a.room.lots;
  const room: Said =
    a.room === null
      ? ["n/r", ""]
      : [
          [
            ...(each !== null && (funds.length > 1 || total === null) ? [`${String(each)} per fund`] : []),
            ...(total !== null ? [`${funds.length > 1 && each !== null ? String(total) : plural(total, "lot")} in all`] : []),
          ].join(", ") || "a limit for each fund",
          `${lotSize(a.room).replace(/\.00\b/g, "")} lots, ${funds.length === 1 ? `${funds[0]!} only` : list(funds)}`,
        ];
  return { buys: own(buys[entry] ?? [buysWords(a.rule), ""], drop.own), sells: own(sells, sell.own), room };
}

/* ---------------------------------------------------------------- its ladder */

export interface Rung {
  key: string;
  kind: "sale" | "bid" | "buy";
  /** How far from the bid, in percent of it: above zero for a sale still to come. */
  at: number;
  price: number;
  words: string;
  more: string;
}

/** The funds it trades or holds, in the module's order. */
export const fundsOf = (a: Pick<LadderArmsRow, "levels" | "lots">, funds: LadderArms["funds"]): string[] => {
  const held = a.lots.map((l) => l.symbol);
  const known = funds.map((f) => f.symbol);
  return [...known.filter((s) => a.levels[s] !== undefined || held.includes(s)), ...new Set(held.filter((s) => !known.includes(s)))];
};

type Funds = LadderArms["funds"];
/** Whether the loop still sells the arm's lots: while the arm runs, on any fund, one the ladder no longer buys included. */
export const selling = (a: Pick<LadderArmsRow, "rule">): boolean => a.rule !== null;

/** A fund's bid; one the ladder no longer buys has the bid its lots were last marked at. */
export const bidOf = (a: Pick<LadderArmsRow, "lots">, funds: Funds, symbol: string): number | null => {
  const read = funds.find((f) => f.symbol === symbol);
  return read === undefined ? (a.lots.find((l) => l.symbol === symbol)?.bid ?? null) : (read.bid?.bid ?? null);
};

/** The lot closest to its sale, of those the loop still sells. */
export function nearestSale(a: LadderArmsRow): LadderArmsRow["next_sale"] {
  const going = a.lots.flatMap((l) =>
    l.to_go_pct === null || l.target === null || !selling(a) ? [] : [{ symbol: l.symbol, price: l.target, to_go_pct: l.to_go_pct }],
  );
  return going.sort((x, y) => x.to_go_pct - y.to_go_pct)[0] ?? null;
}

/** One fund's rungs from the top: each sale the loop still makes, the bid, and the next buy when one waits at a price. */
export function rungsOf(a: LadderArmsRow, funds: Funds, symbol: string): Rung[] {
  const bid = bidOf(a, funds, symbol);
  if (bid === null) return [];
  const sells = selling(a);
  const sales = a.lots.flatMap((l): Rung[] =>
    !sells || l.symbol !== symbol || l.target === null || l.to_go_pct === null
      ? []
      : [
          {
            key: l.position_id,
            kind: "sale",
            at: l.to_go_pct,
            price: l.target,
            words: `sells ${String(l.shares)}`,
            more: l.stage === "breakeven" ? "breakeven" : l.stage === "floor" ? "at a loss" : "",
          },
        ],
  );
  const next = a.next_buys[symbol] ?? null;
  const step = (a.levels[symbol]?.steps ?? []).findIndex((s) => s.price === next?.price);
  const buy: Rung[] =
    next === null || next.waits !== null || next.below_pct === null
      ? []
      : [
          {
            key: "buy",
            kind: "buy",
            // Not `-0` for a buy at the bid.
            at: 0 - next.below_pct,
            price: next.price,
            words: "next buy",
            more: step >= 0 && a.rule?.entry !== "chain" && a.rule?.entry !== "once" ? `step ${String(step + 1)}` : "",
          },
        ];
  const now: Rung = {
    key: "bid",
    kind: "bid",
    at: 0,
    price: bid,
    words: funds.some((f) => f.symbol === symbol) ? "bid now" : "last bid read",
    more: "",
  };
  return [...sales, now, ...buy].sort((x, y) => y.at - x.at);
}

export interface Scale {
  hi: number;
  lo: number;
  marks: number[];
}

/** One scale for every fund, in percent from the bid: at least 5 each way, with room past the outermost rung. */
export function scaleOf(at: readonly number[]): Scale {
  const [top, low] = [Math.max(5, ...at), Math.min(-5, ...at)];
  const pad = (top - low) * 0.06;
  const [hi, lo] = [top + pad, low - pad];
  const step = [5, 10, 20, 50, 100].find((s) => (hi - lo) / s <= 5) ?? 200;
  const marks: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) if (v !== 0) marks.push(v);
  return { hi, lo, marks };
}

export const LADDER_PX = 300;
/** Each rung's height in pixels and its label's, which gives way so that no two overlap. */
export function placed(rungs: readonly Rung[], s: Scale): Array<{ y: number; label: number }> {
  const ys = rungs.map((r) => ((s.hi - r.at) / (s.hi - s.lo)) * LADDER_PX);
  const labels = spreadLabels(ys, LADDER_PX, 24);
  return ys.map((y, i) => ({ y, label: labels[i]! }));
}

/** What a fund's ladder can still take: "Room for 1 more", or why no buy waits. */
export function roomSaid(a: LadderArmsRow, symbol: string, live: readonly string[]): string {
  if (!selling(a)) return a.lots.some((l) => l.symbol === symbol) ? "Switched off, so its lots are not sold" : "Switched off";
  // The read gives levels for every fund the arm buys, so a fund without them is here only for its lots.
  if (a.levels[symbol] === undefined) return "It buys no more of this fund, and still sells these lots";
  const stop = stopped(a, symbol, live);
  const up = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  if (stop !== null) return up(stop[1] === "" ? stop[0] : `${stop[0]}, ${stop[1]}`);
  const fund = a.room?.per_fund.find((f) => f.symbol === symbol);
  if (a.room === null || fund === undefined) return "";
  const more = Math.min(fund.lots - fund.taken, a.room.more);
  return more > 0 ? `Room for ${String(more)} more` : "No room for another full-size lot";
}

/** The buy nearest the bid in a sentence, or that none waits. */
export function buySaid(a: LadderArmsRow): string {
  if (a.rule === null) return "It is switched off and buys nothing.";
  const near = nearestBuy({ arms: [a] });
  if (near !== null)
    return near.below <= 0
      ? `The bid is at or under its next buy, ${near.symbol} at ${p2(near.price)}.`
      : `Nearest buy ${near.below.toFixed(1)}% lower, ${near.symbol} at ${p2(near.price)}.`;
  const unread = Object.entries(a.next_buys).find(([, n]) => n !== null && n.waits === null);
  return unread === undefined
    ? "No buy waits at a price now."
    : `Next buy, ${unread[0]} at ${p2(unread[1]!.price)}, with no bid on record.`;
}

/* ---------------------------------------------------------------- its change */

/** The reading in the lead's size, without the other arm's name: that stands beside it. */
export function gapWord(c: Pick<LadderChange, "state" | "direction" | "sessions">, least: number): string {
  const side = c.direction === "better" ? "ahead" : "behind";
  if (c.state === "short") return `${String(c.sessions)} of ${plural(least, "session")}`;
  return { ready: side, leaning: `leaning ${side}`, cant: "can't tell yet", same: "the same", unused: "not used yet" }[c.state];
}

/** How one lot came out differently in this arm and the one it is measured against. */
export function lotSaid(r: LadderLotApart): string {
  const [own, other] = [r.own, r.against];
  if (own === null) return other?.open === true ? "the other holds it, this arm never bought" : "the other sold it, this arm never bought";
  if (other === null) return own.open ? "it holds one, the other never bought" : "it sold, the other never bought";
  if (own.open !== other.open) return own.open ? "still open, the other sold" : "it sold, the other still holds";
  if (own.shares !== other.shares) return `${plural(own.shares, "share")}, not ${String(other.shares)}`;
  if (own.open) return "both still hold it";
  const at = { gain: "at the full gain", breakeven: "at breakeven", floor: "at a loss" };
  return own.stage !== null && other.stage !== null && own.stage !== other.stage
    ? `sold ${at[own.stage]}, not ${at[other.stage]}`
    : "bought or sold at another price or day";
}

/** The arms that change one of this arm's rules. */
export const measuredAgainst = (t: Pick<LadderChanges, "changes">, arm: string): LadderChange[] =>
  t.changes.filter((c) => c.against === arm);

/** The rule changes that touched this arm, from the day it began; one with no arm named reached them all. */
export const changesOf = (rules: readonly LadderRuleChange[], arm: string, since: string | null): LadderRuleChange[] =>
  rules.filter((r) => r.arms.includes(arm) || (r.arms.length === 0 && since !== null && r.date >= since));
