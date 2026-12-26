import { meicSetApartGroup, type MeicEnding } from "@console/shared";
import type { ForestArm, ForestPosition, MeicForest } from "../pages/Meic/MeicForestCard";

/** The forest tab's figures, worked out from the forest read: one session, one symbol, every arm. */

const cents = (v: number) => Math.round(v * 100) / 100 + 0;
/** Payoffs are sums of cents: under half a cent is no money. */
const HAIR = 0.005;

/** An arm's condors in the symbol drawn. */
export interface Book {
  arm: string;
  /** Control or a past advisor arm: in no sum. */
  apart: boolean;
  /** Every condor it entered. */
  entered: ForestArm;
  /** The ones it still holds, a condor with one side stopped included; null for none. */
  held: ForestArm | null;
}

/** Whether the session still holds anything: until it does not, a book is what is still open. */
export const stillOpen = (f: Pick<MeicForest, "arms">): boolean => f.arms.length > 0;

export function forestBooks(f: Pick<MeicForest, "arms" | "asEntered">): Book[] {
  return f.asEntered.map((a) => ({
    arm: a.arm,
    apart: meicSetApartGroup(a.arm) !== null,
    entered: a,
    held: f.arms.find((h) => h.arm === a.arm) ?? null,
  }));
}

const isOpen = (p: ForestPosition) => p.ending === null || p.ending === "part";

export interface BookMoney {
  condors: number;
  /** Not ended: the whole of each and the held side of a half-stopped one. */
  open: number;
  closed: number;
  /** What the open condors pay at the price drawn, before fees. A half-stopped one's booked side is in it. */
  here: number | null;
  /** Of the closed condors. Each null where one of them does not have it. */
  atSettle: number | null;
  /** What ending them before the close changed, by how they ended: gross less the payoff at the settle. */
  stops: number | null;
  early: number | null;
  gross: number | null;
  fees: number | null;
  /** Null where the ledger never split it out of the fees. */
  settlementFees: number | null;
  net: number | null;
  stopped: number;
  closedEarly: number;
}

/**
 * A book's money. The closed condors' rows add to the net: payoff at the settle, what the stops changed,
 * what closing early changed, fees, settlement fees. An open condor is only in `here`, so what a
 * half-stopped one has booked is never counted twice.
 */
export function bookMoney(positions: ForestPosition[], settled: boolean): BookMoney {
  const open = positions.filter(isOpen);
  const closed = positions.filter((p) => !isOpen(p));
  const sum = (list: ForestPosition[], of: (p: ForestPosition) => number | null): number | null => {
    let n = 0;
    for (const p of list) {
      const v = of(p);
      if (v === null) return null;
      n += v;
    }
    return cents(n);
  };
  const early = closed.filter((p) => p.ending === "early");
  const stopped = closed.filter((p) => p.stopped && p.ending !== "early");
  const changed = (list: ForestPosition[]) =>
    settled ? sum(list, (p) => (p.gross === null || p.atSpot === null ? null : p.gross - p.atSpot)) : null;
  const [byStops, byEarly] = [changed(stopped), changed(early)];
  const settlementFees = sum(closed, (p) => p.settlementFees);
  // With one of them unsplit, the whole book's settlement is read in its fees.
  const fees = sum(closed, (p) => (p.fees === null ? null : p.fees + (settlementFees === null ? (p.settlementFees ?? 0) : 0)));
  const net = sum(closed, condorNet);
  // Each figure is rounded once, over the whole book. The first row is worked back from the net, so it
  // takes the odd cent and the rows add up.
  const gross = net === null || fees === null ? sum(closed, (p) => p.gross) : cents(net + fees + (settlementFees ?? 0));
  const atSettle = gross === null || byStops === null || byEarly === null ? null : cents(gross - byStops - byEarly);
  return {
    condors: positions.length,
    open: open.length,
    closed: closed.length,
    here: sum(open, (p) => p.atSpot),
    atSettle,
    stops: byStops,
    early: byEarly,
    gross,
    fees,
    settlementFees,
    net,
    stopped: stopped.length,
    closedEarly: early.length,
  };
}

/** A book's payoff at the price drawn, the same figure as its card's first row; null where a condor has none. */
export function payAll(a: Pick<ForestArm, "positions">, settled: boolean): number | null {
  const m = bookMoney(a.positions, settled);
  if (settled && m.open === 0) return m.atSettle;
  const each = a.positions.map((p) => p.atSpot);
  return each.some((v) => v === null) ? null : cents(each.reduce<number>((n, v) => n + v!, 0));
}

/** A closed condor's own net; null where its fees are not known. */
export function condorNet(p: ForestPosition): number | null {
  return p.gross === null || p.fees === null ? null : p.gross - p.fees - (p.settlementFees ?? 0);
}

/** The list's figure for one arm or several: their net, or before the close what their open condors pay here. */
export function listValue(books: Book[], open: boolean): number | null {
  if (!open)
    return bookMoney(
      books.flatMap((b) => b.entered.positions),
      false,
    ).net;
  const held = books.flatMap((b) => b.held?.positions ?? []);
  return held.length === 0 ? null : bookMoney(held, false).here;
}

/** The list's order: best first, an arm with no figure after the rest, control and past advisor arms last. */
export function listOrder(books: Book[], open: boolean): Book[] {
  const v = new Map(books.map((b) => [b.arm, listValue([b], open) ?? -Infinity]));
  const by = (a: Book, b: Book) => {
    const [x, y] = [v.get(a.arm)!, v.get(b.arm)!];
    return x === y ? a.arm.localeCompare(b.arm) : y > x ? 1 : -1;
  };
  return [...books].sort((a, b) => Number(a.apart) - Number(b.apart) || by(a, b));
}

/** The book the tab draws: the one picked, else the page's arm, else the one with the most condors, control
 *  and past advisor arms only where nothing else entered. Null is every arm. */
export function focusOf(books: Book[], open: boolean, picked: string | null | undefined, page: string | null): Book | null {
  if (picked === null) return null;
  const has = (arm: string | null | undefined) => books.find((b) => b.arm === arm);
  const asked = has(picked) ?? has(page);
  if (asked !== undefined) return asked;
  const size = (b: Book) => (open ? (b.held?.positions.length ?? 0) : b.entered.positions.length);
  const most = listOrder(books, open).sort((a, b) => Number(a.apart) - Number(b.apart) || size(b) - size(a));
  return most[0] ?? null;
}

/** Books on one price grid added into one line. */
export function addUp(books: ForestArm[]): number[] {
  const n = books[0]?.prices.length ?? 0;
  return Array.from({ length: n }, (_, i) => cents(books.reduce((s, b) => s + (b.pnl[i] ?? 0), 0)));
}

/** A stretch of prices where a book pays. A null end runs past every strike. */
export interface Zone {
  from: number | null;
  to: number | null;
}

export function payZones(prices: number[], pnl: number[]): Zone[] {
  const pays = (v: number) => v > HAIR;
  const out: Zone[] = [];
  // Straight between grid points, so the edge is where the line meets zero.
  const cross = (i: number) => {
    const [a, b] = [pnl[i - 1]!, pnl[i]!];
    return prices[i - 1]! + ((prices[i]! - prices[i - 1]!) * a) / (a - b);
  };
  let at: Zone | null = null;
  pnl.forEach((v, i) => {
    if (pays(v) && at === null) at = { from: i === 0 ? null : cross(i), to: null };
    else if (!pays(v) && at !== null) {
      out.push({ from: at.from, to: cross(i) });
      at = null;
    }
  });
  if (at !== null) out.push(at);
  return out;
}

/** How far the price is from the nearest edge of the stretch it is in: "outside" where the book does not
 *  pay, null where nothing bounds it. */
export function roomAt(zones: Zone[], spot: number): { below: number | null; above: number | null; least: number | null } | "outside" {
  const z = zones.find((q) => (q.from === null || spot > q.from) && (q.to === null || spot < q.to));
  if (z === undefined) return "outside";
  const below = z.from === null ? null : spot - z.from;
  const above = z.to === null ? null : z.to - spot;
  return { below, above, least: below === null ? above : above === null ? below : Math.min(below, above) };
}

export type Ending = MeicEnding | null;

/** Condors of one arm with the same strikes that ended the same way, on one line. */
export interface CondorRow {
  key: string;
  arm: string;
  ids: string[];
  putStrike: number;
  callStrike: number;
  putWing: number;
  callWing: number;
  ending: Ending;
  held: "put" | "call" | null;
  /** The closed condors' net; null where unknown. */
  net: number | null;
  /** What came in at entry, whole position. */
  credit: number;
}

export function condorRows(books: ForestArm[]): CondorRow[] {
  const rows = new Map<string, CondorRow>();
  books.forEach((b, k) => {
    for (const p of b.positions) {
      const putWing = p.putWing ?? p.wingWidth;
      const callWing = p.callWing ?? p.wingWidth;
      const key = [k, p.putStrike, p.callStrike, putWing, callWing, p.ending ?? "open", p.held ?? ""].join("|");
      const net = condorNet(p);
      const credit = p.netCredit * 100 * p.quantity;
      const r = rows.get(key);
      if (r === undefined) {
        rows.set(key, {
          key,
          arm: b.arm,
          ids: [p.icOrderId],
          putStrike: p.putStrike,
          callStrike: p.callStrike,
          putWing,
          callWing,
          ending: p.ending,
          held: p.held ?? null,
          net,
          credit,
        });
      } else {
        r.ids.push(p.icOrderId);
        r.net = r.net === null || net === null ? null : r.net + net;
        r.credit += credit;
      }
    }
  });
  const order = new Map(books.map((b, k) => [b.arm, k]));
  return [...rows.values()].sort(
    (a, b) =>
      order.get(a.arm)! - order.get(b.arm)! || a.putStrike - b.putStrike || a.callStrike - b.callStrike || a.key.localeCompare(b.key),
  );
}
