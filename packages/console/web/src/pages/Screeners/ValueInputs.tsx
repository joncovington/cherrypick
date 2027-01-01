/**
 * Every input behind one fair-value estimate and where it came from: the base year, the discount rate, the forecast
 * year by year, the share count, the yearly history and the cross-checks. It opens from the picked name.
 */
import type { ReactNode } from "react";
import type { ValuationModel, ValuationPayload, ValuationRow } from "@console/shared";
import { fmtFrac as frac, fmtGrouped } from "../../lib/format";
import { big as short } from "./valueRows";

const DASH = "n/r";
const fmtFrac = (v: number | null, digits = 0) => (v === null ? DASH : frac(v, digits));
const big = (v: number | null) => (v === null ? DASH : short(v));

function signedPct(v: number | null): string {
  return v === null ? DASH : `${v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
}

function count(v: number): string {
  if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  return v.toLocaleString("en-US");
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="fv-input">
      <h3 className="fv-h">{title}</h3>
      <div className="table-scroll">{children}</div>
    </section>
  );
}

/** Where a line of the base year came from, in words: a filing tag, a derivation, or Dolt. */
function sourceText(src: string | undefined, filed: string | null): string {
  if (src === undefined) return "not stated";
  if (src.startsWith("Dolt")) return src === "Dolt" ? "Dolt annual statements" : "Dolt annual statements (the filing does not state it)";
  if (src.startsWith("derived")) return `${src.replace(/^derived: /, "derived from the filing: ")}`;
  return `SEC filing${filed ? ` of ${filed}` : ""}: ${src}`;
}

function Row3({ label, value, source }: { label: string; value: string; source: string }) {
  return (
    <tr>
      <td>{label}</td>
      <td className="num">{value}</td>
      <td className="muted fv-source">{source}</td>
    </tr>
  );
}

/** The model's whole working: every input with its source, the discount-rate build, the year-by-year
 *  forecast to the stable year, the share count and the history the ratios are medians of. */
function Working({ r, m }: { r: ValuationRow; m: ValuationModel }) {
  const c = m.capital;
  const d = m.drivers;
  const b = r.bridge;
  const base = m.history[m.history.length - 1];
  const filed = m.data.filed;
  const s = m.sources;
  const cons = m.consensus.years;
  const consText = (i: number) => {
    const y = cons[i];
    return y
      ? `Analyst consensus for the year to ${y.periodEnd} (${y.analysts ?? "?"} analysts, range ${big(y.low)}–${big(y.high)}), snapshot ${m.consensus.snapshot ?? DASH}`
      : i > 0 && cons.length > 0
        ? "No consensus for this year: it fades from the one before"
        : "No consensus: it starts from the company’s own growth";
  };
  const f = r.forecast ?? [];
  return (
    <>
      <Part title="Inputs">
        <table className="data-table">
          <thead>
            <tr>
              <th>Input</th>
              <th className="num">Value</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            <Row3
              label={`Revenue, fiscal year to ${m.data.fiscalYearEnd ?? DASH}`}
              value={big(base?.revenue ?? null)}
              source={sourceText(s["revenue"], filed)}
            />
            <Row3
              label="Operating income (EBIT)"
              value={fmtFrac(base?.ebitMargin ?? null, 1) + " of revenue"}
              source={sourceText(s["ebit"], filed)}
            />
            <Row3
              label="Depreciation and amortization"
              value={fmtFrac(base?.daPct ?? null, 1) + " of revenue"}
              source={sourceText(s["da"], filed)}
            />
            <Row3
              label="Capital spending"
              value={fmtFrac(base?.capexPct ?? null, 1) + " of revenue"}
              source={sourceText(s["capex"], filed)}
            />
            <Row3
              label="Interest expense"
              value={c.coverage === null ? "none" : `coverage ${c.coverage.toFixed(1)}×`}
              source={sourceText(s["interest"], filed)}
            />
            <Row3 label="Cash and marketable securities" value={b ? big(b.cash) : DASH} source={sourceText(s["cash"], filed)} />
            <Row3 label="Debt" value={b ? big(b.debt) : DASH} source={sourceText(s["debt"], filed)} />
            {b && b.financeLease !== 0 ? <Row3 label="Finance leases" value={big(b.financeLease)} source="Counted as debt" /> : null}
            {b && b.preferred !== 0 ? (
              <Row3 label="Preferred shares" value={big(b.preferred)} source="Comes before the common shares" />
            ) : null}
            {b && b.nci !== 0 ? (
              <Row3 label="Other owners’ share of its units" value={big(b.nci)} source="Minority interests, at book value" />
            ) : null}
            <Row3 label="Basic shares" value={b ? count(b.basicShares) : DASH} source={sourceText(s["shares"], filed)} />
            <Row3 label="Year 1 revenue growth" value={signedPct(f[0]?.growth ?? null)} source={consText(0)} />
            <Row3 label="Year 2 revenue growth" value={signedPct(f[1]?.growth ?? null)} source={consText(1)} />
            <Row3
              label="Years 3–10 revenue growth"
              value={`fades to ${fmtFrac(r.terminalGrowth, 1)}`}
              source="A straight line from the last consensus year to the long-run rate in year 10"
            />
            <Row3
              label="Long-run operating margin"
              value={fmtFrac(d.ebitMargin, 1)}
              source={`Median of the last ${m.history.length} fiscal years`}
            />
            <Row3
              label="Long-run D&A"
              value={fmtFrac(d.daPct, 1) + " of revenue"}
              source={`Median of the last ${m.history.length} fiscal years`}
            />
            <Row3
              label="Long-run capital spending"
              value={fmtFrac(d.capexPct, 1) + " of revenue"}
              source={`Median of the last ${m.history.length} fiscal years`}
            />
            <Row3
              label="Working capital"
              value={fmtFrac(d.wcPct, 1) + " of revenue"}
              source={
                d.wcIsLevel
                  ? "Median level of those years, from the balance sheet (floored at zero)"
                  : "Median yearly investment of those years (no balance-sheet level)"
              }
            />
            <Row3
              label="Tax rate"
              value={fmtFrac(d.taxRate, 1)}
              source="Median effective rate of those years, loss years excluded, bounded 10–35%"
            />
            <Row3
              label="Growth after year 10"
              value={fmtFrac(r.terminalGrowth, 2)}
              source="Declared long-run rate (below the 10-year Treasury)"
            />
            <Row3
              label="Return on capital after year 10"
              value={fmtFrac(m.terminal.roic, 2)}
              source="Equal to the discount rate (stable growth, Damodaran): growth adds no value after year 10"
            />
            <Row3 label="Risk-free rate" value={fmtFrac(c.rf, 2)} source={c.rfSource ?? DASH} />
            <Row3
              label="Equity risk premium"
              value={fmtFrac(c.erp, 2)}
              source={c.erpMonth ? `Damodaran implied ERP, ${c.erpMonth}` : "fallback (no Damodaran file)"}
            />
            <Row3
              label="Beta"
              value={c.beta === null ? DASH : c.beta.toFixed(2)}
              source={`Up to 5 years of weekly total returns vs SPY, raw ${c.betaRaw?.toFixed(2) ?? DASH}, Blume-adjusted (0.67 × raw + 0.33)`}
            />
            <Row3
              label="Pre-tax cost of debt"
              value={fmtFrac(c.kdPreTax, 2)}
              source={`Risk-free + ${fmtFrac(c.spread, 2)} for a ${c.rating ?? DASH} synthetic rating from interest coverage (Damodaran's table, ${c.ratingsAsOf ?? DASH})`}
            />
            <Row3 label="Tax on interest" value={fmtFrac(c.marginalTax, 0)} source="US marginal rate" />
          </tbody>
        </table>
      </Part>

      <Part title="The discount rate (WACC)">
        <table className="data-table">
          <tbody>
            <Row3
              label="Cost of equity"
              value={fmtFrac(c.ke, 2)}
              source={`${fmtFrac(c.rf, 2)} + ${c.beta?.toFixed(2) ?? DASH} × ${fmtFrac(c.erp, 2)}`}
            />
            <Row3
              label="After-tax cost of debt"
              value={fmtFrac(c.kdAfterTax, 2)}
              source={`${fmtFrac(c.kdPreTax, 2)} × (1 − ${fmtFrac(c.marginalTax, 0)})`}
            />
            <Row3 label="Equity weight" value={fmtFrac(c.equityWeight, 1)} source="Market value: price × basic shares" />
            <Row3 label="Debt weight" value={fmtFrac(c.debtWeight, 1)} source="Book debt and finance leases" />
            <Row3 label="WACC" value={fmtFrac(c.wacc, 2)} source="Equity weight × cost of equity + debt weight × after-tax cost of debt" />
          </tbody>
        </table>
      </Part>

      <Part title="Year by year">
        <table className="data-table">
          <thead>
            <tr>
              <th>Line</th>
              {f.map((y) => (
                <th key={y.year} className="num">
                  Y{y.year}
                </th>
              ))}
              <th className="num">Y11 (stable)</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Revenue source</td>
              {f.map((y) => (
                <td key={y.year} className="muted">
                  {y.growthSource ?? DASH}
                </td>
              ))}
              <td />
            </tr>
            {(
              [
                ["Revenue", (y) => big(y.revenue)],
                ["Growth", (y) => signedPct(y.growth)],
                ["EBIT", (y) => big(y.ebit)],
                ["NOPAT", (y) => big(y.nopat)],
                ["+ D&A", (y) => big(y.da)],
                ["− Capital spending", (y) => big(y.capex)],
                ["− Working capital", (y) => big(y.wcChange)],
                ["= Free cash flow", (y) => big(y.fcf)],
                ["Discount (mid-year)", (y) => (y.discount === null ? DASH : y.discount.toFixed(4))],
                ["Present value", (y) => big(y.pv)],
              ] as [string, (y: (typeof f)[number]) => string][]
            ).map(([label, fn]) => (
              <tr key={label}>
                <td>{label}</td>
                {f.map((y) => (
                  <td key={y.year} className="num">
                    {fn(y)}
                  </td>
                ))}
                <td className="num">
                  {label === "= Free cash flow" ? big(m.terminal.fcf) : label === "Growth" ? fmtFrac(r.terminalGrowth, 1) : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted">
          Year 11 reinvests {fmtFrac(m.terminal.reinvestmentRate, 1)} of its after-tax operating profit to grow at{" "}
          {fmtFrac(r.terminalGrowth, 1)}; the value after year 10 is {big(m.terminal.value)}, {big(b?.pvTerminal ?? null)} today.
        </p>
      </Part>

      {b !== null && (
        <Part title="Shares">
          <table className="data-table">
            <tbody>
              <Row3 label="Basic shares outstanding" value={count(b.basicShares)} source={sourceText(s["shares"], filed)} />
              <Row3 label="Unvested restricted units" value={count(b.rsu)} source="Counted at 100% vesting" />
              <Row3
                label="Options (treasury-stock method)"
                value={count(b.optionShares)}
                source="At the modelled value per share, not today's price"
              />
              <Row3 label="Shares the value is divided by" value={count(b.shares)} source="" />
            </tbody>
          </table>
        </Part>
      )}

      <Part title="Yearly reports">
        <table className="data-table">
          <thead>
            <tr>
              <th>Fiscal year</th>
              <th className="num">Revenue</th>
              <th className="num">EBIT margin</th>
              <th className="num">D&A</th>
              <th className="num">Capex</th>
              <th className="num">Working capital</th>
              <th className="num">Tax</th>
            </tr>
          </thead>
          <tbody>
            {m.history.map((y) => (
              <tr key={y.end}>
                <td>{y.end}</td>
                <td className="num">{big(y.revenue)}</td>
                <td className="num">{fmtFrac(y.ebitMargin, 1)}</td>
                <td className="num">{fmtFrac(y.daPct, 1)}</td>
                <td className="num">{fmtFrac(y.capexPct, 1)}</td>
                <td className="num">{fmtFrac(y.wcPct, 1)}</td>
                <td className="num">{fmtFrac(y.taxRate, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted">
          {m.data.source ?? DASH}
          {m.data.sic ? ` · SIC ${m.data.sic} (${m.data.sicDescription ?? ""})` : ""}
          {m.data.latestPeriod ? ` · latest results for the period to ${m.data.latestPeriod}, filed ${m.data.latestFiled ?? DASH}` : ""}
        </p>
        {Object.keys(m.disagree).length > 0 && (
          <ul className="fv-notes">
            {Object.entries(m.disagree).map(([line, [filing, dolt]]) => (
              <li key={line}>
                {line}: the filing states {big(filing)}, Dolt {big(dolt)}; the value uses the filing.
              </li>
            ))}
          </ul>
        )}
      </Part>
    </>
  );
}

/** What the estimate is set beside and never uses: the price's own measures and the broker's figures. */
function Checks({ r, rule }: { r: ValuationRow; rule: ValuationPayload["rule"] }) {
  return (
    <Part title="Cross-checks">
      <table className="data-table">
        <tbody>
          <Row3
            label="Share price"
            value={r.spot === null ? DASH : fmtGrouped(r.spot)}
            source={r.spotDate === null ? DASH : `Close of ${r.spotDate}`}
          />
          <Row3 label="Market value" value={big(r.marketCap)} source="Price × shares" />
          <Row3 label="Market value, the broker’s" value={big(r.marketCapBroker)} source="A check only" />
          <Row3 label="Beta, the broker’s" value={r.betaBroker === null ? DASH : r.betaBroker.toFixed(2)} source="A check only" />
          <Row3
            label="Business value over EBITDA"
            value={r.impliedEvEbitda === null ? DASH : `${r.impliedEvEbitda.toFixed(1)}×`}
            source="What the estimate implies"
          />
          <Row3 label="Risk-free rate, the day’s" value={fmtFrac(rule.riskFree, 2)} source={rule.riskFreeSource ?? DASH} />
        </tbody>
      </table>
    </Part>
  );
}

export function ValueInputs({ r, rule }: { r: ValuationRow; rule: ValuationPayload["rule"] }) {
  return (
    <div className="fv-inputs">
      {r.model === null ? <p className="muted">This day’s file does not have the model’s working.</p> : <Working r={r} m={r.model} />}
      <Checks r={r} rule={rule} />
    </div>
  );
}
