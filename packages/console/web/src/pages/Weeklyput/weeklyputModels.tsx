import type { WeeklyputCycle, WeeklyputEntryRow, WeeklyputPosition, WeeklyputStatus } from "@console/shared";
import { fmtCash, fmtPctSigned } from "../../lib/format";
import { fmtStrike } from "../../lib/optionFormat";
import { WarnChip } from "../../components/WarnChip";
import type { TradeCardModel } from "../Live/TradeCard";

/**
 * weeklyput's display transforms. Nothing here derives a result: the cycle mean, the net and the
 * costs are the module's own columns and CLI answers. These only place them on cards and axes.
 */

/** item 57's bar: fewer finished cycles than this is a forward read, not a verdict. */
export const ITEM_57_CYCLES = 80;

export function fmtBp(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined) return "—";
  return `${v >= 0 ? "+" : "-"}${Math.abs(v).toFixed(digits)} bp`;
}

const money = (v: number | null): string =>
  v === null ? "—" : `$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/**
 * The cycle a name's row belongs to today: the one whose entry session is today; else the cycle held
 * now (entered on or before today, not yet expired); else the next one. Null when the ledger and the
 * calendar name none.
 */
export function pickCycle(status: WeeklyputStatus | undefined, entries: readonly WeeklyputEntryRow[]): string | null {
  if (status?.entryToday) return status.entryToday;
  const today = status?.date ?? null;
  const held = entries
    .filter((e) => today !== null && e.expiration >= today && e.entrySession <= today)
    .sort((a, b) => b.entrySession.localeCompare(a.entrySession));
  if (held[0] !== undefined) return held[0].expiration;
  if (status?.nextCycle) return status.nextCycle;
  return entries[0]?.expiration ?? null;
}

/**
 * Why the module will not enter today, in plain words, or null when it has no refusal to state. The
 * module's stored reason is never shown: a half day (early close) is "half day, not traded", and a
 * reason this page has no words for says only that nothing is entered.
 */
export function entryRefusedWords(status: Pick<WeeklyputStatus, "halfDay" | "entryRefused"> | undefined): string | null {
  if (status === undefined) return null;
  if (status.halfDay || status.entryRefused === "half_day_no_entries") return "half day, not traded";
  return status.entryRefused !== null ? "no entry today" : null;
}

export interface NameRow {
  symbol: string;
  /** pending, entered, missed, or "none" when the register has no row yet. */
  outcome: string;
  refusal: string | null;
  position: WeeklyputPosition | null;
}

/** One row per declared name for a cycle, in the declared order, the register's row beside it. */
export function cycleRows(
  cycle: string | null,
  names: readonly string[],
  entries: readonly WeeklyputEntryRow[],
  positions: readonly WeeklyputPosition[],
): NameRow[] {
  const mine = entries.filter((e) => e.expiration === cycle);
  const symbols = [...new Set([...names, ...mine.map((e) => e.symbol)])];
  return symbols.map((symbol) => {
    const e = mine.find((x) => x.symbol === symbol);
    const position = e?.positionId ? (positions.find((p) => p.positionId === e.positionId) ?? null) : null;
    return { symbol, outcome: e?.outcome ?? "none", refusal: e?.refusal ?? null, position };
  });
}

/** A position's strikes as one label: the short put's, or a spread's short over its long ("661/652"). */
export function strikeLabel(strike: number, longStrike: number | null | undefined): string {
  return longStrike == null ? fmtStrike(strike) : `${fmtStrike(strike)}/${fmtStrike(longStrike)}`;
}

/** Whether `arm` trades a spread, read from its own positions (a long leg on any of its cycles'
 *  names), never from its name. */
export function isSpreadArm(cycles: readonly WeeklyputCycle[], arm: string): boolean {
  return cycles.some((c) => c.arm === arm && Object.values(c.names).some((n) => n.longStrike != null));
}

/** The net over the capital held, as a percentage with its sign (a spread arm's measure). */
export function fmtOnCapital(v: number | null | undefined): string {
  return fmtPctSigned(v == null ? null : v * 100, 2);
}

/** How far spot sits from the strike, as a share of spot: positive is out of the money. */
export function distanceToStrike(p: WeeklyputPosition): number | null {
  const spot = p.mark?.spot ?? null;
  return spot === null || spot <= 0 ? null : (spot - p.strike) / spot;
}

export function distanceWords(p: WeeklyputPosition): string {
  const d = distanceToStrike(p);
  if (d === null) return "no spot recorded yet";
  const pct = `${(Math.abs(d) * 100).toFixed(1)}%`;
  return d >= 0 ? `spot ${pct} above the strike` : `spot ${pct} through the strike (in the money)`;
}

/** Each arm's cumulative per-cycle net in bp, oldest first: a finished cycle adds its own equal-weight
 *  mean. One line per arm, in the order the arms finished a first cycle: two arms finish cycles on the
 *  same expiry, so one line would hold two points on a date and add their means together. */
export function cumulativeBp(cycles: readonly WeeklyputCycle[]): Array<{ arm: string; points: Array<{ x: string; y: number }> }> {
  const lines = new Map<string, Array<{ x: string; y: number }>>();
  const totals = new Map<string, number>();
  for (const c of cycles.filter((c) => c.finished && c.cycleNetBp !== null).sort((a, b) => a.expiration.localeCompare(b.expiration))) {
    const total = (totals.get(c.arm) ?? 0) + (c.cycleNetBp as number);
    totals.set(c.arm, total);
    const points = lines.get(c.arm) ?? [];
    points.push({ x: c.expiration, y: Math.round(total * 10000) / 10000 });
    lines.set(c.arm, points);
  }
  return [...lines].map(([arm, points]) => ({ arm, points }));
}

const HOW: Record<string, string> = {
  expired: "expired worthless",
  settled: "settled in the money in cash",
  assigned: "assigned: the shares delivered and sold at the same close",
};

/**
 * One put as a trade card in the console's order-chain look: the sale as an STO leg at its mid, and a
 * last step saying where it stands (open: the mark and the distance to the strike) or how it ended
 * (the posted close, the exit cash, and the three costs apart). Whole-position dollars, signed.
 */
export function putModel(p: WeeklyputPosition): TradeCardModel {
  const open = p.status === "open";
  const q = p.quantity;
  const mid = p.entryMid;
  const spread = p.longStrike != null;
  // The net price, the reader's: the credit over the contracts (a spread's short mid less its long).
  const net = p.entryNetPrice ?? mid;
  const price = net === null ? "—" : `${net.toFixed(2)} cr`;
  const spot = p.mark?.spot ?? null;
  const quote = [
    p.entryBid !== null || p.entryAsk !== null ? `${p.entryBid ?? "—"} / ${p.entryAsk ?? "—"}` : "",
    p.entryDelta === null ? "" : `Δ ${p.entryDelta.toFixed(2)}`,
  ]
    .filter(Boolean)
    .join(" · ");
  const exposed = p.assignmentExposedAt !== null;
  const how = p.exitReason === null ? null : (HOW[p.exitReason] ?? p.exitReason);
  const chips = open ? (
    <>
      <span className="chip">open</span>
      {exposed ? (
        <WarnChip label="assignment-exposed" title="Assignment-exposed">
          In the money with little time value left: early assignment is measured here, never modelled.
        </WarnChip>
      ) : null}
    </>
  ) : (
    <>
      <span className={`chip ${p.exitReason === "expired" ? "chip-ok" : "chip-warn"}`}>{p.exitReason ?? "closed"}</span>
      {exposed ? (
        <WarnChip label="was assignment-exposed" title="Was assignment-exposed">
          In the money with little time value left at some point: early assignment is measured here, never modelled.
        </WarnChip>
      ) : null}
    </>
  );
  return {
    key: p.positionId,
    symbol: p.symbol,
    spot: spot === null ? null : spot.toFixed(2),
    shape: `${spread ? "put credit spread" : "short put"} · ${p.entryDelta === null ? "10" : (Math.abs(p.entryDelta) * 100).toFixed(0)}Δ${spread && p.longDelta != null ? `/${(Math.abs(p.longDelta) * 100).toFixed(0)}Δ` : ""} · exp ${p.expiration} · ${p.settlementStyle === "cash" ? "cash-settled" : "delivered"}`,
    chips,
    // An open put's headline is the credit it took in; a settled one's is its net.
    cash: open ? p.entryValue : p.netPnl,
    side: open
      ? [
          `${price} at mid${q > 1 ? ` × ${q}` : ""}`,
          spread && p.capital != null
            ? `holds ${fmtCash(p.capital).replace(/^\+/, "")} · entered ${p.entrySession}`
            : `entered ${p.entrySession}`,
        ]
      : [`net ${p.netBp === null ? "—" : fmtBp(p.netBp)}`, `settled ${p.settleSession ?? "—"}`],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: open
      ? distanceWords(p)
      : `posted close ${p.settlePrice === null ? "—" : p.settlePrice.toFixed(2)} against ${spread ? `the ${strikeLabel(p.strike, p.longStrike)} strikes` : `a ${p.strike} strike`}`,
    open: { date: p.entrySession, price },
    legs: [
      {
        buy: false,
        tag: "STO",
        text: `${q} ${p.expiration} ${p.strike}P${mid === null ? "" : ` @ ${mid.toFixed(2)}`}`,
        quote: quote || null,
      },
      ...(spread
        ? [
            {
              buy: true,
              tag: "BTO",
              text: `${q} ${p.expiration} ${p.longStrike}P${p.longMid == null ? "" : ` @ ${p.longMid.toFixed(2)}`}`,
              quote: null,
            },
          ]
        : []),
    ],
    after: open
      ? [
          `now · close at mid ${p.mark?.value == null ? "—" : fmtCash(p.mark.value)}`,
          p.mark?.mid == null ? "no usable mark yet" : `mark ${p.mark.mid.toFixed(2)}`,
          "held to the posted close: no stop, no hedge",
        ]
      : [
          `${how ?? "closed"} · exit ${fmtCash(p.exitValue)}`,
          `gross ${fmtCash(p.grossPnl)}`,
          `fees ${money(p.fees)} · settlement ${money(p.settlement)} · slippage ${money(p.slippage)}`,
        ],
    foot: open
      ? [`entry credit ${fmtCash(p.entryValue)}`, `notional ${money(p.notional)}`]
      : [`net ${fmtCash(p.netPnl)}`, `gross ${fmtCash(p.grossPnl)} − fees − settlement − slippage`],
  };
}
