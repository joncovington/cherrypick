/**
 * The credit spread picked on the list: what one contract makes or loses at expiry, the other widths the
 * builder priced, its money, what is known about the setup, and the order in words. Every dollar is
 * `income-lists`' own. It sends nothing: Copy copies the order without a price.
 */
import { Link } from "react-router-dom";
import type { CreditSpreadPrice, CreditSpreadRow, PlanAccount } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { fmtGrouped, plural } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { Legend, NR, Rows, help, shortDay, whole } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { ExitPlanBox, exitNote } from "./ExitPlanBox";
import { CopyOrder, KIND, earningsWords, exDividendWords, fairWords, odds, priceTicks } from "./IncomeTrade";
import { creditOf, lossOf, widthsOf, type Source } from "./creditRows";

const right = (r: CreditSpreadRow) => (r.spread === "put" ? "P" : "C");
/** "53/48P": the strike sold, then the one bought. */
export const strikes = (r: CreditSpreadRow, p: CreditSpreadPrice | null) => `${r.short.strike}${p === null ? "" : `/${p.long}`}${right(r)}`;
export const spreadName = (r: CreditSpreadRow, p: CreditSpreadPrice) => `${r.short.strike}/${p.long} ${r.spread} spread`;
/** The order in words, with no price in it: the one on the page is hours old. */
export const spreadOrder = (r: CreditSpreadRow, p: CreditSpreadPrice) =>
  `Sell 1 ${r.symbol} ${shortDay(r.expiry)} ${spreadName(r, p)} to open`;

const SETUP: Record<string, string> = {
  trend: "trend up",
  pullback: "pullback",
  reversion: "mean reversion",
  breakout: "breakout",
  "trend-short": "trend down",
  "pullback-short": "pullback, down",
  "reversion-short": "mean reversion, down",
  "breakout-short": "breakdown",
};

/** Each setup behind the row and the close it entered on: "pullback, 2 sessions ago". */
export const setupWords = (r: Pick<CreditSpreadRow, "signals">): string[] =>
  r.signals.map((s) => `${SETUP[s.setup] ?? s.setup}, ${s.ago === 0 ? "last close" : `${plural(s.ago, "session")} ago`}`);

/** To a tenth: a whole percent would show one just short of the rule's 30% as reaching it. */
export const sharePct = (p: CreditSpreadPrice) => (p.creditWidth === null ? null : `${(p.creditWidth * 100).toFixed(1)}%`);

/* --- the payoff --------------------------------------------------------------------------- */

/** Profit or loss at expiry by share price for a spread sold or bought, through the builder's own points: the
 *  most it loses at the strike bought, breakeven, and the most it makes at the strike sold, flat beyond both. */
export function SpreadPayoff({
  bought,
  sold,
  made,
  loss,
  breakeven,
  spot,
  expiry,
  day,
}: {
  bought: number;
  sold: number;
  made: number;
  /** As a size: +. */
  loss: number;
  breakeven: number;
  spot: number;
  expiry: string;
  day: string;
}) {
  // It makes its most past the strike sold, away from the one bought.
  const above = sold > bought;
  const pad = 0.45 * Math.abs(sold - bought);
  const lo = Math.min(bought, sold, spot) - pad;
  const hi = Math.max(bought, sold, spot) + pad;
  const range = Math.max(made, 0) + loss;
  const top = Math.max(made, 0) + 0.12 * range;
  const bottom = -loss - 0.12 * range;
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((top - v) / (top - bottom)) * 100;
  const [near, far] = above ? [100, 0] : [0, 100];
  const zero = y(0);
  const kept = y(made);
  const lost = y(-loss);
  const gain = made > 0;
  const be = x(breakeven);
  const marks = [
    { key: "strike", at: x(bought), value: `${bought}`, words: "you buy" },
    { key: "strike", at: x(sold), value: `${sold}`, words: "you sell" },
    { key: "spot", at: x(spot), value: fmtGrouped(spot), words: `on ${shortDay(day)}` },
  ];
  // The two strikes can stand too near for their labels: each leans away from the other.
  const close = Math.abs(marks[0]!.at - marks[1]!.at) < 20;
  const lean = (at: number, other: number) => (close ? (at < other ? "is-left" : "is-right") : "");
  return (
    <>
      <div
        className="pk-pay is-spread"
        role="img"
        aria-label={`At expiry: ${whole(made)} at ${sold} or ${above ? "above" : "below"}, ${gain ? `zero at ${breakeven.toFixed(2)}, ` : ""}${whole(-loss)} at ${bought} or ${above ? "below" : "above"}`}
      >
        <div className="pk-pay-y">
          <span style={{ top: `${kept}%` }}>{whole(made)}</span>
          {Math.abs(zero - kept) > 9 ? <span style={{ top: `${zero}%` }}>$0</span> : null}
          <span style={{ top: `${lost}%` }}>{whole(-loss)}</span>
        </div>
        <div className="pk-pay-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {gain ? <polygon className="is-gain" points={`${be},${zero} ${x(sold)},${kept} ${near},${kept} ${near},${zero}`} /> : null}
            <polygon
              className="is-loss"
              points={
                gain
                  ? `${be},${zero} ${x(bought)},${lost} ${far},${lost} ${far},${zero}`
                  : `${near},${zero} ${near},${kept} ${x(sold)},${kept} ${x(bought)},${lost} ${far},${lost} ${far},${zero}`
              }
            />
            <line className="is-zero" x1="0" x2="100" y1={zero} y2={zero} />
            <polyline className="is-line" points={`${far},${lost} ${x(bought)},${lost} ${x(sold)},${kept} ${near},${kept}`} />
          </svg>
          {marks.map((m, i) => (
            <span
              key={m.words}
              className={`pk-mark is-${m.key} ${i < 2 ? lean(m.at, marks[1 - i]!.at) : m.at > 85 ? "is-left" : m.at < 15 ? "is-right" : ""}`}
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
          ["pk-key is-none", `share price on ${shortDay(expiry)}`],
        ]}
      />
    </>
  );
}

/* --- the widths --------------------------------------------------------------------------- */

function Widths({
  r,
  p,
  limit,
  share,
  onWidth,
}: {
  r: CreditSpreadRow;
  p: CreditSpreadPrice;
  limit: number | null;
  share: string;
  onWidth: (p: CreditSpreadPrice) => void;
}) {
  const all = widthsOf(r);
  if (all.length < 2) return null;
  return (
    <div className="pk-widths">
      <h4>
        Other widths
        <CardHelpButton
          cardTitle="other widths"
          help={help("Other widths", [
            ["Pick one", "The figures and the graph follow it. The list keeps the rule’s own."],
            ["Share", `The credit against the width, before fees. The rule wants ${share}.`],
            ["Which widths", "1, 2, 3 and 5 strikes, a quarter, a half and three quarters of the expected move, and the rule’s own."],
          ])}
        />
      </h4>
      <div className="pk-width pk-width-head" aria-hidden="true">
        <span>Width</span>
        <span>You buy</span>
        <span>Credit</span>
        <span>Can lose</span>
        <span>Share</span>
      </div>
      <ul>
        {all.map((w) => {
          const on = w.long === p.long;
          const rule = w.long === r.pick?.long;
          const over = limit !== null && lossOf(w) > limit;
          return (
            <li key={w.long} className={on ? "is-on" : undefined}>
              <button
                type="button"
                className="pk-width"
                aria-pressed={on}
                aria-label={`${r.symbol} ${spreadName(r, w)}`}
                onClick={() => onWidth(w)}
              >
                <span>${w.width}</span>
                <span>
                  {w.long}
                  {right(r)}
                </span>
                <span>
                  <Cash v={creditOf(w)} />
                </span>
                <span>
                  <Cash v={-lossOf(w)} />
                </span>
                <span>{sharePct(w) ?? NR}</span>
              </button>
              <span className="pk-width-chips">
                {rule ? (
                  <span className="chip chip-ok" title="The one the rule on this page picks.">
                    rule’s pick
                  </span>
                ) : null}
                {over ? (
                  <span className="chip chip-warn" title={`One contract can lose more than your $${limit!.toLocaleString("en-US")} limit.`}>
                    over limit
                  </span>
                ) : null}
                {w.passes === false ? (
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

/* --- the card ----------------------------------------------------------------------------- */

export function CreditTrade({
  r,
  p,
  source,
  day,
  limit,
  account,
  share,
  onWidth,
}: {
  r: CreditSpreadRow;
  p: CreditSpreadPrice | null;
  /** How the list chose it; null for a width picked by hand. */
  source: Source | null;
  day: string;
  limit: number | null;
  account: PlanAccount | null | undefined;
  /** The rule's band in words, "30–40%". */
  share: string;
  onWidth: (p: CreditSpreadPrice) => void;
}) {
  const put = r.spread === "put";
  const sold = r.short.strike;
  const t = p?.trade ?? null;
  const title = p === null ? `${r.symbol} ${strikes(r, null)}` : `${r.symbol} ${spreadName(r, p)}`;
  const facts: Array<[string, string]> = [
    ["Why it is listed", setupWords(r).join("; ") || "setup not recorded"],
    ["Earnings", earningsWords(r)],
    ...(put ? [] : ([["Ex-dividend", exDividendWords(r)]] as Array<[string, string]>)),
    [
      `The ${sold} ${r.spread}`,
      `${r.short.bid === null ? "no" : fmtGrouped(r.short.bid)} bid, ${r.short.ask === null ? "no" : fmtGrouped(r.short.ask)} ask`,
    ],
    ["Its delta", Math.abs(r.short.delta).toFixed(2)],
    ["Volatility priced in", `${(r.short.iv * 100).toFixed(0)}% per year`],
    ["Price against fair value", fairWords(r)],
  ];
  const over = p !== null && limit !== null && lossOf(p) > limit;
  return (
    <Card
      title={title}
      collapseKey="credit-trade"
      className="ss-card pk-trade"
      help={help(title, [
        ["At expiry", "One contract held to the end. Closing early adds its own fees."],
        [
          "Between the strikes",
          put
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
          {source === "nearest" && p !== null ? (
            <span className="chip chip-warn" title={`No width pays ${share} of itself; this one comes closest.`}>
              no {share} width
            </span>
          ) : null}
          {p !== null && limit !== null ? (
            <span
              className={`chip ${over ? "chip-warn" : "chip-ok"}`}
              title={over ? "One contract can lose more than your limit." : "The most one contract can lose is within your limit."}
            >
              {over ? "over" : "within"} ${limit.toLocaleString("en-US")}
            </span>
          ) : null}
        </>
      }
    >
      {p === null ? (
        <Lead value="No spread" unit="could be priced">
          the afternoon reading had no strike to buy against the {sold}
        </Lead>
      ) : (
        <>
          <div className="pk-two">
            <Lead value={<Cash v={creditOf(p)} />} unit={t === null ? "before fees" : `if it ends ${put ? "above" : "below"} ${sold}`}>
              {t === null
                ? "this day’s list was built before the opening fee was counted"
                : r.short.probPast === null
                  ? null
                  : `the option’s price puts it ${put ? "below" : "above"} ${sold} ${odds(r.short.probPast)}`}
            </Lead>
            <Lead value={<Cash v={-lossOf(p)} />} unit={`if it ends ${put ? "below" : "above"} ${p.long}`}>
              the most one contract can lose
            </Lead>
          </div>
          {t !== null ? (
            <SpreadPayoff
              bought={p.long}
              sold={sold}
              made={t.netCredit}
              loss={t.maxLoss}
              breakeven={t.breakeven}
              spot={r.spot}
              expiry={r.expiry}
              day={day}
            />
          ) : null}
          <ExitPlanBox plan={p.exitPlan} account={account} atRisk={lossOf(p)} expiry={r.expiry} />
          <Widths r={r} p={p} limit={limit} share={share} onWidth={onWidth} />
          {t !== null ? (
            <Rows
              rows={[
                {
                  label: `Entry, 1 ${r.spread} spread at ${Math.abs(p.credit)} ${p.credit < 0 ? "db" : "cr"}`,
                  value: <Cash v={p.grossCredit} />,
                },
                { label: "Opening fees, estimated", value: <Cash v={-t.feeOpen} /> },
                { label: "Credit after fees", value: <Cash v={t.netCredit} />, total: true },
                { label: "Most it can lose", value: <Cash v={-t.maxLoss} /> },
                {
                  label: "Risked for each $1 of credit",
                  value: t.riskPerCredit === null ? <span className="muted">no credit left</span> : `$${t.riskPerCredit.toFixed(2)}`,
                },
                {
                  label: "Buying power it uses",
                  value: `$${t.margin.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
                },
                {
                  label: "Breaks even at",
                  value: t.netCredit > 0 ? fmtGrouped(t.breakeven) : <span className="muted">never, the fee takes the credit</span>,
                },
              ]}
            />
          ) : null}
        </>
      )}
      <dl className="pk-facts">
        {facts.map(([name, words]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{words}</dd>
          </div>
        ))}
      </dl>
      {p !== null ? <CopyOrder key={p.long} text={spreadOrder(r, p)} note={exitNote(p.exitPlan)} /> : null}
      <Foot>
        <Link className="pf-more" to={chartHref(r.symbol, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}
