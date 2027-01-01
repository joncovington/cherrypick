/**
 * The put or call picked on the income list: what one contract makes or loses at expiry, its money, what is
 * known about the name, and the order in words. Every dollar is `income-lists`' own (`trade`), the cash it
 * ties up is manage's; this places them. It sends nothing: Copy copies the order without a price.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import type { IncomeListPayload, IncomeListRow, IncomeTradeTerms, PlanAccount, SkateBand } from "@console/shared";
import { Card } from "../../components/DataTable";
import { fmtCount, fmtGrouped } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { Legend, NR, Rows, help, shortDay, whole, type Row } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { ExitPlanBox, exitNote } from "./ExitPlanBox";
import { fairText, isCash, tooMuch } from "./OwnListTab";
import { SkateBlock, skateHref } from "./SkateLine";
import type { SkateLens } from "./skateRows";

const isCall = (r: IncomeListRow) => r.delta > 0;
export const tradeName = (r: IncomeListRow) => `${r.strike} ${isCall(r) ? "call" : "put"}`;

/** The order in words, with no price in it: the one on the page is hours old. */
export const orderText = (r: IncomeListRow) => `Sell 1 ${r.symbol} ${shortDay(r.expiry)} ${tradeName(r)} to open`;

/** "about 1 time in 6". */
export function odds(p: number): string {
  if (p >= 0.4) return `about ${Math.round(p * 100)} times in 100`;
  return p < 0.01 ? "less than 1 time in 100" : `about 1 time in ${Math.round(1 / p)}`;
}

export function earningsWords(r: Pick<IncomeListRow, "earnings" | "earningsDate" | "earningsEstimated">): string {
  const when = r.earningsDate ? `${shortDay(r.earningsDate)}${r.earningsEstimated ? ", estimated" : ""}` : "";
  if (r.earnings === "none") return "none, a fund";
  if (r.earnings === "in-trade") return `before expiry, ${when}`;
  if (r.earnings === "clear") return `after expiry, ${when}`;
  return r.earningsDate ? `last one ${shortDay(r.earningsDate)}, next not posted` : "date not posted";
}

/** A list built before the state was recorded carries only the in-trade flag: a false there never meant clear. */
export function exDividendWords(r: Pick<IncomeListRow, "exDividend" | "exDividendDate"> & { exDividendInTrade?: boolean | null }): string {
  const when = r.exDividendDate ? `, ${shortDay(r.exDividendDate)}` : "";
  const state = r.exDividend ?? (r.exDividendInTrade ? "in-trade" : "unknown");
  if (state === "in-trade") return `before expiry${when}`;
  if (state === "after") return `after expiry${when}`;
  if (state === "past") return `last one${when.slice(1)}, next not posted`;
  return "date not posted";
}

export function fairWords(r: Pick<IncomeListRow, "fair">): string {
  const f = r.fair;
  if (f === null || f.fairState !== "valued" || f.fairGap === null || f.fairValue === null) return fairText(f);
  const side = f.fairGap > 0 ? "over" : f.fairGap < 0 ? "under" : "at";
  const gap = side === "at" ? "at" : `${Math.abs(f.fairGap * 100).toFixed(0)}% ${side}`;
  return `${gap} a model value of ${fmtGrouped(f.fairValue)}${f.fairFlags.length > 0 ? " †" : ""}`;
}

/* --- the payoff --------------------------------------------------------------------------- */

/** Round share prices for the axis, about five of them. */
export function priceTicks(lo: number, hi: number): number[] {
  const raw = (hi - lo) / 5;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let k = Math.ceil(lo / step); k * step < hi; k++) out.push(Number((k * step).toFixed(4)));
  return out.filter((v) => (v - lo) / (hi - lo) > 0.03 && (hi - v) / (hi - lo) > 0.03);
}

/** Profit or loss at expiry by share price, through the builder's own points: the fall it reads, breakeven, and
 *  the strike with the most it makes, flat from there. */
function Payoff({ r, t, day }: { r: IncomeListRow; t: IncomeTradeTerms; day: string }) {
  const lo = t.downPrice;
  const hi = Math.max(r.spot, r.strike) + 0.25 * (Math.max(r.spot, r.strike) - lo);
  const top = t.maxProfit + 0.14 * (t.maxProfit - t.downNet);
  const x = (p: number) => ((p - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((top - v) / (top - t.downNet)) * 100;
  const be = x(t.breakeven);
  const k = x(r.strike);
  const max = y(t.maxProfit);
  const zero = y(0);
  const marks = [
    { key: "strike", at: k, value: fmtGrouped(r.strike, Number.isInteger(r.strike) ? 0 : 2), words: "strike" },
    { key: "spot", at: x(r.spot), value: fmtGrouped(r.spot), words: `on ${shortDay(day)}` },
  ].sort((a, b) => a.at - b.at);
  // Two markers too near for their labels to stand centered: each leans away from the other.
  const close = marks[1]!.at - marks[0]!.at < 24;
  const gain = t.maxProfit > 0;
  return (
    <>
      <div
        className="pk-pay"
        role="img"
        aria-label={`At expiry: ${whole(t.maxProfit)} at ${r.strike} or above, zero at ${t.breakeven.toFixed(2)}, ${whole(t.downNet)} at ${t.downPrice.toFixed(2)}`}
      >
        <div className="pk-pay-y">
          <span style={{ top: `${max}%` }}>{whole(t.maxProfit)}</span>
          {zero - max > 9 ? <span style={{ top: `${zero}%` }}>$0</span> : null}
          <span style={{ top: "100%" }}>{whole(t.downNet)}</span>
        </div>
        <div className="pk-pay-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {gain ? <polygon className="is-gain" points={`${be},${zero} ${k},${max} 100,${max} 100,${zero}`} /> : null}
            <polygon
              className="is-loss"
              points={gain ? `0,${zero} 0,100 ${be},${zero}` : `0,${zero} 0,100 ${k},${max} 100,${max} 100,${zero}`}
            />
            <line className="is-zero" x1="0" x2="100" y1={zero} y2={zero} />
            <polyline className="is-line" points={`0,100 ${k},${max} 100,${max}`} />
          </svg>
          {marks.map((m, i) => (
            <span
              key={m.key}
              className={`pk-mark is-${m.key} ${close ? (i === 0 ? "is-left" : "is-right") : ""}`}
              style={{ left: `${m.at}%` }}
            >
              <span>
                <b>{m.value}</b>
                {m.words}
              </span>
            </span>
          ))}
        </div>
        <div className="pk-pay-x">
          {priceTicks(lo, hi).map((v) => (
            <span key={v} style={{ left: `${x(v)}%` }}>
              {v}
            </span>
          ))}
        </div>
      </div>
      <Legend
        items={[
          ["pk-key is-gain", "you make money"],
          ["pk-key is-loss", "you lose money"],
          ["pk-key is-none", `share price on ${shortDay(r.expiry)}`],
        ]}
      />
    </>
  );
}

/* --- the card ----------------------------------------------------------------------------- */

function moneyRows(r: IncomeListRow, t: IncomeTradeTerms, basis: IncomeListPayload["fitBasis"]): Row[] {
  const call = isCall(r);
  const pctDown = `${Math.round(t.downFraction * 100)}%`;
  const pct = t.netReturn === null ? NR : `${(t.netReturn * 100).toFixed(2)}%`;
  return [
    { label: `Entry, 1 ${call ? "call" : "put"} at ${r.working ?? ""} cr`, value: <Cash v={r.premium} /> },
    { label: "Opening fee, estimated", value: <Cash v={-t.feeOpen} /> },
    { label: "Credit after fees", value: <Cash v={t.netCredit} />, total: true },
    ...(basis !== null && !call
      ? [
          {
            label: isCash(basis) ? "Cash it ties up" : "Margin it ties up",
            value:
              r.cashNeeded === null ? (
                <span className="muted">not checked</span>
              ) : (
                `$${r.cashNeeded.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
              ),
          },
        ]
      : []),
    { label: call ? "Credit as a share of the stock price" : "Credit as a share of the strike", value: pct },
    { label: "Breaks even at", value: fmtGrouped(t.breakeven) },
    ...(call ? [{ label: `If the shares are sold at ${r.strike}`, value: <Cash v={t.maxProfit} /> }] : []),
    {
      label: call
        ? `If the share falls ${pctDown}, to ${fmtGrouped(t.downPrice)}`
        : `If it ends ${pctDown} under the strike, ${fmtGrouped(t.downPrice)}`,
      value: <Cash v={t.downNet} />,
    },
    { label: "Most it can lose, share at zero", value: <Cash v={t.zeroNet} /> },
  ];
}

export const KIND: Record<string, string> = { "Exchange Traded Fund": "Fund", "Depository Receipt": "ADR" };

/** `note` is shown under the order and never copied: it is what to do later. */
export function CopyOrder({ text, note = null }: { text: string; note?: string | null }) {
  const [said, setSaid] = useState<"Copy" | "Copied" | "Not copied">("Copy");
  return (
    <div className="pk-order">
      <span>
        {text}
        {note === null ? null : <small>{note}</small>}
      </span>
      <button
        type="button"
        className="btn"
        aria-live="polite"
        title="Copies the order without a price: get a new one first. Nothing is sent."
        onClick={() => {
          // A page served over plain http from another machine has no clipboard.
          Promise.resolve()
            .then(() => navigator.clipboard.writeText(text))
            .then(
              () => setSaid("Copied"),
              () => setSaid("Not copied"),
            );
        }}
      >
        {said}
      </button>
    </div>
  );
}

export function IncomeTrade({
  r,
  day,
  basis,
  account,
  skate,
  onBand,
}: {
  r: IncomeListRow;
  day: string;
  basis: IncomeListPayload["fitBasis"];
  account: PlanAccount | null | undefined;
  skate: { lens: SkateLens | undefined; band: SkateBand; run: boolean; cut: boolean; failed: boolean; waiting: boolean };
  onBand: (b: SkateBand) => void;
}) {
  const call = isCall(r);
  const [willing, setWilling] = useState(false);
  const own = willing && !call;
  const t = r.trade;
  const p = t?.probPastStrike ?? null;
  const past = call ? "above" : "below";
  const facts: Array<[string, string]> = [
    ["Earnings", earningsWords(r)],
    ...(call ? ([["Ex-dividend", exDividendWords(r)]] as Array<[string, string]>) : []),
    ["Quote", `${r.bid === null ? "no" : fmtGrouped(r.bid)} bid, ${r.ask === null ? "no" : fmtGrouped(r.ask)} ask`],
    ["Open interest", r.openInterest === null ? "not read" : fmtCount(r.openInterest)],
    ["Delta", Math.abs(r.delta).toFixed(2)],
    ["Volatility priced in", `${(r.iv * 100).toFixed(0)}% per year`],
    ["Price against fair value", fairWords(r)],
  ];
  return (
    <Card
      title={`${r.symbol} ${tradeName(r)}`}
      collapseKey="income-trade"
      className="ss-card pk-trade"
      help={help(`${r.symbol} ${tradeName(r)}`, [
        ["At expiry", "One contract held to the end. Closing early adds its own fees."],
        ...(call
          ? ([["The shares", "The figures count 100 shares from this list’s price, not from what you paid for yours."]] as Array<
              [string, string]
            >)
          : []),
        ["The chance", "What the option’s own price implies, by a standard model. It is not a forecast."],
        ["Fair value", "A model estimate from annual statements, tested with no edge. A dagger marks one the model flagged."],
        ["The order", "The console sends nothing. Copy the words and place the order yourself, at a new price."],
      ])}
      warnings={
        <>
          <span className="chip">{r.type === null ? "type not known" : (KIND[r.type] ?? r.type)}</span>
          {r.fit === true ? (
            <span
              className="chip chip-ok"
              title={
                call
                  ? "You hold 100 shares free of another call."
                  : r.cashNeeded !== null && basis?.availableBp != null
                    ? `Ties up $${Math.round(r.cashNeeded).toLocaleString("en-US")} of the $${Math.round(basis.availableBp).toLocaleString("en-US")} free.`
                    : "Within what the account has free."
              }
            >
              fits
            </span>
          ) : r.fit === false ? (
            <span className="chip chip-warn">{call ? "no free lot" : tooMuch(basis)}</span>
          ) : basis !== null ? (
            <span className="chip" title="Nothing checked this one against the account.">
              not checked
            </span>
          ) : null}
        </>
      }
    >
      {t !== null ? (
        <>
          <Lead value={<Cash v={t.netCredit} />} unit={call ? `for the call if it ends below ${r.strike}` : `if it ends above ${r.strike}`}>
            {p === null ? null : `the option’s price puts it ${past} ${r.strike} ${odds(p)}`}
            {p !== null && call ? ", and your shares are sold there" : null}
          </Lead>
          <Payoff r={r} t={t} day={day} />
          {!call && r.exitPlan ? (
            <div className="mode-toggle pk-own" role="group" aria-label="Why you sell this put">
              {([false, true] as const).map((v) => (
                <button
                  key={String(v)}
                  type="button"
                  className={v === willing ? "mode-btn active" : "mode-btn"}
                  aria-pressed={v === willing}
                  title={v ? "You would buy the 100 shares at the strike" : "You want the credit, not the shares"}
                  onClick={() => setWilling(v)}
                >
                  {v ? "Willing to own" : "Premium only"}
                </button>
              ))}
            </div>
          ) : null}
          <ExitPlanBox
            plan={r.exitPlan}
            account={account}
            atRisk={null}
            expiry={r.expiry}
            own={own ? { price: t.breakeven, cash: r.strike * 100 } : null}
          />
          <Rows rows={moneyRows(r, t, basis)} />
        </>
      ) : r.premium !== null ? (
        <>
          <Lead value={<Cash v={r.premium} />} unit="before fees">
            this day’s list was built before the opening fee and the losses were worked out
          </Lead>
        </>
      ) : (
        <Lead value="No quote" unit="for this option">
          the afternoon reading had no price to work from
        </Lead>
      )}
      <dl className="pk-facts">
        {facts.map(([name, words]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{words}</dd>
          </div>
        ))}
      </dl>
      <SkateBlock {...skate} onBand={onBand} />
      <CopyOrder text={orderText(r)} note={exitNote(r.exitPlan, own)} />
      <Foot>
        <Link className="pf-more" to={chartHref(r.symbol, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
        {skate.lens !== undefined ? (
          <Link className="pf-more" to={skateHref(r.symbol, call ? "C" : "P", skate.band, day)}>
            In skate <span aria-hidden="true">›</span>
          </Link>
        ) : null}
      </Foot>
    </Card>
  );
}
