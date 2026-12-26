import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useListView } from "../../components/ViewSwitch";
import type { ManageCandidate, ManageDeltaIdea, ManageHedgeSuggestion, ManageHedges, TimeSpreadStructure } from "@console/shared";
import { fmtCash, fmtMoney, fmtFrac } from "../../lib/format";
import { shapeOrder } from "../../lib/legShape";
import { tone } from "./manageParts";
import { TrRow } from "./CardRows";

/**
 * A trade that is not held yet, drawn as the positions tab draws a held one (2026-11-06): symbol and
 * spot, shape, chips, the headline cash with its side note, a bar, the legs as the order that would
 * open it, the line saying what it does to the book, and a foot. It uses the position card's own
 * classes, so the two read alike. Every figure is manage's; the mappers below only place them.
 */

export interface TradeCardLeg {
  buy: boolean;
  /** The tag in place of BTO / STO: BTC / STC on a closing order. */
  tag?: string;
  text: string;
  quote: string | null;
}

export interface TradeCardModel {
  key: string;
  symbol: string;
  /** Where the symbol links (its chart), on the card; a row's head is a button, so it links once opened. */
  symbolHref?: string;
  spot: string | null;
  shape: string;
  /** The shape as a row says it, where the list around it already says the rest. */
  rowShape?: string;
  chips: ReactNode;
  /** Whole-position cash, signed: a credit is +, a debit −. */
  cash: number | null;
  /** The figure is a reference, not the trade's (a screener row with no pick): drawn muted. */
  cashMuted?: boolean;
  side: string[];
  /** 0-100; the bar's share of the cap it is measured against. */
  bar: number | null;
  barTitle: string;
  label: string;
  open: { date: string; price: string; /** The step's word; "open" unless the order closed something. */ role?: string };
  legs: TradeCardLeg[];
  after: string[];
  foot: [string, string];
  /** No measure to draw the bar against (a hand trade has no worst case): the track is left out. */
  hideBar?: boolean;
  /** Shown for the reason in its foot, not offered: drawn faded. */
  faded?: boolean;
  /** A button or two under the foot (a lightbox the card opens); drawn on the card, not on its row. */
  extra?: ReactNode;
  /** A line another reading adds under the trade (the income list's skate line): on the card above its
   *  foot, and under the row itself, outside the row's button, so it shows before the row is opened. */
  note?: ReactNode;
  /** More of that reading, on the card only (an opened row shows it). */
  detail?: ReactNode;
}

export function TradeCard({ m }: { m: TradeCardModel }) {
  return (
    <article className={`pos-card tc-card${m.faded ? " is-faded" : ""}`} aria-label={`${m.symbol}: ${m.shape}`}>
      <span className="pos-card-head">
        <span className="pos-card-titles">
          <span className="pos-card-sym-line">
            {m.symbolHref ? (
              <Link className="pos-card-sym module-link" to={m.symbolHref} title={`Open ${m.symbol}'s chart`}>
                {m.symbol}
              </Link>
            ) : (
              <span className="pos-card-sym">{m.symbol}</span>
            )}
            {m.spot ? <span className="pos-card-spot">{m.spot}</span> : null}
          </span>
          <span className="pos-card-shape">{m.shape}</span>
        </span>
        <span className="pos-card-chips">{m.chips}</span>
      </span>
      <span className="pos-card-figs">
        <span className={`pos-card-pnl ${m.cashMuted ? "muted" : tone(m.cash)}`}>{fmtCash(m.cash)}</span>
        <span className="pos-card-side">
          {m.side.map((s, i) => (
            <span key={i}>
              {i > 0 ? <br /> : null}
              {s}
            </span>
          ))}
        </span>
      </span>
      {m.hideBar ? null : (
        <span className="pos-bar" title={m.barTitle}>
          <span className="pos-bar-fill tc-bar-cap" style={{ width: `${Math.max(0, Math.min(100, m.bar ?? 0))}%` }} />
        </span>
      )}
      <span className="pos-chain-label">{m.label}</span>
      <ol className="pos-chain" aria-label="the order that would open it">
        <li className="pos-step pos-step-open">
          <span className="pos-dot" aria-hidden="true" />
          <div className="pos-step-body">
            <div className="pos-step-head">
              <span className="pos-step-date">{m.open.date}</span>
              <span className="pos-role">{m.open.role ?? "open"}</span>
              <span className="pos-step-price">{m.open.price}</span>
            </div>
            <ul className="pos-legs">
              {shapeOrder(m.legs, (l) => ({ action: l.tag ?? null, text: l.text })).map((l, j) => (
                <li key={j} className="pos-leg">
                  <span className={`pos-leg-act ${l.buy ? "is-buy" : "is-sell"}`}>{l.tag ?? (l.buy ? "BTO" : "STO")}</span>
                  <span>{l.text}</span>
                  {l.quote ? <span className="tc-leg-quote">{l.quote}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        </li>
        <li className="pos-step pos-step-now">
          <span className="pos-dot" aria-hidden="true" />
          <div className="pos-step-body">
            <div className="pos-step-now-line">
              {m.after.map((a, i) => (
                <span key={i}>{a}</span>
              ))}
            </div>
          </div>
        </li>
      </ol>
      {m.note ? <div className="tc-note">{m.note}</div> : null}
      {m.detail ? <div className="tc-detail">{m.detail}</div> : null}
      <span className="pos-card-foot">
        <span>{m.foot[0]}</span>
        <span className="pos-card-reason">{m.foot[1]}</span>
      </span>
      {m.extra ? <div className="tc-extra">{m.extra}</div> : null}
    </article>
  );
}

/** The trades as cards, or as rows when the card around them has chosen rows (ListViewContext). */
export function TradeCards({ models, empty }: { models: TradeCardModel[]; empty?: string }) {
  const view = useListView();
  if (models.length === 0) return empty ? <p className="muted">{empty}</p> : null;
  if (view === "rows") return <TradeRows models={models} />;
  return (
    <div className="tc-grid">
      {models.map((m) => (
        <TradeCard key={m.key} m={m} />
      ))}
    </div>
  );
}

/**
 * One line a trade, drawn from the same model as its card so the two cannot disagree: name, shape and
 * date, the cash, the bar against the cap with its words, what it does to the book, the chips. A row
 * opens its card in place; on a phone each row folds to two lines.
 */
function TradeRows({ models }: { models: TradeCardModel[] }) {
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (k: string) => {
    const next = new Set(open);
    if (next.has(k)) next.delete(k);
    else next.add(k);
    setOpen(next);
  };
  return (
    <div className="tr-list" role="list">
      {models.map((m) => (
        <div key={m.key} role="listitem" className={m.faded ? "tr-item is-faded" : "tr-item"}>
          <TrRow open={open.has(m.key)} onToggle={() => toggle(m.key)} label={m.symbol} chips={m.chips}>
            <span className="tr-sym">
              {m.symbol}
              {m.spot ? <span className="tr-spot">{m.spot}</span> : null}
            </span>
            <span className="tr-shape">
              {m.rowShape ?? m.shape}
              {/* Every proposal says "proposed": on a row it is noise, so only another date is shown. */}
              {m.open.date === "proposed" ? null : ` · ${m.open.date}`}
            </span>
            <span className={`tr-cash ${m.cashMuted ? "muted" : tone(m.cash)}`}>{fmtCash(m.cash)}</span>
            <span className="tr-cap" title={m.barTitle}>
              {m.hideBar ? null : (
                <span className="pos-bar">
                  <span className="pos-bar-fill tc-bar-cap" style={{ width: `${Math.max(0, Math.min(100, m.bar ?? 0))}%` }} />
                </span>
              )}
              <span className="tr-cap-label">{m.label}</span>
            </span>
            <span className="tr-after">{m.after.join(" · ")}</span>
          </TrRow>
          {m.note && !open.has(m.key) ? <div className="tr-note">{m.note}</div> : null}
          {open.has(m.key) ? (
            <div className="tr-open">
              <TradeCard m={m} />
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}

/* ---------------------------------------------------------------- the mappers */

function signed(v: number | null, digits = 1): string {
  return v === null ? "—" : `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}`;
}

/** "@ 1.84" from a bid and an ask: the leg's mid, as the order chain prints a fill. */
function atMid(bid: number | null, ask: number | null): string {
  return bid === null || ask === null ? "" : ` @ ${((bid + ask) / 2).toFixed(2)}`;
}

function quote(bid: number | null, ask: number | null, delta: number | null): string {
  const q = bid === null && ask === null ? "" : `${bid ?? "—"} / ${ask ?? "—"}`;
  const d = delta === null ? "" : `Δ ${delta.toFixed(2)}`;
  return [q, d].filter(Boolean).join(" · ");
}

/** "18 Dec" from "2026-12-18". */
export function dayMonth(iso: string | null): string {
  if (!iso) return "—";
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${Number(iso.slice(8, 10))} ${names[Number(iso.slice(5, 7)) - 1] ?? ""}`;
}

function share(part: number | null, whole: number | null): number | null {
  return part === null || whole === null || whole === 0 ? null : (Math.abs(part) / whole) * 100;
}

const KIND: Record<string, string> = {
  short_put: "short put",
  put_spread: "put credit spread",
  call_spread: "call credit spread",
  covered_call: "covered call",
};

/** An income candidate at the size manage fitted (`units`), against the per-trade cap in dollars. */
export function candidateModel(
  c: ManageCandidate,
  capDollars: number | null,
  chips: ReactNode,
  /** The per-share net price as the income card states it (`netPrice`), and what a narrowed row is. */
  said: { price: string; narrowed: string | null; units?: number; binding?: string | null; waiting?: string },
): TradeCardModel {
  // A waiting trade is drawn at the size it takes once the book has room (`ifRoom`).
  const n = said.units ?? c.units;
  const binding = said.units === undefined ? c.binding : (said.binding ?? null);
  const cash = c.perUnit.cash === null ? null : c.perUnit.cash * n;
  // The loss the cap was applied to: a spread's max loss, a short put's 1st-percentile stress loss.
  const risk = c.kind === "covered_call" ? null : c.perUnit.stressLoss === null ? null : Math.abs(c.perUnit.stressLoss) * n;
  const price = said.price;
  const o = c.odds;
  return {
    key: `${c.underlying}-${c.kind}-${c.expiry ?? ""}-${c.legs.map((l) => l.strike).join("/")}`,
    symbol: c.underlying,
    spot: null,
    shape: `${KIND[c.kind] ?? c.kind.replace(/_/g, " ")} · income${said.narrowed ? ` · ${said.narrowed}` : ""}${said.waiting ? ` · waiting for ${said.waiting}` : ""}`,
    rowShape: `${KIND[c.kind] ?? c.kind.replace(/_/g, " ")}${said.narrowed ? ` · ${said.narrowed}` : ""}`,
    chips,
    cash,
    side: [`${price} at mid${n > 1 ? ` × ${n}` : ""}`, `${c.dte ?? "—"} days · ${dayMonth(c.expiry)}`],
    bar: share(risk, capDollars),
    barTitle: "the loss the per-trade cap is applied to, against that cap",
    label:
      c.kind === "covered_call"
        ? "covered by shares held"
        : `${c.kind === "short_put" ? "1st-percentile loss" : "max loss"} ${fmtMoney(risk)}${capDollars === null ? "" : ` of a ${fmtMoney(capDollars)} cap`}`,
    open: { date: "proposed", price },
    legs: c.legs.map((l) => ({
      buy: l.quantity > 0,
      text: `${Math.abs(l.quantity) * n} ${c.expiry ?? "—"} ${l.strike}${l.right}${atMid(l.bid, l.ask)}`,
      quote: quote(l.bid, l.ask, l.delta),
    })),
    after: [
      `delta ${signed(c.perUnit.bwd === null ? null : c.perUnit.bwd * n)} SPY sh`,
      `theta ${fmtCash(c.perUnit.theta === null ? null : c.perUnit.theta * n)} per day`,
    ],
    foot: [
      `next stops at: ${binding ?? "max contracts"}`,
      // A spread's odds: the chance of any loss / of the max loss, its break-even, and what getting in
      // costs as a share of the credit. A known earnings date is after expiry (or the trade was dropped),
      // so only an unknown one is said.
      o
        ? `odds ${fmtFrac(o.pLoss, 0)} / ${fmtFrac(o.pMaxLoss, 0)} · b/e ${o.breakEven ?? "—"} · cost ${fmtFrac(o.entryCostShare, 0)}`
        : c.earningsUnknown
          ? "earnings date unknown: check before sending"
          : "re-quote before sending",
    ],
  };
}

/** A calendar or diagonal at manage's size. The debit is per share; theta, the profits and the max
 *  loss are whole-position dollars for one unit (TimeSpreadTable), so each is times the units. */
export function timeSpreadModel(s: TimeSpreadStructure, capDollars: number | null): TradeCardModel {
  const n = s.units ?? 1;
  const debit = s.debitMid === null ? null : -s.debitMid * 100 * n;
  const [longQ, shortQ] = s.entryQuotes ?? [
    [null, null],
    [null, null],
  ];
  const leg = (l: TimeSpreadStructure["longLeg"], exp: string, q: [number | null, number | null]) =>
    l ? `${n} ${exp} ${l.strike ?? "—"}${l.right ?? ""}${atMid(q[0], q[1])}` : "—";
  const maxLoss = s.maxLoss === null ? null : Math.abs(s.maxLoss) * n;
  return {
    key: `${s.underlying}-${s.kind}-${s.front}-${s.back}-${s.label}`,
    symbol: s.underlying,
    spot: s.spot === null ? null : s.spot.toFixed(2),
    shape: `${s.label || s.kind} · ${s.direction}`,
    chips: (
      <>
        {s.units !== null && s.units > 0 ? (
          <span className="chip chip-ok">fits ×{s.units}</span>
        ) : (
          <span className="chip chip-warn">too big</span>
        )}
        {s.heldName ? <span className="chip">held name</span> : null}
      </>
    ),
    cash: debit,
    side: [
      `${s.debitMid === null ? "—" : s.debitMid.toFixed(2)} db at mid${n > 1 ? ` × ${n}` : ""}`,
      `${dayMonth(s.front)} / ${dayMonth(s.back)}`,
    ],
    bar: share(maxLoss, capDollars),
    barTitle: "the debit at risk, against the per-trade cap",
    label: `max loss ${fmtMoney(maxLoss)}${capDollars === null ? "" : ` of a ${fmtMoney(capDollars)} cap`}${s.binding ? ` · next stops at ${s.binding}` : ""}`,
    open: { date: "proposed", price: s.debitMid === null ? "—" : `${s.debitMid.toFixed(2)} db` },
    legs: [
      { buy: false, text: leg(s.shortLeg, s.front, shortQ), quote: quote(shortQ[0], shortQ[1], null) },
      { buy: true, text: leg(s.longLeg, s.back, longQ), quote: quote(longQ[0], longQ[1], null) },
    ],
    after: [
      `theta ${fmtCash(s.thetaDay === null ? null : s.thetaDay * n)} per day`,
      `flat at the front's expiry ${fmtCash(s.pnlFlat === null ? null : s.pnlFlat * n)}`,
    ],
    foot: [
      `front IV ${fmtFrac(s.frontIv, 0)} · back ${fmtFrac(s.backIv, 0)}${s.bpAfterPct !== null ? ` · buying power after ${fmtFrac(s.bpAfterPct, 0)}` : ""}`,
      s.earningsDate ? `earnings ${s.earningsDate}` : s.rollBy ? `roll by ${s.rollBy}` : "no earnings date inside its life",
    ],
    faded: !(s.units !== null && s.units > 0),
  };
}

/** One sized hedge; the bar is the share of the needed delta it covers. */
const IDEA_KIND: Record<string, string> = {
  front_roll: "roll the front short",
  untested_side: "roll the untested side",
  pmcc_roll: "PMCC roll",
  new_spread: "new spread",
};

/** Each flag's chip word; its sentence is on the card's after line. */
const IDEA_FLAG: Record<string, string> = {
  rule_off: "rule off",
  oversize: "oversize",
  inverts: "inverts",
  earnings: "earnings",
  past_cap: "past the cap",
  width: "width holds",
  thin: "thin width",
};

/**
 * One delta idea (packages/manage `deltaideas.py`) as a trade card: the roll as one order, closing legs
 * first, with the delta it moves and where that leaves the book. Every figure is manage's.
 */
export function deltaIdeaModel(i: ManageDeltaIdea, benchmark: string | null): TradeCardModel {
  const price = i.price === null ? "—" : `${Math.abs(i.price).toFixed(2)} ${i.price >= 0 ? "cr" : "db"}`;
  const bp =
    i.buyingPowerChange === null
      ? "buying power not modelled"
      : i.buyingPowerChange === 0
        ? "no buying power moves"
        : `ties up ${fmtMoney(i.buyingPowerChange)}`;
  return {
    key: `${i.kind}-${i.tradeId ?? i.underlying}-${i.header}`,
    symbol: i.underlying,
    spot: null,
    shape: `${i.shape ?? "not held"} · ${IDEA_KIND[i.kind] ?? i.kind}`,
    chips: (
      <>
        {i.flags.map((f) => (
          <span key={f.key} className={`chip ${f.key === "width" ? "chip-ok" : "chip-warn"}`} title={f.text}>
            {IDEA_FLAG[f.key] ?? f.key}
          </span>
        ))}
        {i.inBandAfter === false ? <span className="chip chip-warn">outside the band after</span> : null}
      </>
    ),
    cash: i.cash,
    side: [`${price} at mid`, `natural ${i.natural === null ? "—" : `${Math.abs(i.natural).toFixed(2)} ${i.natural >= 0 ? "cr" : "db"}`}`],
    bar: null,
    barTitle: "",
    hideBar: true,
    label: `moves delta ${signed(i.bwdChange)} to ${signed(i.afterBwd)} ${benchmark ?? "SPY"} sh${
      i.plainBwdChange !== null ? ` · the same-strike roll moves ${signed(i.plainBwdChange)}` : ""
    }`,
    open: { date: "proposed", price, role: i.kind === "new_spread" ? "open" : "roll" },
    legs: i.legs.map((l) => ({
      buy: l.action.startsWith("B"),
      tag: l.action,
      text: `${l.quantity} ${l.label}${l.mid === null ? "" : ` @ ${l.mid.toFixed(2)}`}`,
      quote: quote(l.bid, l.ask, l.delta),
    })),
    after: [i.explanation, ...i.flags.map((f) => f.text)],
    foot: [
      `theta ${i.thetaChange === null ? "—" : `${i.thetaChange >= 0 ? "+" : "−"}${fmtMoney(Math.abs(i.thetaChange))}`} per day · ${bp}`,
      "nothing is placed",
    ],
  };
}

export function hedgeModel(s: ManageHedgeSuggestion, h: ManageHedges): TradeCardModel {
  const a = s.after;
  const covered = s.bwdChange !== null && h.need ? (s.bwdChange / h.need) * 100 : null;
  return {
    key: s.kind,
    symbol: h.root ?? "—",
    spot: null,
    shape: `${s.structure ?? s.kind} · hedge`,
    chips: (
      <>
        <span className="chip">hedge</span>
        {a?.inBand === true ? <span className="chip chip-ok">in band after</span> : null}
        {a?.inBand === false ? <span className="chip chip-warn">still outside</span> : null}
        {s.pastCap ? <span className="chip chip-warn">past the cap</span> : null}
      </>
    ),
    cash: s.cash,
    side: [
      `${s.priceLabel ?? "—"} at mid${s.units && s.units > 1 ? ` × ${s.units}` : ""}`,
      `natural ${s.natural === null ? "—" : `${Math.abs(s.natural).toFixed(2)} ${s.natural >= 0 ? "cr" : "db"}`} · ${h.dte ?? "—"} days`,
    ],
    bar: covered,
    barTitle: "the share of the delta it needs that this hedge covers",
    label: `${s.units ?? "—"} unit${s.units === 1 ? "" : "s"} · covers ${signed(s.bwdChange)} of the ${signed(h.need)} sh needed · max loss ${fmtMoney(s.maxLoss)}`,
    open: { date: "proposed", price: s.priceLabel ?? "—" },
    // The label is "XSP 2026-12-18 785C": the root is the card's name, so the leg starts at its expiry.
    legs: s.legs.map((l) => ({
      buy: l.quantity > 0,
      text: `${Math.abs(l.quantity)} ${l.label.replace(/^\S+\s+(?=\d{4}-)/, "")}${l.mid === null ? "" : ` @ ${l.mid.toFixed(2)}`}`,
      quote: quote(l.bid, l.ask, l.delta),
    })),
    after: a
      ? [`after: delta ${signed(a.bwd)} SPY sh`, `theta ${fmtMoney(a.theta)} per day`, `buying power ${fmtFrac(a.buyingPowerUsedPct, 0)}`]
      : ["no after-figures"],
    foot: [
      `break-even after ${fmtFrac(a?.breakevenPct ?? null, 2)}`,
      s.pastCap
        ? "past the buying-power cap: offered anyway, because a debit spread only lowers the book's worst case"
        : "nothing is placed",
    ],
  };
}
