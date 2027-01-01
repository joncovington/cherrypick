/**
 * The name picked on the fair-value tab: the profit margin or the sales growth its price needs, each beside the
 * years it has reported; the estimate and the price on one line; the cash the model expects; and how that adds up
 * to a value per share. Every figure is the builder's. The gap between price and estimate has no good or bad
 * color: it was tested and picked nothing.
 */
import { Link } from "react-router-dom";
import type { ValuationRow } from "@console/shared";
import { CardHelpButton } from "../../components/CardHelp";
import { Card } from "../../components/DataTable";
import { fmtGrouped } from "../../lib/format";
import { chartHref } from "../Chart/chartRoute";
import { Legend, Rows, help, shortDay } from "../Earnings/EarningsParts";
import { Lead } from "../Live/PortfolioCards";
import { Foot } from "../Meic/SummarySlide";
import { KIND } from "./IncomeTrade";
import { Empty } from "./IncomeParts";
import { BoxOpenButton } from "./ScreenerParts";
import {
  GROUP_WHY,
  addUp,
  big,
  firstYear,
  fiscalYear,
  groupOf,
  noEstimate,
  noMarginIsEnough,
  noteWords,
  pair,
  pct,
  yearsSaid,
} from "./valueRows";

const NR = "n/r";

const fullDay = (iso: string) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

/* --- bars by year ------------------------------------------------------------------------- */

interface YearBar {
  label: string;
  /** Null draws no bar and says so. */
  value: number | null;
  /** The figure over the bar; an empty one draws none. */
  said: string;
  best?: boolean;
  title?: string;
}

/** One bar a year from a zero line, which sits above the bottom when a year is negative. `need` is a dashed line
 *  across them, its words in the margin beside it so no bar can sit under them. */
function YearBars({ name, bars, need }: { name: string; bars: YearBar[]; need?: { at: number; words: string; said: string } | null }) {
  const vals = [0, ...bars.map((b) => b.value ?? 0), ...(need ? [need.at] : [])];
  const lo = Math.min(...vals);
  const span = Math.max(...vals) - lo || 1;
  const y = (v: number) => ((v - lo) / span) * 100;
  const words = `${name}: ${bars.map((b) => `${b.label} ${b.said || (b.title ?? NR)}`).join(", ")}${need ? `; the price ${need.words} ${need.said}` : ""}`;
  return (
    <div className={`fv-bars${need !== undefined ? " has-need" : ""}${lo < 0 ? " has-below" : ""}`} role="img" aria-label={words}>
      <div className="fv-plot" aria-hidden="true">
        <i className="fv-zero" style={{ bottom: `${y(0)}%` }} />
        {bars.map((b, i) => (
          <div key={i} title={b.title}>
            {b.value === null ? null : (
              <i
                className={b.best ? "is-best-year" : undefined}
                style={{ bottom: `${y(Math.min(0, b.value))}%`, height: `${(Math.abs(b.value) / span) * 100}%` }}
              />
            )}
            {b.said === "" ? null : (
              <span style={b.value !== null && b.value < 0 ? { top: `${100 - y(b.value)}%` } : { bottom: `${y(b.value ?? 0)}%` }}>
                {b.said}
              </span>
            )}
          </div>
        ))}
        {need ? (
          <div className="fv-need" style={{ bottom: `${y(need.at)}%` }}>
            <span>
              {need.words}
              <b>{need.said}</b>
            </span>
          </div>
        ) : null}
      </div>
      <div className="fv-years" aria-hidden="true">
        {bars.map((b, i) => (
          <span key={i}>{b.label}</span>
        ))}
      </div>
    </div>
  );
}

/** The builder's best year, marked on the bar that holds it. Its figures and the years' are rounded alike. */
const bestAt = (values: Array<number | null>, best: number | null): number =>
  best === null ? -1 : values.findIndex((v) => v !== null && Math.abs(v - best) < 2e-4);

/** What the price needs of sales growth, in words: the model looks no further than −50% and 200%. */
function growthNeed(r: ValuationRow, said: string | null): { words: string; said: string } | null {
  if (r.impliedGrowth === null || said === null) return null;
  if (r.impliedGrowthEdge === "above") return { words: "needs over", said };
  if (r.impliedGrowthEdge === "below") return { words: "needs under", said };
  return { words: "needs", said };
}

function Record({ r }: { r: ValuationRow }) {
  const years = r.model?.history ?? [];
  const margin = pair(r.impliedMargin, r.bestMargin);
  const growth = pair(r.impliedGrowth, r.bestGrowth);
  const need = growthNeed(r, growth.need);
  const over = r.impliedGrowthEdge === "above" ? "over " : r.impliedGrowthEdge === "below" ? "under " : "";
  const margins = years.map((y) => y.ebitMargin);
  const grown = years.slice(1).map((y, i) => {
    const before = years[i]!.revenue;
    return y.revenue === null || before === null || before <= 0 ? null : y.revenue / before - 1;
  });
  const bar = (end: string, v: number | null, best: boolean, top: string | null): YearBar => ({
    label: String(fiscalYear(end)),
    value: v,
    said: v === null ? NR : best && top !== null ? top : pct(v),
    best,
    title: `Year to ${fullDay(end)}: ${v === null ? "not recorded" : pct(v, 1)}`,
  });
  const bestMargin = bestAt(margins, r.bestMargin);
  const bestGrowth = bestAt(grown, r.bestGrowth);
  const under = groupOf(r) === "under";
  const counted = yearsSaid(r);
  const span = counted === null ? "" : ` of ${counted}`;
  const none = noMarginIsEnough(r);
  return (
    <>
      <div className="pk-two">
        <Lead
          value={margin.need ?? (none ? "None" : NR)}
          unit={none ? "no profit margin is enough" : under && margin.need !== null ? "profit margin is enough" : "profit margin needed"}
        >
          its best year{span} was {margin.best ?? "not recorded"}
        </Lead>
        {need !== null ? (
          <Lead value={`${over}${need.said}`} unit={`or sales growth in ${firstYear(r)}`}>
            {growth.best === null ? "its best year is not recorded" : `its best year was ${growth.best}`}
          </Lead>
        ) : null}
      </div>
      {years.length === 0 ? (
        <p className="muted">This day’s file does not have the yearly figures.</p>
      ) : (
        <>
          <div className="fv-two">
            <div>
              <h4 className="fv-h">Profit margin, each year</h4>
              <YearBars
                name="Profit margin by year"
                bars={years.map((y, i) => bar(y.end, y.ebitMargin, i === bestMargin, margin.best))}
                need={r.impliedMargin === null ? null : { at: r.impliedMargin, words: "needs", said: margin.need! }}
              />
            </div>
            <div>
              <h4 className="fv-h">Sales growth, each year</h4>
              <YearBars
                name="Sales growth by year"
                bars={years.slice(1).map((y, i) => bar(y.end, grown[i]!, i === bestGrowth, growth.best))}
                need={need === null ? null : { at: r.impliedGrowth!, ...need }}
              />
            </div>
          </div>
          <Legend
            items={[
              ["pk-key is-year", "each year"],
              ["pk-key is-shown", "its best"],
              ["pk-key is-needed", "what the price needs, either one"],
            ]}
          />
        </>
      )}
    </>
  );
}

/* --- the estimate and the price ----------------------------------------------------------- */

function Range({ low, base, high, price }: { low: number; base: number; high: number; price: number }) {
  const [a, b] = [Math.min(low, price), Math.max(high, price)];
  const pad = (b - a || 1) * 0.12;
  const x = (v: number) => ((v - a + pad) / (b - a + 2 * pad)) * 100;
  // Two labels close together lean apart, so neither covers the other.
  const near = Math.abs(x(base) - x(price)) < 20;
  const left = base <= price;
  const lean = (first: boolean) => (!near ? "" : first ? " is-left" : " is-right");
  const [n, h] = [(v: number) => `$${fmtGrouped(v)}`, (v: number) => fmtGrouped(v, v < 10 ? 2 : 0)];
  return (
    <div className="fv-part">
      <h4 className="fv-h">
        The estimate and the price
        <CardHelpButton
          cardTitle="the estimate"
          help={help("The estimate and the price", [
            [
              "The range",
              "It moves the discount rate by one point and the long-run growth by half a point. The forecast for the business stays the same.",
            ],
            ["No edge", "Tested on 2018 to 2026: a price under the estimate did no better than one over it."],
          ])}
        />
      </h4>
      <div className="fv-range" role="img" aria-label={`estimate ${n(base)}, from ${n(low)} to ${n(high)}; price ${n(price)}`}>
        <i className="fv-line" />
        <i className="fv-span" style={{ left: `${x(low)}%`, width: `${x(high) - x(low)}%` }} />
        <i className="fv-at" style={{ left: `${x(base)}%` }} />
        <i className="fv-price" style={{ left: `${x(price)}%` }} />
        <span className={`is-est${lean(left)}`} style={{ left: `${x(base)}%` }}>
          <b>{fmtGrouped(base)}</b>
          estimate
        </span>
        <span className={lean(!left).trim() || undefined} style={{ left: `${x(price)}%` }}>
          <b>{fmtGrouped(price)}</b>
          price
        </span>
      </div>
      <Legend
        items={[
          ["pk-key is-shown", `estimate, ${h(low)} to ${h(high)}`],
          ["pk-key is-best", "share price"],
        ]}
      />
    </div>
  );
}

/* --- the cash ----------------------------------------------------------------------------- */

function Forecast({ r }: { r: ValuationRow }) {
  const f = r.forecast ?? [];
  if (f.length === 0) return null;
  const from = r.fiscalYearEnd === null ? null : fiscalYear(r.fiscalYearEnd);
  return (
    <div className="fv-part">
      <h4 className="fv-h">
        Cash the model expects, by year
        <CardHelpButton
          cardTitle="the forecast"
          help={help("Cash the model expects", [
            ["Free cash flow", "What is left for all investors after tax and spending."],
            [
              "The growth",
              `It starts at ${r.consensusUsed ? "the analysts’ figure" : "the company’s own past growth"}${r.terminalGrowth === null ? "" : ` and moves to ${pct(r.terminalGrowth, 1)}`} by year ${f.length}.`,
            ],
            ["The years", "The company’s own fiscal years. The first is the one after its last yearly report."],
          ])}
        />
      </h4>
      <YearBars
        name="Expected cash by year"
        bars={f.map((y, i) => ({
          label: from === null ? String(i + 1) : `’${String(from + i + 1).slice(2)}`,
          value: y.fcf,
          said: i === 0 || i === f.length - 1 ? big(y.fcf) : "",
          best: true,
          title: `${big(y.fcf)} of cash on ${big(y.revenue)} of sales`,
        }))}
      />
      <Legend items={[["pk-key is-shown", "free cash flow"]]} />
    </div>
  );
}

function AddUp({ r }: { r: ValuationRow }) {
  if (r.bridge === null || r.fairValue === null) return null;
  const sum = addUp(r.bridge);
  const shares = r.bridge.shares;
  const count = shares >= 1e10 ? `${fmtGrouped(shares / 1e9, 1)}B` : `${fmtGrouped(shares / 1e6, shares < 1e7 ? 1 : 0)}M`;
  return (
    <div className="fv-part">
      <h4 className="fv-h">How the estimate adds up</h4>
      <Rows
        rows={[
          ...sum.lines,
          { id: "equity", label: "Worth to shareholders", value: sum.equity, total: true },
          { id: "share", label: `Estimate per share, ${count} shares`, value: fmtGrouped(r.fairValue), total: true },
        ]}
      />
    </div>
  );
}

/* --- the card ----------------------------------------------------------------------------- */

const SAID = {
  under: "under the estimate",
  done: "done before",
  beyond: "more than its best",
  unread: "not compared",
  none: "no estimate",
};

function Facts({ facts }: { facts: Array<[string, string]> }) {
  return (
    <dl className="pk-facts">
      {facts.map(([name, words]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{words}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ValuePick({
  r,
  priced,
  onInputs,
}: {
  r: ValuationRow;
  /** The day the list's prices are from. This name's own is said when it is another. */
  priced: string | null;
  onInputs: () => void;
}) {
  const group = groupOf(r);
  const none = group === "none";
  const why = noEstimate(r);
  const old = r.spotDate !== null && priced !== null && r.spotDate !== priced;
  const kind = r.type === null ? NR : (KIND[r.type] ?? r.type);
  const counted = yearsSaid(r);
  const middle =
    counted === null ? "" : r.model!.history.length % 2 === 1 ? `, its middle year of ${counted}` : `, the middle of its ${counted} years`;
  const of = (v: number | null, digits = 0) => (v === null ? NR : pct(v, digits));
  return (
    <Card
      title={r.symbol}
      collapseKey="value-pick"
      className="ss-card pk-trade"
      help={
        none
          ? help("No estimate", [["What it means", "The model cannot value this name. That says nothing for or against it."]])
          : help(r.symbol, [
              [
                "Either one",
                "The margin alone, or the growth alone, would make the estimate equal the price, with everything else as the model has it.",
              ],
              [
                "Done before",
                "If either one has happened in its last five years, or fewer for a newer company, the price counts as done before.",
              ],
              ["Profit margin", "Operating profit as a share of sales. The model keeps it level for the whole forecast."],
            ])
      }
      warnings={
        <>
          {r.pmcc ? (
            <span className="chip" title="One of the names your PMCC arms trade.">
              PMCC
            </span>
          ) : null}
          {old ? (
            <span className="chip chip-warn" title="Its last closing price is older than the rest of the list’s.">
              price {shortDay(r.spotDate!)}
            </span>
          ) : null}
          <span
            className={`chip${group === "beyond" ? " chip-warn" : ""}`}
            title={none ? "The model has no value for this name." : GROUP_WHY[group]}
          >
            {SAID[group]}
          </span>
        </>
      }
    >
      {none ? (
        <>
          <Empty title={`No estimate: ${why.short.replace(/^./, (c) => c.toLowerCase())}`}>{why.why}</Empty>
          <Facts
            facts={[
              ...(r.spot === null ? [] : ([["Share price", fmtGrouped(r.spot)]] as Array<[string, string]>)),
              ["Kind", kind],
              ...(r.sector === null ? [] : ([["Sector", r.sector]] as Array<[string, string]>)),
            ]}
          />
        </>
      ) : (
        <>
          <Record r={r} />
          {r.low !== null && r.fairValue !== null && r.high !== null && r.spot !== null ? (
            <Range low={r.low} base={r.fairValue} high={r.high} price={r.spot} />
          ) : null}
          <Forecast r={r} />
          <AddUp r={r} />
          <Facts
            facts={[
              [`Sales growth used for ${firstYear(r)}`, `${of(r.growthY1)}, from ${r.consensusUsed ? "analysts" : "its own past years"}`],
              ["Profit margin used", `${of(r.ebitMargin)}${middle}`],
              ["Discount rate", of(r.wacc, 2)],
              ["Comes from after year 10", of(r.terminalShare)],
              ["Last yearly report, year to", r.fiscalYearEnd === null ? NR : fullDay(r.fiscalYearEnd)],
              ["Sector", r.sector ?? NR],
            ]}
          />
          {r.flags.length > 0 ? (
            <div className="fv-part">
              <h4 className="fv-h">Notes on this estimate</h4>
              <ul className="fv-notes">
                {r.flags.map((f) => (
                  <li key={f}>{noteWords(f)}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </>
      )}
      <Foot>
        {none ? null : <BoxOpenButton onOpen={onInputs}>Every input and its source</BoxOpenButton>}
        <Link className="pf-more" to={chartHref(r.symbol, "1d")}>
          Chart <span aria-hidden="true">›</span>
        </Link>
      </Foot>
    </Card>
  );
}
