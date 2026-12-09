import type { LadderHistoryRow, LadderLotMark, LadderMarkSource, LadderOpenLot, LadderSummary } from "@console/shared";
import type { TradeCardModel } from "../Live/TradeCard";
import { etClock } from "../../lib/etTime";
import { fmtCash, fmtMoney } from "../../lib/format";

/**
 * Display transforms for the ladder page, and nothing else: every figure is the module's (the ledger's
 * columns, `ladder status`, `ladder summary`). The page computes no level, no target and no P&L.
 */

/** `2026-11-19` as `11-19`: the year is on the page's date range, not on every row. */
export function monthDay(session: string | null): string {
  return session === null || session.length < 10 ? "—" : session.slice(5, 10);
}

/** A session and a time as the suite writes them, ET: `11-19 16:01`. */
export function whenEt(session: string | null, ts: string | null): string {
  if (session === null) return "—";
  return ts === null ? monthDay(session) : `${monthDay(session)} ${etClock(ts)}`;
}

export function price(v: number | null): string {
  return v === null ? "—" : v.toFixed(2);
}

/** The module stores net % as a percentage already (4.0093 is +4.01%): signed, to two places. */
export function pctOfCost(v: number | null): string {
  return v === null ? "—" : `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
}

const STAGE: Record<string, string> = { gain: "+4%", breakeven: "breakeven", floor: "95% of cost" };

/** The target and, for the decay arm, the step it has reached. */
export function targetText(lot: Pick<LadderOpenLot, "targetPrice" | "targetStage">): string {
  if (lot.targetPrice === null) return "—";
  const stage = lot.targetStage === null ? null : (STAGE[lot.targetStage] ?? lot.targetStage);
  return stage === null ? price(lot.targetPrice) : `${price(lot.targetPrice)} · ${stage}`;
}

/** One lot as it was bought, with every arm that holds it: the arms replay their rules on the same
 *  quotes, so one fill is often held by several. A row's figures are its first holding's, so a row holds
 *  only lots that are the same fill marked at the same bid and time, and each arm once; each arm keeps
 *  its own target. `key` is the first holding's position id. */
export interface HeldLot {
  key: string;
  lot: LadderOpenLot;
  holders: Pick<LadderOpenLot, "arm" | "positionId" | "targetPrice" | "targetStage">[];
}

/** The holders' targets: one where they agree, else each with its arm (`decay 40.86 · breakeven`). */
export function targetsText(holders: HeldLot["holders"]): string {
  const each = holders.map((h) => ({ arm: h.arm, text: targetText(h) }));
  return new Set(each.map((e) => e.text)).size <= 1 ? (each[0]?.text ?? "—") : each.map((e) => `${e.arm} ${e.text}`).join("; ");
}

/** Each held lot at the mark the module's `summary` gives it (`openLots`), so the rows add up to the arms'
 *  figures beside them: off the loop's session that may be the fund's overnight bid. While the summary is
 *  loading or failed, or names no mark for a lot, the lot keeps the bid the ledger recorded. */
export function markedLots(open: LadderOpenLot[], summary: LadderSummary | undefined): LadderOpenLot[] {
  if (summary === undefined || !summary.ok) return open;
  return open.map((l) => {
    const m = summary.openLots[l.positionId];
    if (m === undefined || m.bid === null || m.valueAtBid === null) return l;
    return {
      ...l,
      lastBid: m.bid,
      lastMarkTime: m.at,
      markSource: m.source,
      valueAtBid: m.valueAtBid,
      unrealisedAtBid: m.changeAtBid,
    };
  });
}

/** A held lot's bid cell. An overnight bid says so on the cell, with its time, since a phone has no hover;
 *  the paper loop's recorded bid keeps its time in the title. */
export function BidCell({ mark }: { mark: Pick<LadderLotMark, "bid" | "at"> & { source: LadderMarkSource | null } }) {
  if (mark.bid === null) return <td title="not marked yet">—</td>;
  const when = mark.at === null ? null : `${whenEt(mark.at.slice(0, 10), mark.at)} ET`;
  if (mark.source === "overnight")
    return (
      <td title={`the overnight bid from the stream cache${when === null ? "" : `, ${when}`}: shown only, nothing trades on it`}>
        {price(mark.bid)}
        <div className="muted">overnight bid{when === null ? "" : ` · ${when}`}</div>
      </td>
    );
  return <td title={when === null ? "the recorded bid" : `the recorded bid, ${when}`}>{price(mark.bid)}</td>;
}

/** The open lots, one row per fill (fund, time, price and shares) and mark, in the order first seen. A
 *  second lot of an arm already in a row, or a lot marked at another bid or time, starts a row of its own. */
export function heldLots(open: LadderOpenLot[]): HeldLot[] {
  const rows: HeldLot[] = [];
  const byFill = new Map<string, HeldLot[]>();
  for (const l of open) {
    // ladder_positions carries no fill or order id shared across arms (position_id is per arm), so a fill is its fund, time, price and shares.
    const fill = `${l.symbol}|${l.buyTime}|${String(l.buyPrice)}|${String(l.quantity)}`;
    const same = byFill.get(fill) ?? [];
    let row = same.find(
      (r) => r.lot.lastBid === l.lastBid && r.lot.lastMarkTime === l.lastMarkTime && !r.holders.some((h) => h.arm === l.arm),
    );
    if (row === undefined) {
      row = { key: l.positionId, lot: l, holders: [] };
      same.push(row);
      rows.push(row);
      byFill.set(fill, same);
    }
    row.holders.push({ arm: l.arm, positionId: l.positionId, targetPrice: l.targetPrice, targetStage: l.targetStage });
  }
  return rows;
}

const EXIT_WORDS: Record<string, string> = {
  target_gain: "sold at the +4% target",
  target_breakeven: "sold at breakeven after fees",
  target_floor: "sold at 95% of cost",
};

export function exitWords(reason: string | null): string {
  return reason === null ? "sold" : (EXIT_WORDS[reason] ?? reason);
}

const days = (n: number | null): string => (n === null ? "—" : `${String(n)} ${n === 1 ? "day" : "days"}`);

/**
 * One sold lot as a trade card in the console's order-chain look: the purchase as a BUY leg at the price
 * it filled, and a last step saying how it ended (the sale, the exit cash, the three costs apart).
 * Whole-position dollars, signed.
 */
export function lotModel(r: LadderHistoryRow): TradeCardModel {
  const q = r.quantity ?? 0;
  const gapped = r.buyPrice < r.buyLevel;
  return {
    key: r.positionId,
    symbol: r.symbol,
    spot: null,
    shape: `${String(q)} shares · ${r.arm} arm`,
    chips: (
      <span className="chip chip-ok">{r.exitReason === "target_gain" ? "target" : (r.exitReason ?? "sold").replace("target_", "")}</span>
    ),
    cash: r.netPnl,
    side: [`net ${pctOfCost(r.netPct)} of cost`, `sold ${monthDay(r.sellSession)}`],
    bar: null,
    hideBar: true,
    barTitle: "",
    label: `held ${days(r.holdDays)} · ${exitWords(r.exitReason)}`,
    open: { date: r.buySession, price: price(r.buyPrice), role: "buy" },
    legs: [
      {
        buy: true,
        tag: "BUY",
        text: `${String(q)} ${r.symbol} @ ${price(r.buyPrice)}`,
        quote: [
          r.refClose === null ? "" : `previous close ${price(r.refClose)}`,
          gapped ? `level ${price(r.buyLevel)}, filled lower on a gap` : `level ${price(r.buyLevel)}`,
        ]
          .filter(Boolean)
          .join(" · "),
      },
    ],
    after: [
      `sold ${whenEt(r.sellSession, r.sellTime)} ET at ${price(r.sellPrice)} · exit ${fmtCash(r.exitCash)}`,
      `gross ${fmtCash(r.grossPnl)}`,
      `fees ${fmtMoney(r.fees)} · settlement ${fmtMoney(r.settlementFees)} · slippage ${fmtMoney(r.slippage)}`,
    ],
    foot: [`net ${fmtCash(r.netPnl)}`, "gross − fees − settlement − slippage"],
  };
}
