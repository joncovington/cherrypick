import { WarnChip } from "../../components/WarnChip";
import { evidenceText } from "../../components/EvidenceTag";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ViewSwitch, useViewChoice } from "../../components/ViewSwitch";
import {
  FilterSortButton,
  FilterSortPanel,
  FilterSummary,
  SortSection,
  sortRows,
  type SortChoice,
  type SortOption,
} from "../../components/FilterSort";
import { useSearchParams } from "react-router-dom";
import type { CandleBar, ManageChainOrder, ManageLadderHolding, ManageTrade } from "@console/shared";
import { useCandles } from "../../lib/useCandles";
import { fmtCash, fmtMoney } from "../../lib/format";
import { CardLightbox, LightboxFrame, useOpenParam, type LightboxTab } from "../Backtest/CardLightbox";
import { ACTION_LABEL, ActionChip, Kv, dayTone, tone } from "./manageParts";
import { TrRow } from "./CardRows";
import { useLiveMarks } from "./LiveMarks";
import { IntentStrip, RowIntentChip } from "./IntentStrip";
import { IntentTab } from "./IntentTab";
import { pruneIntentAnswers } from "./intentAnswers";
import { useQuote } from "../../lib/useQuote";
import { liveTrade } from "./liveLegs";
import { shapeOrder } from "../../lib/legShape";
import { useTickFlash } from "../../lib/useTickFlash";
import type { QuoteState } from "../../lib/wsClient";
import { chipState, formatChange, formatPct, formatPrice } from "../../components/shell/FuturesTicker";

/**
 * Live → positions as cards (2026-11-04, the user's pick "A" off the mock-up canvas): one card per
 * trade with its broker order chain down the card, open → rolls → "now, close at mid", as the
 * broker's own client draws it. A card opens the shared lightbox: the whole chain with every leg,
 * and the evaluation's detail (verdict, levels, closing order, legs).
 *
 * Every figure is packages/manage's: the chain's orders, their signed cash, the close at mid and the
 * P&L. The running total under an order is the sum of the chain's own signed cash to that order,
 * nothing re-priced. A trade with no reconciled chain shows its opening alone and says so. A losing
 * trade is red throughout (its P&L, its bar and its card's edge); the order is the reader's choice,
 * P&L high to low or low to high, and a trade with no net sorts last either way.
 */

export type PnlOrder = "desc" | "asc";
type Filter = "all" | "act" | "rolled" | "spreads";
type Tab = "chain" | "evaluation" | "intent";

/** The tab a trade opens on: only the Intent tab is asked for by name (`?tab=intent`, as the wheel tab's links do). */
export const initialTradeTab = (raw: string | null): Tab => (raw === "intent" ? "intent" : "chain");

const PASSIVE = new Set(["HOLD", "SETTLES", "LADDER"]);

/** A time spread, by manage's shape name: calls or puts, a calendar or a diagonal (PMCCs included). */
export const TIME_SPREAD_SHAPES = new Set(["calendar", "diagonal"]);

/** The figure a row or card leads with: the P&L net of fees, or for the ladder's lots their mark P&L
 *  before fees (the ladder records no fee per lot here), which its label says. */
export function headline(t: ManageTrade): number | null {
  return t.ladder ? t.ladder.pnl : t.pnlNet;
}

/** P&L net, high to low or low to high; a trade whose net is unknown goes last in both. */
export function sortByPnl(trades: ManageTrade[], order: PnlOrder): ManageTrade[] {
  return [...trades].sort((a, b) => {
    const an = headline(a);
    const bn = headline(b);
    if (an === null && bn === null) return a.tradeId.localeCompare(b.tradeId);
    if (an === null) return 1;
    if (bn === null) return -1;
    return order === "desc" ? bn - an : an - bn;
  });
}

export interface ChainStep {
  date: string | null;
  role: string;
  price: string;
  cash: number | null;
  fees: number | null;
  /** The chain's signed cash summed to this order; null once any earlier order's cash is unknown. */
  total: number | null;
  legs: ChainLeg[];
}

/** One leg of an order: its broker action (BTO, STO, BTC, STC) split off the rest of the line. */
export interface ChainLeg {
  action: string | null;
  buy: boolean | null;
  text: string;
}

/** An order's legs, one per line, in the structure's shape (`lib/legShape.ts`). */
export function chainLegs(legs: string[]): ChainLeg[] {
  const parsed = legs.map((l): ChainLeg => {
    const [, action, text] = /^(BTO|STO|BTC|STC)\s+(.*)$/.exec(l) ?? [];
    return action && text !== undefined ? { action, buy: action.startsWith("B"), text } : { action: null, buy: null, text: l };
  });
  return shapeOrder(parsed, (l) => l);
}

function priceText(price: number | null, side: "cr" | "db" | null): string {
  return price === null || side === null ? "—" : `${price.toFixed(2)} ${side}`;
}

/** The steps a card draws: the broker's chain when one was reconciled, else the opening alone. */
export function chainSteps(t: ManageTrade): ChainStep[] {
  const orders: ManageChainOrder[] = t.chain?.orders ?? [];
  if (orders.length > 0) {
    let total: number | null = 0;
    return orders.map((o, i) => {
      total = total === null || o.net === null ? null : total + o.net;
      return {
        date: o.date,
        role: i === 0 ? "open" : o.role,
        price: priceText(o.netPrice, o.netSide),
        cash: o.net,
        fees: o.fees,
        total,
        legs: chainLegs(o.legs),
      };
    });
  }
  if (t.opening) {
    return [
      {
        date: null,
        role: "open",
        price: priceText(t.opening.netPrice, t.opening.netSide),
        cash: t.opening.net,
        fees: null,
        total: t.opening.net,
        legs: [],
      },
    ];
  }
  return [];
}

function pct(v: number | null): string {
  return v === null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(0)}%`;
}

/** What capture means on this trade: a credit's share kept, a debit's return. It is manage's gross
 *  figure (the one its take-profit judges), so beside the card's net P&L it says so. */
export function captureText(t: ManageTrade): string | null {
  if (t.ladder) {
    const l = t.ladder;
    if (l.pnl === null || !l.cost) return null;
    const p = (l.pnl / l.cost) * 100;
    return `${p >= 0 ? "+" : ""}${p.toFixed(1)}% on ${fmtMoney(l.cost)} paid, before fees`;
  }
  if (t.capture === null) return null;
  const share = t.kind === "debit" ? `${pct(t.capture)} on the debit` : `${pct(t.capture)} of the credit kept`;
  return `${share}, before fees`;
}

function pct1(v: number | null): string {
  return v === null ? "—" : `${v >= 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
}

function dteText(t: ManageTrade): string | null {
  if (t.ladder) {
    const l = t.ladder;
    if (l.nextTarget === null || l.toNext === null) return null;
    return `next target ${fmtMoney(l.nextTarget)} · ${(Math.abs(l.toNext) * 100).toFixed(1)}% ${l.toNext >= 0 ? "away" : "past"}`;
  }
  if (t.nearestShortDte === null) return null;
  return `${t.nearestShortDte} DTE${t.nearestShortExpiry ? ` · ${t.nearestShortExpiry}` : ""}`;
}

function rolls(t: ManageTrade): number {
  return t.chain?.rolls ?? 0;
}

function Timeline({ t, full }: { t: ManageTrade; full: boolean }) {
  const steps = chainSteps(t);
  return (
    <ol className="pos-chain" aria-label="order chain">
      {steps.map((s, i) => (
        <li key={i} className={`pos-step pos-step-${s.role}`}>
          <span className="pos-dot" aria-hidden="true" />
          <div className="pos-step-body">
            <div className="pos-step-head">
              <span className="pos-step-date">{s.date ?? "opened"}</span>
              <span className="pos-role">{s.role}</span>
              <span className="pos-step-price">{s.price}</span>
              {full ? <span className={`pos-step-cash ${tone(s.cash)}`}>{fmtCash(s.cash)}</span> : null}
            </div>
            {s.legs.length > 0 ? (
              <ul className="pos-legs">
                {s.legs.map((l, j) => (
                  <li key={j} className="pos-leg">
                    {l.action ? <span className={`pos-leg-act ${l.buy ? "is-buy" : "is-sell"}`}>{l.action}</span> : null}
                    <span>{l.text}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {full ? (
              <span className="pos-step-foot">
                fees {s.fees === null ? "—" : fmtMoney(Math.abs(s.fees))} · running total{" "}
                <span className={tone(s.total)}>{fmtCash(s.total)}</span>
              </span>
            ) : null}
          </div>
        </li>
      ))}
      <li className="pos-step pos-step-now">
        <span className="pos-dot" aria-hidden="true" />
        <div className="pos-step-body">
          <div className="pos-step-now-line">
            <span>
              now · close at mid <span className={`pos-num ${tone(t.value)}`}>{fmtCash(t.value)}</span>
            </span>
            {t.chain ? (
              <span>
                {t.chain.cash !== null && t.chain.cash < 0 ? "paid in" : "taken in"}{" "}
                <span className={`pos-num ${tone(t.chain.cash)}`}>{fmtCash(t.chain.cash)}</span>
              </span>
            ) : null}
          </div>
        </div>
      </li>
    </ol>
  );
}

/** Signed whole-position dollars, a gain with its plus. */
function Signed({ v }: { v: number | null }) {
  return <span className={dayTone(v)}>{fmtCash(v)}</span>;
}

function PnlFigure({ t }: { t: ManageTrade }) {
  return (
    <span
      className={`pos-card-pnl ${dayTone(t.pnlNet)}`}
      title={t.pnlNet === null ? `fees not read, so no net; gross ${fmtCash(t.pnlGross)}` : `net of fees · gross ${fmtCash(t.pnlGross)}`}
    >
      {fmtCash(t.pnlNet)}
    </span>
  );
}

/** The last completed session's daily candle: its close, and its change on the session before. */
export interface SessionClose {
  date: string;
  close: number;
  change: number | null;
  changePct: number | null;
}

function etClock(now: Date): { date: string; minutes: number } {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(now)
      .map((p) => [p.type, p.value]),
  );
  return { date: `${parts.year}-${parts.month}-${parts.day}`, minutes: Number(parts.hour) * 60 + Number(parts.minute) };
}

/**
 * The newest completed session among daily candles (each starts at midnight UTC of its trading date).
 * Before 09:30 ET a bar dated today is the pre-market forming, never a session, so it is skipped; from
 * the close on, today's bar is the session just ended (a half day included).
 */
export function sessionClose(bars: CandleBar[], now: Date): SessionClose | null {
  const et = etClock(now);
  const done = bars
    .map((b) => ({ date: new Date(b.t * 1000).toISOString().slice(0, 10), c: b.c, t: b.t }))
    .filter((b) => b.date < et.date || (b.date === et.date && et.minutes >= 9 * 60 + 30))
    .sort((a, b) => a.t - b.t);
  const last = done[done.length - 1];
  if (last === undefined) return null;
  const prev = done[done.length - 2];
  const change = prev === undefined ? null : last.c - prev.c;
  return {
    date: last.date,
    close: last.c,
    change,
    changePct: change !== null && prev !== undefined && prev.c !== 0 ? (change / prev.c) * 100 : null,
  };
}

/**
 * The underlying's price beside its symbol. In the session: the live feed's price with its change and
 * change % on the day, against the feed's prior close, by the top bar's own rule (`chipState`). Out of
 * it: the last session's close from its daily candle, with its change on the session before. Without
 * either it is the evaluation's spot, muted, with no change: never a change between numbers from two
 * sources.
 */
export function SpotLine({
  q,
  evaluated,
  closed = null,
}: {
  q: QuoteState | undefined;
  evaluated: number | null;
  /** Out of the session: the last session's close; null in the session or before the bars arrive. */
  closed?: SessionClose | null;
}) {
  const { price, change, changePct } = chipState(q);
  const live = q?.source === "dxlink" && price !== undefined;
  if (closed !== null) {
    return (
      <span className="pos-card-spot" title={`the ${closed.date} session's close, from its daily candle`}>
        {formatPrice("", closed.close)}
        {closed.change !== null && closed.changePct !== null ? (
          <span className={closed.change > 0 ? "pnl-pos" : closed.change < 0 ? "pnl-neg" : "muted"}>
            {" "}
            {formatChange("", closed.change)} {formatPct(closed.changePct)}
          </span>
        ) : null}
        <span className="muted"> close</span>
      </span>
    );
  }
  if (!live) {
    return evaluated === null ? null : (
      <span className="pos-card-spot muted" title="the evaluation's spot; no live price">
        {formatPrice("", evaluated)}
      </span>
    );
  }
  return (
    <span className="pos-card-spot" title={q?.prevClose !== undefined ? `prior close ${formatPrice("", q.prevClose)}` : undefined}>
      {formatPrice("", price)}
      {change !== undefined && changePct !== undefined ? (
        <span className={change > 0 ? "pnl-pos" : change < 0 ? "pnl-neg" : "muted"}>
          {" "}
          {formatChange("", change)} {formatPct(changePct)}
        </span>
      ) : null}
    </span>
  );
}

/** The card's spot, live on the quote socket and flashing on each tick as the top bar's chips do; out
 *  of the session (the watchdog's word), the last session's daily close. */
function CardSpot({ t, inSession }: { t: ManageTrade; inSession: boolean }) {
  const q = useQuote(t.underlying);
  const bars = useCandles(inSession ? "" : t.underlying, "1d");
  const closed = inSession ? null : sessionClose(bars, new Date());
  const ref = useRef<HTMLSpanElement>(null);
  useTickFlash(ref, q, inSession);
  return (
    <span ref={ref} className="pos-card-spot-wrap">
      <SpotLine q={q} evaluated={t.spot} closed={closed} />
    </span>
  );
}

/** The name a row or card shows: the trade ID, or `SOXL · ladder` for the ladder's lots. */
export function tradeTitle(t: ManageTrade): string {
  return t.ladder ? `${t.underlying} · ladder` : t.tradeId;
}

function shapeText(t: ManageTrade): string {
  if (t.ladder) {
    const n = t.ladder.lots.length;
    return `${n} lot${n === 1 ? "" : "s"} · ${t.ladder.shares ?? "—"} shares`;
  }
  return [t.shape, t.intent].filter(Boolean).join(" · ") || "—";
}

function MismatchChip({ text }: { text: string | null }) {
  return text ? (
    <span className="chip chip-warn" title="The broker's shares on this name against the ladder's open lots">
      {text}
    </span>
  ) : null;
}

function lotTime(iso: string | null): string {
  if (!iso) return "—";
  const m = /^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  return m ? `${m[1]}-${m[2]} ${m[3]}:${m[4]}` : iso;
}

/** What the lots are marked at: the bid, or the last session's closing bid with its time when there was
 *  no bid to read (a weekend, a holiday). */
function markText(l: ManageLadderHolding): string {
  if (l.markSource === "closing bid") return `${fmtMoney(l.mark)} closing bid${l.markAt ? ` · ${lotTime(l.markAt)}` : ""}`;
  return `${fmtMoney(l.mark)} bid`;
}

/**
 * The ladder's open lots (manage's ladderlots.py): one row a lot, its cost, the sell to close working
 * on it, how far the bid must rise to fill it, and its mark P&L at the bid before fees; the total row
 * adds them up. Then whether the broker's share count matches the ladder's, and a way to the ladder.
 */
export function LadderLots({ l, compact = false }: { l: ManageLadderHolding; compact?: boolean }) {
  if (compact) return <LadderLotsCompact l={l} />;
  return (
    <div className="ladder-lots">
      <div className="ladder-lots-scroll">
        <table className="ladder-lots-table">
          <thead>
            <tr>
              <th scope="col">bought (ET)</th>
              <th scope="col" className="num">
                shares
              </th>
              <th scope="col" className="num">
                cost
              </th>
              <th scope="col" className="num">
                target (STC limit)
              </th>
              <th scope="col" className="num">
                to target
              </th>
              <th scope="col" className="num">
                mark P&amp;L, before fees
              </th>
            </tr>
          </thead>
          <tbody>
            {l.lots.map((lot, i) => (
              <tr key={lot.positionId ?? i}>
                <th scope="row">{lotTime(lot.bought)}</th>
                <td className="num">{lot.shares ?? "—"}</td>
                <td className="num">{fmtMoney(lot.cost)}</td>
                <td className="num">
                  {fmtMoney(lot.target)} <span className="muted">· {lot.sell ? "working" : "no order"}</span>
                </td>
                <td className="num">{pct1(lot.toTarget)}</td>
                <td className={`num ${dayTone(lot.pnl)}`}>{fmtCash(lot.pnl)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">total</th>
              <td className="num">{l.shares ?? "—"}</td>
              <td className="num">{fmtMoney(l.cost)}</td>
              <td />
              <td />
              <td className={`num ${dayTone(l.pnl)}`}>{fmtCash(l.pnl)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="ladder-lots-chips">
        {l.mismatch ? (
          <MismatchChip text={l.mismatch} />
        ) : (
          <span className="chip chip-hold">{`broker ${l.brokerShares ?? "—"} sh = ladder ${l.shares ?? "—"} sh`}</span>
        )}
        <span className="chip">{`mark ${markText(l)}`}</span>
        <a className="chip" href="/ladder">
          open in Ladder ›
        </a>
      </div>
    </div>
  );
}

/** The card's lot table, five columns to fit a card (the canvas's card mode): the target carries how far
 *  the bid is from it, and the P&L column is the mark P&L before fees, as the card's line above says. */
function LadderLotsCompact({ l }: { l: ManageLadderHolding }) {
  return (
    <div className="ladder-lots">
      <div className="ladder-lots-scroll">
        <table className="ladder-lots-table is-compact">
          <thead>
            <tr>
              <th scope="col">bought</th>
              <th scope="col" className="num">
                sh
              </th>
              <th scope="col" className="num c-cost">
                cost
              </th>
              <th scope="col" className="num">
                STC limit
              </th>
              <th scope="col" className="num" title="mark P&L at the bid, before fees">
                P&amp;L
              </th>
            </tr>
          </thead>
          <tbody>
            {l.lots.map((lot, i) => (
              <tr key={lot.positionId ?? i}>
                <th scope="row">{lotTime(lot.bought)}</th>
                <td className="num">{lot.shares ?? "—"}</td>
                <td className="num c-cost">{fmtMoney(lot.cost)}</td>
                <td className="num" title={lot.sell ? "sell to close working" : "no sell order working"}>
                  {fmtMoney(lot.target)}
                  <br />
                  <span className="muted">{pct1(lot.toTarget)}</span>
                </td>
                <td className={`num ${dayTone(lot.pnl)}`}>{fmtCash(lot.pnl)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">total</th>
              <td className="num">{l.shares ?? "—"}</td>
              <td className="num c-cost">{fmtMoney(l.cost)}</td>
              <td />
              <td className={`num ${dayTone(l.pnl)}`}>{fmtCash(l.pnl)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="ladder-lots-chips">
        {l.mismatch ? (
          <MismatchChip text={l.mismatch} />
        ) : (
          <span className="chip chip-hold">{`broker ${l.brokerShares ?? "—"} sh = ladder ${l.shares ?? "—"} sh`}</span>
        )}
        <a className="chip" href="/ladder">
          open in Ladder ›
        </a>
      </div>
    </div>
  );
}

/** The ladder's card: the same frame as a trade's, its lots in place of an order chain. */
function LadderCard({ t, onOpen }: { t: ManageTrade; onOpen: () => void }) {
  const l = t.ladder as ManageLadderHolding;
  const losing = l.pnl !== null && l.pnl < 0;
  const bar = l.pnl === null || !l.cost ? 0 : Math.min(100, Math.abs(l.pnl / l.cost) * 100);
  return (
    <div className={losing ? "pos-card is-neg pos-card-ladder" : "pos-card pos-card-ladder"}>
      <button
        type="button"
        className="pos-card-ladder-open"
        onClick={onOpen}
        aria-label={`${tradeTitle(t)}: ladder lots, mark P&L ${fmtCash(l.pnl)} before fees`}
      >
        <span className="pos-card-head">
          <span className="pos-card-titles">
            <span className="pos-card-sym-line">
              <span className="pos-card-sym">{tradeTitle(t)}</span>
              <span className="pos-card-spot">{markText(l).replace("$", "")}</span>
            </span>
            <span className="pos-card-shape">shares · {shapeText(t)}</span>
          </span>
          <span className="pos-card-chips">
            <ActionChip action={t.action} />
          </span>
        </span>
        <span className="pos-card-figs">
          <span className={`pos-card-pnl ${dayTone(l.pnl)}`} title="mark P&L at the bid, before fees">
            {fmtCash(l.pnl)}
          </span>
          <span className="pos-card-side">
            {captureText(t) ?? "—"}
            <br />
            {dteText(t) ?? ""}
          </span>
        </span>
        <span className="pos-bar" aria-hidden="true">
          <span className={losing ? "pos-bar-fill is-neg" : "pos-bar-fill"} style={{ width: `${bar}%` }} />
        </span>
        <span className="pos-chain-label">ladder lots · {l.lots.length} open</span>
      </button>
      <LadderLots l={l} compact />
    </div>
  );
}

export function PositionCard({ t: evaluated, onOpen, inSession = true }: { t: ManageTrade; onOpen: () => void; inSession?: boolean }) {
  // The headline, the capture bar and "close at mid" on the live marks when every leg has one; the
  // evaluation's net stays in the small print. The verdict and its levels are the evaluation's.
  const { t, live, evaluatedNet } = liveTrade(evaluated, useLiveMarks()?.trades.get(evaluated.tradeId));
  if (t.ladder) return <LadderCard t={t} onOpen={onOpen} />;
  const losing = t.pnlNet !== null && t.pnlNet < 0;
  const bar = t.capture === null ? 0 : Math.min(100, Math.abs(t.capture) * 100);
  const n = rolls(t);
  const fees = t.fees === null ? null : Math.abs(t.fees);
  return (
    <button
      type="button"
      className={losing ? "pos-card is-neg" : "pos-card"}
      onClick={onOpen}
      aria-label={`${t.tradeId}: ${ACTION_LABEL[t.action] ?? t.action}, P&L ${fmtCash(t.pnlNet)}`}
    >
      <span className="pos-card-head">
        <span className="pos-card-titles">
          <span className="pos-card-sym-line">
            <span className="pos-card-sym">{t.tradeId}</span>
            <CardSpot t={t} inSession={inSession} />
          </span>
          <span className="pos-card-shape">{[t.shape, t.intent].filter(Boolean).join(" · ") || "—"}</span>
        </span>
        <span className="pos-card-chips">
          {t.basis === "open_legs" ? <span className="chip chip-warn">no chain</span> : null}
          <MismatchChip text={t.ladderMismatch} />
          {t.earningsTrade ? <span className={`chip ${t.earningsTrade.passed ? "chip-bad" : "chip-warn"}`}>earnings</span> : null}
          <ActionChip action={t.action} />
        </span>
      </span>
      <span className="pos-card-figs">
        <PnlFigure t={t} />
        <span className="pos-card-side">
          {captureText(t) ?? "—"}
          <br />
          {dteText(t) ?? ""}
        </span>
      </span>
      <span className="pos-bar" aria-hidden="true">
        <span className={t.capture !== null && t.capture < 0 ? "pos-bar-fill is-neg" : "pos-bar-fill"} style={{ width: `${bar}%` }} />
      </span>
      <span className="pos-chain-label">
        order chain · {n === 0 ? "no rolls" : `${n} roll${n === 1 ? "" : "s"}`}
        {live ? (
          <span title="the P&L above is on the live marks; this is the evaluation's, at its snapshot">
            {" "}
            · live · evaluated <span className={dayTone(evaluatedNet)}>{fmtCash(evaluatedNet)}</span>
          </span>
        ) : null}
      </span>
      <Timeline t={t} full={false} />
      <span className="pos-card-foot">
        <span>fees {fmtMoney(fees)}</span>
        <span className="pos-card-reason">{t.reason}</span>
      </span>
    </button>
  );
}

/** A position's card with the question it is asked about its intent beside it (a sibling, as the card
 * is itself one button). Nothing shows under a card that has no open question. */
// The wrapper is always there, so a card keeps its place in the tree (and its state) when a question opens or closes.
export function PositionItem({ t, inSession = true, onOpen }: { t: ManageTrade; inSession?: boolean; onOpen: () => void }) {
  return (
    <div className="pos-card-wrap">
      <PositionCard t={t} inSession={inSession} onOpen={onOpen} />
      <IntentStrip t={t} />
    </div>
  );
}

function ChainTab({ t: evaluated }: { t: ManageTrade }) {
  // The same live marks as the card: the rows below still add up (close at mid less the cost is the
  // gross, less the fees the net), all live or all the evaluation's.
  const { t, live, evaluatedNet } = liveTrade(evaluated, useLiveMarks()?.trades.get(evaluated.tradeId));
  const fees = t.fees === null ? null : Math.abs(t.fees);
  return (
    <div className="pos-open">
      <Timeline t={t} full />
      <aside className="pos-open-side">
        <div className="lbl">P&amp;L, whole chain{live ? " · live" : ""}</div>
        <PnlFigure t={t} />
        <Kv
          rows={[
            [
              t.chain && t.chain.cash !== null && t.chain.cash < 0 ? "net paid in" : "net taken in",
              <Signed key="c" v={t.chain?.cash ?? t.opening?.net ?? null} />,
            ],
            [live ? "close at mid, live" : "close at mid", <Signed key="m" v={t.value} />],
            ["P&L gross", <Signed key="g" v={t.pnlGross} />],
            ["fees paid", fmtMoney(fees)],
            ["P&L net of fees", <Signed key="n" v={t.pnlNet} />],
            ...(live ? [["P&L net, as evaluated", <Signed key="e" v={evaluatedNet} />] as [string, ReactNode]] : []),
          ]}
        />
      </aside>
    </div>
  );
}

/** What a trade's ID is: provisional (no order chain yet, so it will change once the orders are known),
 * or the survivor of a join that folded other IDs into it. Nothing for a settled ID. */
export function idChips(t: ManageTrade): ReactNode {
  return (
    <>
      {t.basis === "open_legs" ? (
        <WarnChip label="no chain" title="No reconciled order chain">
          <p>The figures are from the open legs' average prices, so earlier rolls are not counted.</p>
        </WarnChip>
      ) : null}
      {t.tradeIdProvisional ? (
        <WarnChip tone="plain" label="provisional ID" title="Provisional ID">
          <p>No order chain yet: this ID changes once the trade's orders are known.</p>
        </WarnChip>
      ) : null}
      {t.mergedIds.length ? (
        <WarnChip tone="plain" label={`merged ${t.mergedIds.join(", ")}`} title="Merged IDs">
          <p>A join made one trade of these; the older ID is kept.</p>
        </WarnChip>
      ) : null}
    </>
  );
}

function TradeDialog({
  trades,
  index,
  detail,
  initialTab,
  onStep,
  onClose,
}: {
  trades: ManageTrade[];
  index: number;
  detail: (t: ManageTrade) => ReactNode;
  /** The tab it opens on: `?tab=intent` in the URL, as the wheel tab's links ask. */
  initialTab: Tab;
  onStep: (to: number) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const t = trades[index];
  if (t === undefined) return null;
  const tabs: LightboxTab<Tab>[] = [
    {
      id: "chain",
      label: t.ladder ? "lots" : "order chain",
      badge: !t.ladder && rolls(t) > 0 ? `${rolls(t)} roll${rolls(t) === 1 ? "" : "s"}` : null,
    },
    { id: "evaluation", label: "evaluation" },
    // Only a naked short put and a call diagonal are asked; any other trade has no intent to give.
    ...(t.intentAsk ? [{ id: "intent" as const, label: "intent", badge: t.intentAsk.asked ? "?" : null }] : []),
  ];
  // Stepping to a trade with no question leaves the Intent tab behind.
  const shown: Tab = tab === "intent" && !t.intentAsk ? "chain" : tab;
  return (
    <CardLightbox count={trades.length} index={index} onStep={onStep} onClose={onClose}>
      {(nav) => (
        <LightboxFrame
          kicker={[t.shape, t.kind, evidenceText(t.evidence, t.confidence)].filter(Boolean).join(" · ")}
          title={t.tradeId}
          chips={
            <>
              <ActionChip action={t.action} />
              <span className={`chip ${dayTone(t.pnlNet)}`}>{fmtCash(t.pnlNet)}</span>
              {idChips(t)}
            </>
          }
          tabs={tabs}
          tab={shown}
          onTab={setTab}
          position={nav.position}
          onPrev={nav.prev}
          onNext={nav.next}
          onClose={onClose}
        >
          {shown === "chain" ? (
            t.ladder ? (
              <LadderLots l={t.ladder} />
            ) : (
              <ChainTab t={t} />
            )
          ) : shown === "intent" ? (
            <IntentTab t={t} />
          ) : (
            detail(t)
          )}
        </LightboxFrame>
      )}
    </CardLightbox>
  );
}

/** What an opened row shows: a trade's card, or for the ladder's lots their full table straight under
 *  the row (the approved canvas's row mode, 2026-12-12). */
export function RowOpen({ t, inSession, onOpen }: { t: ManageTrade; inSession: boolean; onOpen: () => void }) {
  if (t.ladder) {
    return (
      <div className="tr-open tr-open-ladder">
        <div className="lots-wide">
          <LadderLots l={t.ladder} />
        </div>
        <div className="lots-narrow">
          <LadderLots l={t.ladder} compact />
        </div>
      </div>
    );
  }
  return (
    <div className="tr-open">
      <PositionItem t={t} inSession={inSession} onOpen={onOpen} />
    </div>
  );
}

/** One line a trade (2026-11-06): ID, shape, net P&L, capture as its bar, days to the nearest short,
 *  manage's action. A row opens the trade's card in place; the card opens the lightbox as it always has. */
export function PositionRows({ trades, inSession, onOpen }: { trades: ManageTrade[]; inSession: boolean; onOpen: (id: string) => void }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => {
    const next = new Set(open);
    if (next.has(k)) next.delete(k);
    else next.add(k);
    setOpen(next);
  };
  return (
    <div className="tr-list pos-rows" role="list">
      {trades.map((t) => {
        const bar = t.capture === null ? 0 : Math.min(100, Math.abs(t.capture) * 100);
        return (
          <div key={t.tradeId} role="listitem" className="tr-item">
            <TrRow
              open={open.has(t.tradeId)}
              onToggle={() => toggle(t.tradeId)}
              label={tradeTitle(t)}
              chips={
                <>
                  <RowIntentChip t={t} />
                  <MismatchChip text={t.ladderMismatch ?? t.ladder?.mismatch ?? null} />
                  <ActionChip action={t.action} />
                </>
              }
            >
              <span className="tr-sym">{tradeTitle(t)}</span>
              <span className="tr-shape">{shapeText(t)}</span>
              <span
                className={`tr-cash ${dayTone(headline(t))}`}
                title={t.ladder ? "mark P&L at the bid, before fees" : t.pnlNet === null ? "fees not read, so no net" : "net of fees"}
              >
                {fmtCash(headline(t))}
              </span>
              <span className="tr-cap" title="capture, before fees">
                <span className="pos-bar">
                  <span
                    className={t.capture !== null && t.capture < 0 ? "pos-bar-fill is-neg" : "pos-bar-fill"}
                    style={{ width: `${bar}%` }}
                  />
                </span>
                <span className="tr-cap-label">{captureText(t) ?? "—"}</span>
              </span>
              <span className="tr-after">{dteText(t) ?? "—"}</span>
            </TrRow>
            {open.has(t.tradeId) ? <RowOpen t={t} inSession={inSession} onOpen={() => onOpen(t.tradeId)} /> : null}
          </div>
        );
      })}
    </div>
  );
}

/** The positions board's sorts (2026-11-06): P&L by default, then timing, capture, action, risk. */
export const POSITION_SORTS: SortOption<ManageTrade>[] = [
  { id: "pnl", label: "P&L", hint: "high to low", key: (t) => (headline(t) === null ? null : -(headline(t) as number)) },
  { id: "dte", label: "days to the nearest short", hint: "soonest first", key: (t) => t.nearestShortDte },
  { id: "capture", label: "capture", hint: "most kept first", key: (t) => (t.capture === null ? null : -t.capture) },
  {
    id: "action",
    label: "needs action first",
    hint: "action first, then P&L",
    key: (t) => (PASSIVE.has(t.action) ? 1e12 : 0) - (t.pnlNet ?? -1e11),
  },
  { id: "downside", label: "downside", hint: "largest first", key: (t) => t.profile?.downsideFromNow ?? null },
];

/** The board: the show chips and the filter & sort button, then a card per trade. `detail` renders the evaluation tab. */
export function PositionCards({
  trades,
  loading,
  detail,
  inSession = true,
}: {
  trades: ManageTrade[];
  loading: boolean;
  detail: (t: ManageTrade) => ReactNode;
  /** The watchdog's word on the session; out of it each card shows the last session's close. */
  inSession?: boolean;
}) {
  const [params, setParams] = useSearchParams();
  const lightbox = useOpenParam("trade");
  // An answer manage has since read is dropped, so it cannot come back if the question reopens.
  useEffect(() => pruneIntentAnswers(trades), [trades]);
  // The sort is in the URL (`?sort=<id>&rev=1`), so a link keeps it; an older link's `pnl=asc` is P&L reversed.
  const legacyAsc = params.get("pnl") === "asc";
  const sortId = POSITION_SORTS.some((s) => s.id === params.get("sort")) ? params.get("sort")! : "pnl";
  const choice: SortChoice = { id: sortId, reversed: params.get("rev") === "1" || (sortId === "pnl" && legacyAsc && !params.get("sort")) };
  const option = POSITION_SORTS.find((s) => s.id === choice.id);
  const [panel, setPanel] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  const [view, setView] = useViewChoice("positions");
  const raw = params.get("show");
  const filter: Filter = raw === "act" || raw === "rolled" || raw === "spreads" ? raw : "all";
  const setParam = (k: string, v: string | null) => {
    const next = new URLSearchParams(params);
    if (v === null) next.delete(k);
    else next.set(k, v);
    setParams(next, { replace: true });
  };
  const acting = trades.filter((t) => !PASSIVE.has(t.action));
  const rolled = trades.filter((t) => rolls(t) > 0);
  const spreads = trades.filter((t) => t.shape !== null && TIME_SPREAD_SHAPES.has(t.shape));
  const picked = filter === "act" ? acting : filter === "rolled" ? rolled : filter === "spreads" ? spreads : trades;
  const shown = sortRows(picked, option, choice.reversed);
  // A trade named in the URL but filtered out still opens, stepping through every trade.
  const stepTrades = shown.some((t) => t.tradeId === lightbox.open) ? shown : sortRows(trades, option, choice.reversed);
  const changed = choice.id !== "pnl" || choice.reversed ? 1 : 0;
  const setSort = (c: SortChoice) => {
    const next = new URLSearchParams(params);
    next.delete("pnl");
    if (c.id === "pnl") next.delete("sort");
    else next.set("sort", c.id);
    if (c.reversed) next.set("rev", "1");
    else next.delete("rev");
    setParams(next, { replace: true });
  };
  const reset = () => setSort({ id: "pnl", reversed: false });
  const index = stepTrades.findIndex((t) => t.tradeId === lightbox.open);
  // A link that asked for a tab (`?tab=intent`) is read once, as the dialog opens on it, and leaves the URL, so
  // the tab the person then picks is not reset and the next card opens on its own first tab.
  useEffect(() => {
    if (index < 0 || !params.has("tab")) return;
    const next = new URLSearchParams(params);
    next.delete("tab");
    setParams(next, { replace: true });
  }, [index, params, setParams]);
  const chip = (on: boolean) => (on ? "chip chip-ok" : "chip");
  if (loading && trades.length === 0) return <p className="muted">Loading the evaluation…</p>;
  if (trades.length === 0) return <p className="muted">No trades in this account.</p>;
  return (
    <section className="pos-board">
      <div className="pos-controls">
        <div className="history-controls" role="group" aria-label="Show">
          <button type="button" className={chip(filter === "all")} aria-pressed={filter === "all"} onClick={() => setParam("show", null)}>
            all {trades.length}
          </button>
          <button
            type="button"
            className={chip(filter === "act")}
            data-hue="warn"
            aria-pressed={filter === "act"}
            onClick={() => setParam("show", "act")}
          >
            needs action {acting.length}
          </button>
          <button
            type="button"
            className={chip(filter === "rolled")}
            data-hue="special"
            aria-pressed={filter === "rolled"}
            onClick={() => setParam("show", "rolled")}
          >
            rolled {rolled.length}
          </button>
          <button
            type="button"
            className={chip(filter === "spreads")}
            aria-pressed={filter === "spreads"}
            onClick={() => setParam("show", "spreads")}
          >
            time spreads {spreads.length}
          </button>
        </div>
        <span className="pos-tools">
          <ViewSwitch view={view} onChange={setView} />
          <FilterSortButton changed={changed} open={panel} onOpen={() => setPanel(!panel)} anchor={anchor} />
        </span>
      </div>
      <FilterSummary
        parts={[`by ${option?.label ?? "P&L"}${choice.reversed ? ", reversed" : `, ${option?.hint ?? ""}`}`]}
        changed={changed}
        onOpen={() => setPanel(true)}
        onReset={reset}
      />
      <FilterSortPanel open={panel} onClose={() => setPanel(false)} onReset={reset} anchor={anchor}>
        <SortSection sorts={POSITION_SORTS} choice={choice} fallback="pnl" onChange={setSort} />
      </FilterSortPanel>
      {shown.length === 0 ? (
        <p className="muted">
          {filter === "act" ? "Nothing to do today." : filter === "spreads" ? "No calendars or diagonals." : "No rolled trades."}
        </p>
      ) : view === "rows" ? (
        <PositionRows trades={shown} inSession={inSession} onOpen={(id) => lightbox.show(id)} />
      ) : (
        <div className="pos-cards">
          {shown.map((t) => (
            <PositionItem key={t.tradeId} t={t} inSession={inSession} onOpen={() => lightbox.show(t.tradeId)} />
          ))}
        </div>
      )}
      {index >= 0 ? (
        <TradeDialog
          trades={stepTrades}
          index={index}
          detail={detail}
          initialTab={initialTradeTab(params.get("tab"))}
          onStep={(to) => lightbox.step(stepTrades[to]?.tradeId ?? "")}
          onClose={lightbox.close}
        />
      ) : null}
    </section>
  );
}
