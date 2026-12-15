# 108. Credit spreads held across an earnings report: do they lose more of their risk than the same rule's spreads that are not?

Declared 2026-11-22, before any outcome of it is computed. manage's `portfolio.earnings_exposure`
caps what the trades spanning a report can lose, together, at 10% of net liq. The figure is ours
(manage README, "The account as one book"), and a literature pass on 2026-11-22 found no test of it.
What it did find leans one way: options price a report as a large, time-varying risk (Dubinsky,
Johannes, Kaeck and Seeger, Rev. Financial Studies 2019), and straddles bought just before a report
have earned on average, which puts a short-premium trade spanning one on the losing side. Item 47
(failed) sold the report alone, a strangle opened just before and closed the next day. This item asks
the question the cap rests on, about the income trades the book actually holds: 45-day credit spreads
that happen to have a report inside them. `cherrypick hypotheses --similar` names the rejected
earnings items 31, 47, 52, 66, 67, 86, 87 and 99. Each traded the report itself; none asked what a
report costs a spread opened for its own reasons. It is an **`earnings-premium`** item.

- **Question:** among one income rule's single-name credit trades, entered on the same schedule,
  do those with an earnings report before their nearest short expires lose more, as net P&L over max
  loss, than those without one, on the same names?
- **This tests a cap, not a trade.** A pass says a report inside a spread's life costs it measurably,
  so a cap on that exposure has evidence behind it (`tested`), and the evidence argues for a tighter
  one rather than a looser one. Whether the rule earns at all is not asked. The three bars do not
  apply.
- **The trades:** item 109's candidate stream (below), single names only, every candidate taken. No
  book and no caps, one lot each, entered from 2020-02-01. "Spans a report" is fixed at entry: a
  report date in Dolt's earnings calendar falls after the entry session (or on it, after the close)
  and on or before the nearest short's expiry. This is manage's own test (`portfolio.ladder`'s
  earnings column). The calendar is read as it stands now, so a date announced after the entry counts
  as if it were known; a quarterly report's date is rarely a surprise six weeks out.
- **The outcome:** each trade's net P&L after costs (core's commission and fee schedule, filled at
  mid less the declared slippage) over its max loss at entry, managed by manage's shipped credit rules
  (below).
- **The statistic:** `excess_loss`, the spanning trades' mean outcome less the non-spanning trades'
  mean, each name's difference weighted by its spanning count. A name with no trade in either group
  is left out. Its standard error comes from a stationary block bootstrap over entry months in order
  (mean block 3 months, 10,000 draws, seed 108). All of a month's trades are drawn together, since
  trades entered the same month share one market.
- **Windows:** the earnings calendar (Dolt) starts 2020-01-22, so the trades enter from 2020-02-01.
  One run, cut at **2023-07-01** (design before, holdout from). The holdout is read only after a
  design pass.
- **The rule (`RULE`):**
  - **Design:** `excess_loss` at most −0.03 (three points of max loss worse) with t at most −2.
    Fewer than 150 spanning trades, or spanning trades on fewer than 10 names, is no verdict.
  - **Holdout:** `excess_loss` below zero. Fewer than 100 spanning trades makes a pass provisional.
- **Minimum detectable effect:** 23 names, 12 cycles a year and roughly half of 45-day lives
  spanning a quarterly report give about 400 spanning trades in the design part. With outcomes
  spread about 0.4 of max loss and the monthly clustering, the standard error is assumed near 0.03,
  so the design detects about six points at the t bar. The run reports the measured standard error.
- **Reported, never judged:** the share of each group losing half or more of its max loss; the worst
  5% of each group's outcomes (expected shortfall); the difference by days from entry to the report
  (under 14, 14 to 28, over 28); the same with the stop off; the difference by calendar quarter; each
  group's entry quote spread; and a book reading of the 10% cap itself on item 109's book from 2020
  (item 109's `earnings10` arm).
- **Rival explanations, each with its check:**
  - *Spanning names are different names:* differences are taken within each name.
  - *Report season is a market regime:* months are drawn whole in the bootstrap, and the difference
    by calendar quarter is reported.
  - *A report widens the entry quote, so costs differ:* costs are in the outcome, and the entry
    spread of each group is reported.
  - *The stop fires on the gap and locks the loss:* the same rule with the stop off is reported.
- **Declared limits:** daily closes only, so a report's gap is seen at the next end-of-day quote. The
  names are those whose chains we hold, not a sample of all optionable stocks. A 45-day spread's
  report risk is a small share of its life, so a modest effect may be under what this sample sees.
- **Data and results:** `packages/backtest/scripts/earnings_span_item108.py study` reads item 109's
  candidates and report dates, queued after item 109's study row. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item108/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** `portfolio.earnings_exposure` is graded `tested`, and a tighter cap, or leaving
    spanning trades out of the income candidates, is proposed as a change on its own.
  - **A fail or no verdict:** a report inside a 45-day spread costs nothing this history can see.
    The cap stays `ours` as a concentration limit, and nothing is loosened on this evidence alone.

```register-row
{
  "title": "Credit spreads held across an earnings report: do they lose more of their risk than the same rule's spreads that are not?",
  "legacy": false,
  "setup": "earnings-premium",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "item 109's single-name candidate condors entered from 2020-02-01, one lot each, net after costs over max loss at entry, spanning a report (Dolt calendar, after the entry and on or before the expiry) against not, within each name",
  "expected": "spanning trades lose at least three points of max loss more than the same names' other trades",
  "sample": "one run cut at 2023-07-01; < 150 design spanning trades or < 10 names = no verdict; < 100 holdout spanning trades = provisional",
  "rule": "RULE: design excess_loss <= -0.03 with t <= -2, standard error from a stationary block bootstrap over entry months (mean block 3, 10,000 draws, seed 108); holdout, read only after a design pass, excess_loss < 0",
  "mechanism": "options underprice a report's gap on average, so a short-premium spread spanning one pays for it",
  "rivals": [
    {
      "explanation": "spanning names are different names",
      "check": "differences within each name"
    },
    {
      "explanation": "report season is a market regime",
      "check": "months drawn whole; by quarter reported"
    },
    {
      "explanation": "a report widens the entry quote",
      "check": "costs in the outcome; entry spread reported"
    },
    {
      "explanation": "the stop locks the gap's loss",
      "check": "stop off reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/earnings_span_item108.py"
  ],
  "tests": [
    "packages/backtest/tests/test_earnings_span_item108_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```
