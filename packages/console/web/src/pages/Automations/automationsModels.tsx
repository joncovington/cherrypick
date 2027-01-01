import type { ReactNode } from "react";
import type {
  AutomationDayPosition,
  AutomationsEntryRow,
  AutomationsHistoryRow,
  AutomationsLeg,
  AutomationsLine,
  AutomationsOpenMark,
  AutomationsPosition,
  ModelledKind,
} from "@console/shared";
import { dollars, fmtCash, fmtMoney } from "../../lib/format";
import type { TradeCardLeg, TradeCardModel } from "../Live/TradeCard";

/**
 * automations' display transforms. Nothing here derives a result: the net, the costs and the drawdown are
 * the ledger's columns and the reader's sums. These only place them on cards and axes. The arms are
 * whatever the ledger names, so nothing below knows one.
 */

/** One automation's page. In the automations ledger an arm is the automation's name, so an arm links here too. */
export function automationHref(name: string): string {
  return `/automations/automation/${encodeURIComponent(name)}`;
}

/** How a trade's close was modelled rather than measured: the exit's kinds, or a settling estimate at its floor
 *  (an estimate is counted only as a floor: its own chip says it is an estimate). */
export function modelledOf(v: AutomationDayPosition): ModelledKind[] {
  const kinds = new Set<ModelledKind>(v.exit?.modelled ?? []);
  if (v.exit?.floorSettled === true || v.settling?.floorSettled === true) kinds.add("floor_settled");
  return [...kinds];
}

const money = (v: number | null): string => (v === null ? "—" : `$${dollars(v)}`);

/**
 * A P&L tile's foot: `base`, then, when some closed trades settled with a far leg at its floor (held to
 * the near expiry, a floor and not a measured close), how many and the P&L without them. The tile's value
 * stays the whole net.
 */
export function floorFoot(line: AutomationsLine | undefined, base: string): string {
  // A line from a server that predates the count carries neither field: it reads as no floor trades.
  const count = (line as { floorSettled?: number } | undefined)?.floorSettled ?? 0;
  if (line === undefined || count === 0) return base;
  const it = count === 1 ? "it" : "them";
  const without = line.netPriced === null ? `no measured trade without ${it}` : `P&L without ${it} ${fmtMoney(line.netPriced)}`;
  return `${base}; ${String(count)} settled at a floor, ${without}`;
}

/** The engine's exit kinds (`engine.exit_due`, `settle_position`) in words. */
const HOW: Record<string, string> = {
  touch: "closed on a spot touch",
  event: "closed ahead of an event",
  stop: "closed at its stop",
  trailing_stop: "closed at its trailing stop",
  profit_target: "closed at its profit target",
  delta: "closed on its delta exit",
  signal: "closed on its exit signal",
  dte: "closed on its days-left exit",
  time: "closed on the time exit",
  roll: "rolled: short bought back, long carried",
  hold: "closed after its sessions held",
  manual: "closed by hand",
  settlement: "held to the posted close",
  unknown: "not recorded",
};

export function howEnded(reason: string | null): string {
  return reason === null ? "closed" : (HOW[reason] ?? reason);
}

/** Every leg as one line of the order that opened the structure: sold legs STO, bought BTO. */
export function chainLegs(legs: readonly AutomationsLeg[], quantity: number, expiration: string): TradeCardLeg[] {
  return legs.map((l) => ({
    buy: l.side > 0,
    text: `${quantity} ${expiration} ${l.strike}${l.right}`,
    quote: l.role === "" ? null : l.role.replace(/_/g, " "),
  }));
}

/** The shape in a few words, from the legs alone: how many are sold, how many bought, and on which rights. */
export function shapeWords(legs: readonly AutomationsLeg[]): string {
  if (legs.length === 0) return "legs not recorded";
  const sold = legs.filter((l) => l.side < 0).length;
  const rights = [...new Set(legs.map((l) => l.right))].sort().join("/");
  return `${String(legs.length)} legs · ${String(sold)} sold, ${String(legs.length - sold)} bought · ${rights}`;
}

/** A line's curve with one point a session (the running net after the last trade that ended that day):
 *  a chart's time axis takes one value a day. */
export function dailyCurve(line: AutomationsLine): Array<{ x: string; y: number }> {
  const last = new Map<string, number>();
  for (const p of line.curve) last.set(p.x, p.y);
  return [...last.entries()].map(([x, y]) => ({ x, y }));
}

/** An open structure as a trade card: the order that opened it, then where it stands now. */
export function openModel(p: AutomationsPosition): TradeCardModel {
  const spot = p.mark?.spot ?? null;
  const mid = p.entryMid;
  const price = mid === null ? "—" : `${Math.abs(mid).toFixed(2)} ${mid >= 0 ? "cr" : "db"}`;
  return {
    key: p.positionId,
    symbol: p.symbol,
    spot: spot === null ? null : spot.toFixed(2),
    shape: `${p.arm} · ${shapeWords(p.legs)} · exp ${p.expiration}`,
    chips: <span className="chip">open</span>,
    // An open structure's headline is what it is worth now before costs: the cash in plus the mark.
    cash: p.unrealised,
    side: [`entered at ${price} at mid${p.quantity > 1 ? ` × ${String(p.quantity)}` : ""}`, `entered ${p.entrySession}`],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: p.mark?.value == null ? "no usable mark yet" : `marked ${p.mark.ts === "" ? "" : p.mark.ts.slice(11, 16)}`.trim(),
    open: { date: p.entrySession, price },
    legs: chainLegs(p.legs, p.quantity, p.expiration),
    after: [
      `now · close at mid ${p.mark?.value == null ? "—" : fmtCash(p.mark.value)}`,
      `entry ${fmtCash(p.entryValue)}`,
      p.capital === null ? "max loss not recorded" : `max loss ${money(p.capital)}`,
    ],
    foot: [`unrealised ${fmtCash(p.unrealised)}`, "entry + mark, before any cost"],
  };
}

/** The open marks of several automations added: undefined when none holds a position, and unmarked when any one is. */
export function sumOpen(list: Array<AutomationsOpenMark | undefined>): AutomationsOpenMark | undefined {
  const held = list.filter((o): o is AutomationsOpenMark => o !== undefined);
  if (held.length === 0) return undefined;
  const positions = held.reduce((s, o) => s + o.positions, 0);
  return { positions, marked: held.some((o) => o.marked === null) ? null : held.reduce((s, o) => s + o.marked!, 0) };
}

/** What stands where a net would, for a line with no closed trade: what it holds at its mark, never a green $0. */
export function openWords(open: AutomationsOpenMark | undefined): string {
  if (open === undefined) return "—";
  return open.marked === null ? `open · ${String(open.positions)} not marked yet` : `open ${fmtMoney(open.marked)} marked`;
}

/** A net cell: the net where the line has a closed trade, else what it holds open at its mark, never a green $0. */
export function netOrOpen(trades: number, net: ReactNode, open: AutomationsOpenMark | undefined): ReactNode {
  return trades > 0 ? net : <span className="muted">{openWords(open)}</span>;
}

/** The date a close was booked, with its expiry beside it when the two differ (a settlement books the morning after). */
function closedWords(r: AutomationsHistoryRow): string {
  const { date, expiry } = closedOn(r);
  return expiry === null ? `closed ${date}` : `booked ${date} · exp ${expiry}`;
}

export function closedOn(r: Pick<AutomationsHistoryRow, "bookedOn" | "exitSession">): { date: string; expiry: string | null } {
  const date = r.bookedOn ?? r.exitSession ?? "—";
  return { date, expiry: r.exitSession !== null && r.exitSession !== date ? r.exitSession : null };
}

/** A closed structure as a trade card: the order that opened it, then how it ended and the costs apart. */
export function closedModel(r: AutomationsHistoryRow): TradeCardModel {
  const price = r.price === null ? "—" : `${Math.abs(r.price).toFixed(2)} ${r.price >= 0 ? "cr" : "db"}`;
  const q = r.quantity ?? 1;
  return {
    key: r.positionId,
    symbol: r.symbol,
    spot: null,
    shape: `${r.arm} · ${shapeWords(r.legs)} · exp ${r.expiration}`,
    chips: <span className={`chip ${(r.netPnl ?? 0) >= 0 ? "chip-ok" : "chip-warn"}`}>{r.exitReason ?? "closed"}</span>,
    cash: r.netPnl,
    side: [`net at the suite's slippage model`, closedWords(r)],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: howEnded(r.exitReason),
    open: { date: r.entrySession, price },
    legs: chainLegs(r.legs, q, r.expiration),
    after: [
      `${howEnded(r.exitReason)} · exit ${fmtCash(r.exitCash)}`,
      `gross ${fmtCash(r.grossPnl)}`,
      `fees ${money(r.fees)} · settlement ${money(r.settlementFees)} · slippage ${money(r.slippage)}`,
    ],
    foot: [`net ${fmtCash(r.netPnl)}`, "gross − fees − settlement − slippage"],
  };
}
