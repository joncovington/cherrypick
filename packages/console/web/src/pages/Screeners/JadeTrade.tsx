/**
 * The jade lizard picked on the list: what one contract makes or loses at expiry, its two forms, its money, what
 * is known about the name, and the order in words. Every dollar is `income-lists`' own; which form the account
 * takes is manage's. It sends nothing: Copy copies the order without a price.
 */
import { Link } from "react-router-dom";
import type { JadeLizardForm, JadeLizardRow, JadeLizardTerms } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { fmtGrouped } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { Legend, Rows, help, shortDay, whole } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { CopyOrder, KIND, earningsWords, fairWords, odds, priceTicks } from "./IncomeTrade";
import { crossed } from "./TimeTrade";
import { aboveOf, creditOf, holdOf, losesAbove, lossOf, nameOf } from "./jadeRows";

export const FORM = { classic: "cash-secured", defined: "put spread" } as const;
export const cents = (v: number) => `$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
/** Under this much kept above the calls, dollars, a slightly worse fill or the assignment fees take it. */
export const THIN_ABOVE = 10;
const perShare = (v: number) => v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
export const dollars = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;

/** "49/45P 60/61C": in each pair the first strike is sold, the second bought. */
export const lizardStrikes = (r: JadeLizardRow, f: JadeLizardForm) =>
  `${r.shortPut.strike}${f.putLong === null ? "" : `/${f.putLong}`}P ${f.callShort}/${f.callLong}C`;

/** The order in words, with no price in it: the one on the page is hours old. */
export const lizardOrder = (r: JadeLizardRow, f: JadeLizardForm) =>
  `Sell 1 ${r.symbol} ${shortDay(r.expiry)} ${r.shortPut.strike}${f.putLong === null ? " put" : `/${f.putLong} put spread`} and ${f.callShort}/${f.callLong} call spread to open, as one order`;

/* --- the payoff --------------------------------------------------------------------------- */

/** Profit or loss at expiry by share price, through the builder's own points and flat past the outer ones. A
 *  cash-secured put has no floor, so its line is cut at the lowest price the builder read. */
function Payoff({ r, f, t, day }: { r: JadeLizardRow; f: JadeLizardForm; t: JadeLizardTerms; day: string }) {
  const first = t.points[0]!;
  const last = t.points[t.points.length - 1]!;
  const pad = 0.1 * (last[0] - first[0]);
  const lo = f.putLong === null ? Math.min(first[0], r.spot) : Math.min(first[0], r.spot) - pad;
  const hi = Math.max(last[0], r.spot) + pad;
  const line: Array<[number, number]> = [...(lo < first[0] ? [[lo, first[1]] as [number, number]] : []), ...t.points, [hi, last[1]]];
  const values = [0, ...line.map((p) => p[1])];
  const best = Math.max(...values);
  const least = Math.min(...values);
  const top = best + 0.12 * (best - least);
  const bottom = least - 0.08 * (best - least);
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((top - v) / (top - bottom)) * 100;
  const path = (points: Array<[number, number]>) => points.map(([a, b]) => `${x(a).toFixed(2)},${y(b).toFixed(2)}`).join(" ");
  const full = crossed(line);
  const area = (side: (v: number) => number) => path([[lo, 0], ...full.map(([a, b]) => [a, side(b)] as [number, number]), [hi, 0]]);
  const zero = y(0);
  const put = x(r.shortPut.strike);
  const call = x(f.callShort);
  const close = call - put < 24;
  const edge = (at: number) => (at > 88 ? "is-left" : at < 12 ? "is-right" : "");
  const marks = [
    { key: "strike", at: put, value: `${r.shortPut.strike}`, words: "put you sell", lean: close ? "is-left" : edge(put) },
    { key: "strike", at: call, value: `${f.callShort}`, words: "call you sell", lean: close ? "is-right" : edge(call) },
    { key: "spot", at: x(r.spot), value: fmtGrouped(r.spot), words: `share price, ${shortDay(day)}`, lean: edge(x(r.spot)) },
  ];
  const bought = [...(f.putLong === null ? [] : [f.putLong]), f.callLong];
  return (
    <>
      <div
        className="pk-pay is-spread"
        role="img"
        aria-label={`At expiry: ${whole(t.netCredit)} from ${r.shortPut.strike} to ${f.callShort}, ${whole(t.keptAbove)} above ${f.callLong}, zero at ${t.breakeven.toFixed(2)}, ${whole(first[1])} at ${first[0]}`}
      >
        <div className="pk-pay-y">
          <span style={{ top: `${y(best)}%` }}>{whole(best)}</span>
          {zero - y(best) > 9 ? <span style={{ top: `${zero}%` }}>$0</span> : null}
          <span style={{ top: `${y(least)}%` }}>{whole(least)}</span>
        </div>
        <div className="pk-pay-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <polygon className="is-gain" points={area((v) => Math.max(v, 0))} />
            <polygon className="is-loss" points={area((v) => Math.min(v, 0))} />
            <line className="is-zero" x1="0" x2="100" y1={zero} y2={zero} />
            <polyline className="is-line" points={path(line)} />
          </svg>
          {bought.map((k) => (
            <span key={`bought-${k}`} className="pk-mark is-bought" style={{ left: `${x(k)}%` }} title={`${k}, you buy`} />
          ))}
          {marks.map((m) => (
            <span key={m.words} className={`pk-mark is-${m.key} ${m.lean}`} style={{ left: `${m.at}%` }}>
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
          ["pk-key is-gain", "you keep money"],
          ["pk-key is-loss", "you lose money"],
          ["pk-key is-bought", "options you buy"],
          ["pk-key is-none", `share price on ${shortDay(r.expiry)}`],
        ]}
      />
    </>
  );
}

/* --- the two forms ------------------------------------------------------------------------ */

function Forms({ r, picked, onForm }: { r: JadeLizardRow; picked: JadeLizardForm; onForm: (f: JadeLizardForm) => void }) {
  if (r.defined === null) return null;
  const chip = (f: JadeLizardForm) => {
    if (r.accountForm === null) return null;
    if (nameOf(f) === r.accountForm)
      return (
        <span className="chip chip-ok" title="The form the account takes.">
          your account
        </span>
      );
    return f.putLong === null ? (
      <span className="chip chip-warn" title="What it takes to secure the put. The account takes the put spread instead.">
        needs {dollars(holdOf(r, f))}
      </span>
    ) : (
      <span className="chip" title={`It uses ${dollars(holdOf(r, f))} of buying power.`}>
        holds less
      </span>
    );
  };
  return (
    <div className="pk-widths">
      <h4>
        Two ways to trade it
        <CardHelpButton
          cardTitle="the two forms"
          help={help("The two forms", [
            ["Pick one", "The figures and the graph follow it. The list keeps the form the account takes."],
            ["Put spread", "Buys a lower put, so the loss stops there. It uses little buying power."],
            ["Cash-secured", "No lower put: you hold the cash to buy 100 shares, and can lose most of it."],
          ])}
        />
      </h4>
      <div className="pk-width is-forms pk-width-head" aria-hidden="true">
        <span>Form</span>
        <span>Credit</span>
        <span>Can lose</span>
        <span className="pk-kept">Kept above</span>
      </div>
      <ul>
        {[r.defined, r.classic].map((f) => {
          const on = f === picked;
          const name = FORM[nameOf(f)];
          return (
            <li key={name} className={on ? "is-on" : undefined}>
              <button
                type="button"
                className="pk-width is-forms"
                aria-pressed={on}
                aria-label={`${r.symbol} ${name}`}
                onClick={() => onForm(f)}
              >
                <span>{name[0]!.toUpperCase() + name.slice(1)}</span>
                <span>
                  <Cash v={creditOf(f)} />
                </span>
                <span>
                  <Cash v={-lossOf(f)} />
                </span>
                <span className="pk-kept">
                  <Cash v={aboveOf(f)} />
                </span>
              </button>
              <span className="pk-width-chips">{chip(f)}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/* --- the card ----------------------------------------------------------------------------- */

export function JadeTrade({
  r,
  f,
  day,
  fits,
  basis,
  onForm,
}: {
  r: JadeLizardRow;
  f: JadeLizardForm;
  day: string;
  /** False when the form the account takes is not on the list, or needs more than the account has free. */
  fits: boolean;
  basis: string | null;
  onForm: (f: JadeLizardForm) => void;
}) {
  const t = f.trade;
  const put = r.shortPut.strike;
  const title = `${r.symbol} jade lizard, ${FORM[nameOf(f)]}`;
  const quote = (bid: number | null, ask: number | null) =>
    `${bid === null ? "no" : fmtGrouped(bid)} bid, ${ask === null ? "no" : fmtGrouped(ask)} ask`;
  const call = f.legs.find((l) => l.right === "C" && l.qty < 0);
  const facts: Array<[string, string]> = [
    ["Earnings", earningsWords(r)],
    [
      `Chance it ends under ${put}`,
      r.shortPut.probPast === null ? "not recorded" : `${odds(r.shortPut.probPast)}, from the option’s price`,
    ],
    [`The ${put} put, sold`, quote(r.shortPut.bid, r.shortPut.ask)],
    [`The ${f.callShort} call, sold`, call === undefined ? "not recorded" : quote(call.bid, call.ask)],
    ["Volatility priced in", r.shortPut.iv === null ? "not recorded" : `${(r.shortPut.iv * 100).toFixed(0)}% per year`],
    ["Price against fair value", fairWords(r)],
    ...((r.defined === null ? [["As a put spread", "not on the list: no lower put met its rules"]] : []) as Array<[string, string]>),
  ];
  const above = aboveOf(f);
  return (
    <Card
      title={title}
      collapseKey="jade-trade"
      className="ss-card pk-trade"
      help={help(title, [
        ["At expiry", "One contract held to the end. Closing early or being assigned adds its own fees."],
        [
          "Above the calls",
          "If the share ends over both calls, one is assigned and the other exercised. The broker charges for each, and that is not counted here.",
        ],
        [
          "Between two strikes",
          "If the share ends between a strike you sell and the one you buy you can be left holding or short 100 shares, so close it before expiry.",
        ],
        ["The chance", "What the sold put’s own price implies, by a standard model. It is not a forecast."],
        ["Fair value", "A model estimate from annual statements, tested with no edge. A dagger marks one the model flagged."],
        ["The order", "The console sends nothing. Copy the words and place the order yourself, at a new price."],
      ])}
      warnings={
        <>
          <span className="chip">{r.type === null ? "type not known" : (KIND[r.type] ?? r.type)}</span>
          {!fits ? (
            <span
              className="chip chip-warn"
              title="The form the account takes is not on the list, or uses more buying power than it has free."
            >
              does not fit
            </span>
          ) : null}
          {t === null ? null : losesAbove(f) ? (
            <span className="chip chip-warn" title="After its opening fee it loses money if the share ends over both calls.">
              loses above
            </span>
          ) : above < THIN_ABOVE ? null : (
            <span
              className="chip chip-ok"
              title="After its opening fee it does not lose money if the share ends over both calls. Fees for being assigned are not counted."
            >
              no loss above
            </span>
          )}
        </>
      }
    >
      <div className="pk-two">
        <Lead value={<Cash v={creditOf(f)} />} unit={t === null ? "before fees" : "at best"}>
          {t === null
            ? "this day’s list was built before the opening fee was counted"
            : above < 0
              ? `between ${put} and ${f.callShort}; above ${f.callLong} you lose ${cents(above)}`
              : `between ${put} and ${f.callShort}; above ${f.callLong} you still keep ${cents(above)}`}
        </Lead>
        <Lead value={<Cash v={-lossOf(f)} />} unit="at most">
          {f.putLong === null ? "lost if the share goes to zero" : `lost if it ends below ${f.putLong}`}
        </Lead>
      </div>
      {t !== null ? <Payoff r={r} f={f} t={t} day={day} /> : null}
      <Forms r={r} picked={f} onForm={onForm} />
      {t !== null ? (
        <Rows
          rows={[
            { label: `Entry, 1 jade lizard at ${perShare(f.credit)} cr`, value: <Cash v={f.grossCredit} /> },
            { label: "Opening fees, estimated", value: <Cash v={-t.feeOpen} /> },
            { label: "Credit after fees", value: <Cash v={t.netCredit} />, total: true },
            { label: "Most it can lose", value: <Cash v={-t.maxLoss} /> },
            { label: `${t.keptAbove < 0 ? "Lost" : "Kept"} if it ends above ${f.callLong}`, value: <Cash v={t.keptAbove} /> },
            {
              label: f.putLong === null && (basis ?? "").includes("margin") ? "Cash that secures it" : "Buying power it uses",
              value: cents(t.hold),
            },
            {
              label: "Breaks even at",
              value: `${fmtGrouped(t.breakeven)}${t.breakevenHigh === null ? ", nothing above" : ` and ${fmtGrouped(t.breakevenHigh)}`}`,
            },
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
      <CopyOrder key={nameOf(f)} text={lizardOrder(r, f)} />
      <Foot>
        <Link className="pf-more" to={chartHref(r.symbol, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}
