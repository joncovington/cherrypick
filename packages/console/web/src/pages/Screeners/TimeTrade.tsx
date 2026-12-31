/**
 * The time spread picked on the list: what one is modelled to make or lose on the day its short expires, every
 * spread the scan built on the name, the two volatilities that listed it, its money, the levels to manage it by, and
 * the order in words. Every dollar is the scan's. It sends nothing: Copy copies the order without a price.
 */
import { Link } from "react-router-dom";
import type { TimeSpreadStructure, TimeSpreadTerm, TimeSpreadTrade } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { fmtGrouped, plural } from "../../lib/format";
import type { TimeSpreadView } from "../../lib/timeSpreadView";
import { chartHref } from "../Chart/chartRoute";
import { Legend, NR, Rows, help, shortDay, whole, type Row } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Cash, Foot } from "../Meic/SummarySlide";
import { CopyOrder, priceTicks } from "./IncomeTrade";
import { flatOf, lossOf, spreadId, strikesOf, tooBig } from "./timeRows";

const money = (v: number) => `$${v.toLocaleString("en-US")}`;

/** "53 put calendar", "59/50 call diagonal". */
export const timeSpreadName = (s: TimeSpreadStructure) => `${strikesOf(s).replace(/[CP]$/, "")} ${s.kind}`;

/** The order in words, with no price in it: the one on the page is hours old. */
export function timeOrder(s: TimeSpreadStructure): string {
  const [sold, bought] = [s.shortLeg?.strike, s.longLeg?.strike];
  const legs =
    sold === bought ? `${shortDay(s.front)} / ${shortDay(s.back)} ${sold}` : `${shortDay(s.front)} ${sold} / ${shortDay(s.back)} ${bought}`;
  return `Buy 1 ${s.underlying} ${legs} ${s.kind} to open`;
}

/** The cap that stops a spread, in words; one this page does not know shows as manage wrote it. */
export function capWords(binding: string | null): string {
  if (binding === null) return "the account’s own limits";
  if (binding === "per-trade risk") return "it risks more than the account allows on one trade";
  if (binding === "delta band") return "it moves the account too far one way";
  if (binding.startsWith("buying power")) return "it would use too much of the account’s buying power";
  if (binding === "no net liq") return "the account’s value was not known";
  return binding;
}

/** Where the share has to be: a side the trade does not lose on is left out. */
export function between(b: [number | null, number | null] | null): string | null {
  if (b === null) return null;
  const [lo, hi] = b;
  if (lo !== null && hi !== null) return `${fmtGrouped(lo)} and ${fmtGrouped(hi)}`;
  return lo !== null ? `above ${fmtGrouped(lo)}` : hi !== null ? `below ${fmtGrouped(hi)}` : "any price modelled";
}

/** The name's next report against the trade. The scan drops a name known to report before the back expiry. */
export function reportWords(s: TimeSpreadStructure, term: TimeSpreadTerm | null): string {
  if (s.earningsDate !== null && s.earningsDate > s.front) return `after both expiries, ${shortDay(s.earningsDate)}`;
  if (term?.fund) return "none, a fund";
  return s.earningsDate !== null ? `last one ${shortDay(s.earningsDate)}, next not posted` : "date not posted";
}
export const reportUnknown = (s: TimeSpreadStructure, term: TimeSpreadTerm | null) =>
  !term?.fund && (s.earningsDate === null || s.earningsDate <= s.front);

/* --- the payoff --------------------------------------------------------------------------- */

/** A line through [price, value] with its zero crossings put in, so the two shaded sides meet on the zero line. */
export function crossed(points: Array<[number, number]>): Array<[number, number]> {
  return points.flatMap((p, i) => {
    const next = points[i + 1];
    if (next === undefined || p[1] === 0 || next[1] === 0 || p[1] < 0 === next[1] < 0) return [p];
    return [p, [p[0] + ((next[0] - p[0]) * -p[1]) / (next[1] - p[1]), 0] as [number, number]];
  });
}

function Payoff({ s, t, day }: { s: TimeSpreadStructure; t: TimeSpreadTrade; day: string }) {
  const lo = t.curve[0]![0];
  const hi = t.curve[t.curve.length - 1]![0];
  const line = t.curve.map(([price, v]) => [price, v] as [number, number]);
  const lower = t.curve.map(([price, , v]) => [price, v] as [number, number]);
  const least = Math.min(...line.map((p) => p[1]));
  const values = [0, ...line.map((p) => p[1]), ...lower.map((p) => p[1])];
  const pad = 0.1 * (Math.max(...values) - Math.min(...values));
  const top = Math.max(...values) + pad;
  const bottom = Math.min(...values) - pad;
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const y = (v: number) => ((top - v) / (top - bottom)) * 100;
  const path = (points: Array<[number, number]>) => points.map(([a, b]) => `${x(a).toFixed(2)},${y(b).toFixed(2)}`).join(" ");
  const full = crossed(line);
  const area = (side: (v: number) => number) => path([[lo, 0], ...full.map(([a, b]) => [a, side(b)] as [number, number]), [hi, 0]]);
  const [sold, bought] = [s.shortLeg?.strike ?? null, s.longLeg?.strike ?? null];
  const strikes =
    sold === null || bought === null
      ? []
      : sold === bought
        ? [{ key: "strike", at: x(sold), value: `${sold}`, words: "strike" }]
        : [
            { key: "strike", at: x(sold), value: `${sold}`, words: "you sell" },
            { key: "strike", at: x(bought), value: `${bought}`, words: "you buy" },
          ];
  const close = strikes.length === 2 && Math.abs(strikes[0]!.at - strikes[1]!.at) < 20;
  const marks = [
    ...strikes,
    ...(s.spot === null ? [] : [{ key: "spot", at: x(s.spot), value: fmtGrouped(s.spot), words: `on ${shortDay(day)}` }]),
  ];
  const lean = (i: number) => {
    if (marks[i]!.key === "strike" && close) return strikes[i]!.at < strikes[1 - i]!.at ? "is-left" : "is-right";
    return marks[i]!.at > 85 ? "is-left" : marks[i]!.at < 15 ? "is-right" : "";
  };
  const points = Math.round(t.volDrop * 100);
  const zero = y(0);
  const far = (v: number) => Math.abs(y(v) - zero) > 9;
  return (
    <>
      <div
        className="pk-pay is-spread"
        role="img"
        aria-label={`Modelled for ${shortDay(s.front)}: best ${whole(t.best)} at ${fmtGrouped(t.bestAt)}, ${whole(least)} at the worst price drawn, from ${fmtGrouped(lo)} to ${fmtGrouped(hi)}`}
      >
        <div className="pk-pay-y">
          {far(t.best) ? <span style={{ top: `${y(t.best)}%` }}>{whole(t.best)}</span> : null}
          <span style={{ top: `${zero}%` }}>$0</span>
          {far(least) ? <span style={{ top: `${y(least)}%` }}>{whole(least)}</span> : null}
        </div>
        <div className="pk-pay-plot">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {t.best > 0 ? <polygon className="is-gain" points={area((v) => Math.max(v, 0))} /> : null}
            {least < 0 ? <polygon className="is-loss" points={area((v) => Math.min(v, 0))} /> : null}
            <line className="is-zero" x1="0" x2="100" y1={zero} y2={zero} />
            <polyline className="is-lower" points={path(lower)} />
            <polyline className="is-line" points={path(line)} />
          </svg>
          {marks.map((m, i) => (
            <span key={m.words} className={`pk-mark is-${m.key} ${lean(i)}`} style={{ left: `${m.at}%` }}>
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
          ["pk-key is-lower", `if volatility falls ${points} points`],
          ["pk-key is-none", `share price on ${shortDay(s.front)}`],
        ]}
      />
    </>
  );
}

/* --- the name's other spreads, and why it is listed ---------------------------------------- */

function Spreads({
  all,
  picked,
  limit,
  onSpread,
}: {
  all: TimeSpreadView[];
  picked: TimeSpreadView;
  limit: number | null;
  onSpread: (v: TimeSpreadView) => void;
}) {
  if (all.length < 2) return null;
  return (
    <div className="pk-widths">
      <h4>
        All spreads on {picked.s.underlying}
        <CardHelpButton
          cardTitle="the spreads"
          help={help("The spreads", [
            ["Pick one", "The figures and the graph follow it. The list keeps the cheapest."],
            ["Calendar", "One strike: sell it for the first expiry, buy it for the second."],
            ["Diagonal", "Two strikes: the first is sold for the first expiry, the second bought for the later one."],
            ["Stays put", "The estimate for the day the first option expires, with the share where it was."],
          ])}
        />
      </h4>
      <div className="pk-width is-time pk-width-head" aria-hidden="true">
        <span>Strike</span>
        <span>Kind</span>
        <span>Stays put</span>
        <span>Can lose</span>
      </div>
      <ul>
        {all.map((v) => {
          const on = v === picked;
          const loss = lossOf(v.s);
          const flat = flatOf(v.s);
          return (
            <li key={spreadId(v.s)} className={on ? "is-on" : undefined}>
              <button
                type="button"
                className="pk-width is-time"
                aria-pressed={on}
                aria-label={`${v.s.underlying} ${timeSpreadName(v.s)}`}
                onClick={() => onSpread(v)}
              >
                <span>{strikesOf(v.s)}</span>
                <span>{v.s.kind}</span>
                <span>{flat === null ? NR : <Cash v={flat} />}</span>
                <span>{loss === null ? NR : <Cash v={-loss} />}</span>
              </button>
              <span className="pk-width-chips">
                {limit !== null && loss !== null && loss > limit ? (
                  <span className="chip chip-warn" title={`One spread can lose more than your ${money(limit)} limit.`}>
                    over limit
                  </span>
                ) : null}
                {tooBig(v) ? (
                  <span className="chip chip-warn" title={`Too big for the account: ${capWords(v.binding)}.`}>
                    too big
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

function WhyListed({ s, term, minRatio }: { s: TimeSpreadStructure; term: TimeSpreadTerm | null; minRatio: number | null }) {
  const [front, back] = [term?.front?.iv ?? null, term?.back?.iv ?? null];
  if (front === null || back === null || s.ratio === null) return null;
  const most = Math.max(front, back);
  const bar = (cls: string, words: string, iv: number) => (
    <li className={cls}>
      <span>{words}</span>
      <i>
        <i style={{ width: `${(iv / most) * 100}%` }} />
      </i>
      <b>{(iv * 100).toFixed(0)}%</b>
    </li>
  );
  return (
    <div className="pk-iv">
      <h4>Why it is listed</h4>
      <ul>
        {bar("is-front", `To ${shortDay(s.front)}, you sell`, front)}
        {bar("is-back", `To ${shortDay(s.back)}, you buy`, back)}
      </ul>
      <p>
        Volatility priced in, per year. The front week is <b>{s.ratio.toFixed(2)}</b> times the back month
        {minRatio === null ? "." : `; the rule wants ${minRatio}.`}
      </p>
    </div>
  );
}

/* --- the card ----------------------------------------------------------------------------- */

export function TimeTrade({
  v,
  all,
  term,
  day,
  limit,
  minRatio,
  onSpread,
}: {
  v: TimeSpreadView;
  /** Every spread on the name. */
  all: TimeSpreadView[];
  term: TimeSpreadTerm | null;
  day: string;
  limit: number | null;
  minRatio: number | null;
  onSpread: (v: TimeSpreadView) => void;
}) {
  const { s } = v;
  const t = s.trade ?? null;
  const loss = lossOf(s);
  const flat = flatOf(s);
  const title = `${s.underlying} ${timeSpreadName(s)}`;
  const first = shortDay(s.front);
  const cr = (n: number | null) => (n === null ? NR : `${n.toFixed(2)} cr`);
  const quote = (q: [number | null, number | null] | undefined) =>
    `${q?.[0] == null ? "no" : fmtGrouped(q[0])} bid, ${q?.[1] == null ? "no" : fmtGrouped(q[1])} ask`;
  const shares = s.netDelta === null ? null : Math.round(s.netDelta);
  const facts: Array<[string, string]> = [
    ["Earnings", reportWords(s, term)],
    ["IV rank", s.ivRank === null ? "not recorded" : `${(s.ivRank * 100).toFixed(0)}%`],
    [`The ${first} option, sold`, quote(s.entryQuotes?.[1])],
    [`The ${shortDay(s.back)} option, bought`, quote(s.entryQuotes?.[0])],
    ["Price at the worst quotes", s.debitNatural === null ? "not recorded" : `${fmtGrouped(s.debitNatural)} db`],
    [
      "Moves like",
      shares === null
        ? "not recorded"
        : shares === 0
          ? "no shares"
          : `${plural(Math.abs(shares), "share")} ${shares > 0 ? "long" : "short"}`,
    ],
    ["Time earns, before fees", s.thetaDay === null ? "not recorded" : `${whole(s.thetaDay)} per day now`],
  ];
  const makes = t === null ? null : between(t.breakeven);
  const stop = between(s.priceStop);
  const points = t === null ? 0 : Math.round(t.volDrop * 100);
  const rows: Row[] = [
    ...(t !== null && s.maxLoss !== null
      ? [
          {
            label: `Entry, 1 ${s.kind} at ${(Math.abs(s.maxLoss) / 100).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })} db`,
            value: <Cash v={-Math.abs(s.maxLoss)} />,
          },
          { label: "Opening fees, estimated", value: <Cash v={-t.feeOpen} /> },
          { label: "Most it can lose", value: <Cash v={-t.maxLoss} />, total: true },
          { label: "Closing fees, estimated", value: <Cash v={-t.feeClose} /> },
          { label: `If the share stays put, closed ${first}, after both fees`, value: <Cash v={t.flat} /> },
          { label: `The same, volatility down ${points} points`, value: <Cash v={t.flatVolDown} /> },
          {
            label: `Makes money on ${first}${t.breakeven?.every((b) => b !== null) ? " between" : ""}`,
            value: makes ?? <span className="muted">no price, after fees</span>,
          },
        ]
      : []),
    { label: "Take profit at", value: cr(s.takeProfit) },
    { label: "Give up at", value: cr(s.valueStop) },
    ...(stop === null
      ? []
      : [{ label: `Close it unless the share closes ${s.priceStop!.every((b) => b !== null) ? "between" : ""}`.trim(), value: stop }]),
    { label: "Close or roll by", value: s.rollBy === null ? NR : shortDay(s.rollBy) },
  ];
  return (
    <Card
      title={title}
      collapseKey="time-trade"
      className="ss-card pk-trade"
      help={help(title, [
        [
          "The estimate",
          `One spread, closed on ${first}, after the fees to open and to close. A model prices the option you still hold that day.`,
        ],
        ["Volatility", "The real price depends on it. The dashed line is the same trade if the later option’s volatility has fallen."],
        [
          "Most it can lose",
          t === null
            ? "The price paid: both options end worth nothing."
            : "The price paid and the opening fee: both options end worth nothing.",
        ],
        ["The price", "The middle of the quotes. A real fill usually costs more, and what it costs more you can also lose."],
        ["Take profit, give up", "The price to sell the spread back at, per share, before fees."],
        ["The order", "The console sends nothing. Copy the words and place the order yourself, at a new price."],
      ])}
      warnings={
        <>
          {term?.fund ? <span className="chip">Fund</span> : null}
          <span className="chip chip-warn" title="A model’s figures, not a forecast: the later option’s price that day is not known.">
            estimate
          </span>
          {v.state === "fits" ? (
            <span className="chip chip-ok" title="How many the account’s limits allow.">
              fits {v.units}
            </span>
          ) : null}
          {tooBig(v) ? (
            <span className="chip chip-warn" title={`${capWords(v.binding)}.`}>
              too big
            </span>
          ) : null}
        </>
      }
    >
      <div className="pk-two">
        <Lead value={flat === null ? NR : <Cash v={flat} />} unit="if it stays put">
          {t === null
            ? "estimated before fees, which this scan did not count"
            : `estimated for ${first}; best case ${whole(t.best)} at ${fmtGrouped(t.bestAt)}`}
        </Lead>
        <Lead value={loss === null ? NR : <Cash v={-loss} />} unit="the most it can lose">
          {t === null ? "the mid price, before fees" : "the mid price and the opening fee"}
        </Lead>
      </div>
      {t !== null ? <Payoff s={s} t={t} day={day} /> : null}
      <Spreads all={all} picked={v} limit={limit} onSpread={onSpread} />
      <WhyListed s={s} term={term} minRatio={minRatio} />
      <Rows rows={rows} />
      <dl className="pk-facts">
        {facts.map(([name, words]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{words}</dd>
          </div>
        ))}
      </dl>
      {s.shortLeg && s.longLeg ? <CopyOrder key={spreadId(s)} text={timeOrder(s)} /> : null}
      <Foot>
        <Link className="pf-more" to={chartHref(s.underlying, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}
