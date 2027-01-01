/**
 * The debit spread picked on the list: what one contract costs and can make at expiry, its other widths, why it is
 * listed, its money, and the order in words. Every dollar is `income-lists`' own, the amount it is measured
 * against is manage's. It sends nothing: Copy copies the order without a price.
 */
import { Link } from "react-router-dom";
import type { DebitSpreadRow, DebitSpreadWidth, PlanAccount } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { fmtGrouped } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { Legend, NR, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { SpreadPayoff, setupWords } from "./CreditTrade";
import { ExitPlanBox, exitNote } from "./ExitPlanBox";
import { CopyOrder, KIND, earningsWords, exDividendWords, fairWords, odds } from "./IncomeTrade";
import { costOf, madeOf } from "./debitRows";

const right = (r: DebitSpreadRow) => (r.spread === "put" ? "P" : "C");
/** "280/287.5C": the strike bought, then the one sold. */
export const strikes = (r: DebitSpreadRow, w: DebitSpreadWidth) => `${r.long.strike}/${w.short.strike}${right(r)}`;
export const spreadName = (r: DebitSpreadRow, w: DebitSpreadWidth) => `${r.long.strike}/${w.short.strike} ${r.spread} spread`;
/** The order in words, with no price in it: the one on the page is hours old. */
export const spreadOrder = (r: DebitSpreadRow, w: DebitSpreadWidth) =>
  `Buy 1 ${r.symbol} ${shortDay(r.expiry)} ${spreadName(r, w)} to open`;

/** The account's amount, with cents only where it has some: rounded, it could call a spread over it within it. */
export const amount = (v: number) => `$${fmtGrouped(v, Number.isInteger(v) ? 0 : 2)}`;

/** The price per share, to the quarter cent the working price can land on, so it agrees with the dollars. */
function price(v: number): string {
  const units = Math.round(v * 10_000);
  return v.toFixed(units % 100 === 0 ? 2 : units % 10 === 0 ? 3 : 4);
}

const quote = (bid: number | null, ask: number | null) =>
  `${bid === null ? "no" : fmtGrouped(bid)} bid, ${ask === null ? "no" : fmtGrouped(ask)} ask`;
const pct = (v: number) => `${(v * 100).toFixed(0)}%`;

/* --- the widths --------------------------------------------------------------------------- */

function Widths({
  r,
  w,
  rule,
  dollars,
  onWidth,
}: {
  r: DebitSpreadRow;
  w: DebitSpreadWidth;
  /** The width the list leads with, and whether it does so for fitting. */
  rule: { width: DebitSpreadWidth; fits: boolean };
  dollars: number | null;
  onWidth: (w: DebitSpreadWidth) => void;
}) {
  if (r.widths.length < 2) return null;
  const each = r.widths.some((x) => x.trade !== null);
  return (
    <div className="pk-widths">
      <h4>
        Other widths
        <CardHelpButton
          cardTitle="other widths"
          help={help("Other widths", [
            ["Pick one", "The figures and the graph follow it. The list keeps its own."],
            ["Per $1", "What it can make for each dollar it costs, both after the opening fee."],
            ["Which widths", "Every strike past the one bought, as far as the rule goes, that can make at least its price before fees."],
          ])}
        />
      </h4>
      <div className="pk-width pk-width-head is-debit" aria-hidden="true">
        <span>Width</span>
        <span>You sell</span>
        <span>Costs</span>
        <span>Can make</span>
        <span>{each ? "Per $1" : ""}</span>
      </div>
      <ul>
        {r.widths.map((x) => {
          const on = x === w;
          const over = dollars !== null && costOf(x) > dollars;
          return (
            <li key={x.short.strike} className={on ? "is-on" : undefined}>
              <button
                type="button"
                className="pk-width is-debit"
                aria-pressed={on}
                aria-label={`${r.symbol} ${spreadName(r, x)}`}
                onClick={() => onWidth(x)}
              >
                <span>${Number.isInteger(x.width) ? x.width : x.width.toFixed(2)}</span>
                <span>
                  {x.short.strike}
                  {right(r)}
                </span>
                <span>
                  <Cash v={-costOf(x)} />
                </span>
                <span>
                  <Cash v={madeOf(x)} />
                </span>
                <span>{x.trade !== null ? `$${x.trade.profitPerDollar.toFixed(2)}` : each ? NR : null}</span>
              </button>
              <span className="pk-width-chips">
                {x === rule.width && rule.fits && x.trade !== null ? (
                  <span className="chip chip-ok" title="The widest one the account can spend on, and the one the list shows.">
                    widest fit
                  </span>
                ) : null}
                {over ? (
                  <span className="chip chip-warn" title={`One contract costs more than ${amount(dollars)}.`}>
                    over budget
                  </span>
                ) : null}
                {x.passes === false ? (
                  <span className="chip chip-warn" title="As one order, it costs too much to trade or a leg has too little open interest.">
                    thin
                  </span>
                ) : null}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/* --- why it is listed --------------------------------------------------------------------- */

function WhyListed({ r, rankMax }: { r: DebitSpreadRow; rankMax: number | null }) {
  const when = r.ivRankDate === null ? "" : `, ${shortDay(r.ivRankDate)}`;
  return (
    <div className="pk-iv is-rank">
      <h4>Why it is listed</h4>
      <ul>
        <li className="is-front">
          <span>IV rank{when}</span>
          <i role="img" aria-label={`IV rank ${r.ivRank.toFixed(0)} of 100${rankMax === null ? "" : `, the rule needs under ${rankMax}`}`}>
            <i style={{ width: `${Math.min(100, Math.max(0, r.ivRank))}%` }} />
            {rankMax === null ? null : <i className="is-rule" style={{ left: `${rankMax}%` }} />}
          </i>
          <b>{r.ivRank.toFixed(0)}</b>
        </li>
      </ul>
      <Legend
        items={[
          ["pk-key is-shown", "where its volatility sits in the past year"],
          ...(rankMax === null ? [] : [["pk-key is-rule", `${rankMax}, the rule needs less`] as [string, string]]),
        ]}
      />
      <p>
        Setup: {setupWords(r).join("; ") || "not recorded"}. The options price in{" "}
        {r.ivIndex === null ? <>{NR} volatility</> : <b>{pct(r.ivIndex)}</b>} per year; over the last 30 days the share moved at{" "}
        {r.hv30 === null ? NR : <b>{pct(r.hv30)}</b>}.
      </p>
    </div>
  );
}

/* --- the card ----------------------------------------------------------------------------- */

export function DebitTrade({
  r,
  w,
  rule,
  day,
  dollars,
  account,
  rankMax,
  onWidth,
}: {
  r: DebitSpreadRow;
  w: DebitSpreadWidth;
  rule: { width: DebitSpreadWidth; fits: boolean };
  day: string;
  /** What the account may spend on one; null is unknown. */
  dollars: number | null;
  account: PlanAccount | null | undefined;
  rankMax: number | null;
  onWidth: (w: DebitSpreadWidth) => void;
}) {
  const call = r.spread === "call";
  const [gains, loses] = call ? ["above", "below"] : ["below", "above"];
  const t = w.trade;
  const bought = r.long.strike;
  const title = `${r.symbol} ${spreadName(r, w)}`;
  // Both options end worthless where the share stands now.
  const still = call ? r.spot <= bought : r.spot >= bought;
  const facts: Array<[string, string]> = [
    [`The ${bought} ${r.spread}, bought`, quote(r.long.bid, r.long.ask)],
    [`The ${w.short.strike} ${r.spread}, sold`, quote(w.short.bid, w.short.ask)],
    ["Earnings", earningsWords(r)],
    ...(call ? ([["Ex-dividend", exDividendWords(r)]] as Array<[string, string]>) : []),
    ["Price against fair value", fairWords(r)],
  ];
  return (
    <Card
      title={title}
      collapseKey="debit-trade"
      className="ss-card pk-trade"
      help={help(title, [
        ["At expiry", "One contract held to the end. Closing early adds its own fees."],
        [
          "Between the strikes",
          call
            ? "If the share ends there you can be left holding 100 shares, so close it before expiry."
            : "If the share ends there you can be left short 100 shares, so close it before expiry.",
        ],
        ["The chance", "What the sold option’s own price implies, by a standard model. It is not a forecast."],
        ["Fair value", "A model estimate from annual statements, tested with no edge. A dagger marks one the model flagged."],
        ["The order", "The console sends nothing. Copy the words and place the order yourself, at a new price."],
      ])}
      warnings={
        <>
          <span className="chip">{r.type === null ? "type not known" : (KIND[r.type] ?? r.type)}</span>
          {still ? (
            <span
              className="chip chip-warn"
              title="If the share is where it is now at expiry, both options end worthless and the whole cost is lost."
            >
              loses if it stays put
            </span>
          ) : null}
        </>
      }
    >
      <div className="pk-two">
        <Lead value={<Cash v={-costOf(w)} />} unit={t === null ? "before fees" : "what it costs"}>
          and the most it can lose, if it ends {loses} {bought}
        </Lead>
        <Lead value={<Cash v={madeOf(w)} />} unit={`if it ends ${gains} ${w.short.strike}`}>
          {t === null
            ? "this day’s list was built before the opening fee was counted"
            : t.probPast === null
              ? null
              : `the option’s price puts it there ${odds(t.probPast)}`}
        </Lead>
      </div>
      {t !== null ? (
        <SpreadPayoff
          bought={bought}
          sold={w.short.strike}
          made={t.maxProfit}
          loss={t.cost}
          breakeven={t.breakeven}
          spot={r.spot}
          expiry={r.expiry}
          day={day}
        />
      ) : null}
      <ExitPlanBox plan={w.exitPlan} account={account} atRisk={costOf(w)} expiry={r.expiry} />
      <Widths r={r} w={w} rule={rule} dollars={dollars} onWidth={onWidth} />
      <WhyListed r={r} rankMax={rankMax} />
      {t !== null ? (
        <Rows
          rows={[
            { label: `Entry, 1 ${r.spread} spread at ${price(w.debit)} db`, value: <Cash v={-w.maxLoss} /> },
            { label: "Opening fees, estimated", value: <Cash v={-t.feeOpen} /> },
            { label: "Most it can lose", value: <Cash v={-t.cost} />, total: true },
            { label: "Most it can make", value: <Cash v={t.maxProfit} /> },
            { label: "Breaks even at", value: fmtGrouped(t.breakeven) },
            { label: `The share must ${call ? "rise" : "fall"}`, value: `${(t.move * 100).toFixed(1)}% by ${shortDay(r.expiry)}` },
          ]}
        />
      ) : null}
      <dl className="pk-facts">
        {facts.map(([name, words]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{words}</dd>
          </div>
        ))}
      </dl>
      <CopyOrder key={w.short.strike} text={spreadOrder(r, w)} note={exitNote(w.exitPlan)} />
      <Foot>
        <Link className="pf-more" to={chartHref(r.symbol, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}
