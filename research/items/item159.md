# 159. Item 81's first-hour persistence, with the 10:30 implied move as a control

Declared 2026-12-15, before any outcome of it is computed. A retest of item 81's `persistence` test
only. Item 81 found that a first hour wider than its recent median is followed by a wider rest of the
day, beyond the HAR terms and the gap, and it passed. Its model never held what the options market
already charged at 10:30, so it could not say whether the persistence is something a trade can use
or something the same-day premium already prices. This item adds that charge to item 81's controls.
`research/items/item81.md` holds the feature and its reasoning; item 82, a trade built on item 81,
stays closed.

- **Question:** at 10:30, does the first hour's width against its recent median still forecast the
  rest of the day's range once the same-day options' implied move is among the controls?
- **Where the edge would live:** volatility the 10:30 same-day premium does not charge for. This is
  a forecast, not a trade: the three bars do not apply, and the rule is `FORECAST_RULE`. Any use is a
  later item, on the three bars.
- **Look-alikes:** item 81 (the same feature without the control; passed) is the row this retests.
  Item 82 (a trade on it; closed). Item 65 (the same-day premium map, read from the same chains).
- **Data:** the full set's SPX same-day store at one minute (`SPX-60s-full.db`, kept current): its
  one-minute spots and its same-day SPXW quotes, every complete session from 2022-05-16 to its last.
  No fetch. Before 2022-05-16 the store holds only the sessions with a same-day expiry, three a week,
  and the HAR terms and the first-hour median need every session, so the window starts where
  same-day expiries run daily.
- **The feature, the HAR terms, the gap and the outcome:** item 81's, unchanged. `w`, the log of the
  first hour's range (every stamp before 10:30) over the prior close, over the median of the same
  across the prior 20 sessions; the outcome, the log of the range from 10:30 to the close over the
  prior close; controls, the log of the prior session's range over its close and of its 5- and
  22-session means, and the gap.
- **The new control, `ln_im`:** the log of the same-day at-the-money straddle at 10:30 over the
  forward. From the first same-day-expiry sample at or after 10:30 and within 5 minutes of it, the
  at-the-money strike is the one whose call and put mids are nearest each other, among strikes
  quoted two-sided on both sides; the straddle is the two mids, and the forward is that strike plus
  the call less the put. The straddle is the market's charge for the move from 10:30 to the close.
- **Days:** item 81's: a session with a prior full session no more than four calendar days before,
  22 full sessions before it and 20 first hours. A short session or a gap restarts both histories.
  A day item 81's model reads but with no straddle at 10:30 is skipped and counted.
- **Windows:** one run, one read, no split (`splits: []`). Item 81 read 2022-05-16 to 2026-11-13 of
  these days without the control, so **a pass is provisional by declaration**.
- **The rule (`FORECAST_RULE`):**
  - the coefficient on `w`, with `ln_im` among the controls, at least 0.10 (item 81's floor);
  - a one-sided t of 2.0 or more, its standard error from a stationary block bootstrap of the days
    (mean block 10 sessions, 10,000 draws, seed 159). One test, so no Holm;
  - a positive coefficient refitted in each half, either side of 2024-09-01;
  - fewer than 200 days is no verdict;
  - coverage: more than 5% of the days without a 10:30 straddle is no verdict.
- **Minimum detectable effect:** item 81's floor of 0.10 stands; the run reports the measured
  standard error.
- **Reported, never judged:** item 81's model on the same days without `ln_im`, so the change the
  control makes is on record; the coefficient on `ln_im` itself; the days dropped and why.
- **Rival explanations, each with its check:**
  - *The market already prices it:* the implied move is a control; that is the question.
  - *Volatility clustering across days, and the gap:* item 81's HAR terms and gap stay.
  - *One regime:* both halves must agree.
  - *The straddle misreads the move:* the at-the-money strike is chosen by parity, only from
    two-sided quotes.
- **Declared limits:** one symbol, no costs (no trade); one-minute samples, so the straddle is the
  10:30 sample's quotes and nothing inside the minute.
- **Expected, recorded before the run:** a fail. The same-day straddle carries the morning's
  realized volatility, and the first hour is most of what it has to go on.
- **Data and results:** `packages/backtest/scripts/first_hour_implied_item159.py`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item159/`, and the register records the verdict
  without figures.
- **Decides:**
  - **A pass:** the first hour's width is volatility the 10:30 premium under-prices; a long-premium
    trade on it is declared next as its own item, on the three bars.
  - **A fail or no verdict:** item 81's persistence is true and priced; it is closed as a signal for
    a trade, and nothing changes in any module.

```register-row
{
  "title": "Item 81's first-hour persistence, with the 10:30 implied move as a control",
  "legacy": false,
  "setup": "first-hour",
  "side": "signal",
  "structure": "none",
  "window": "0dte",
  "measure": "per session, least squares of the log range from 10:30 to the close over the prior close on item 81's HAR terms and gap, the log of the same-day at-the-money straddle at 10:30 over the forward, and w, the log of the first hour's range over its 20-session median",
  "expected": "a fail: the 10:30 same-day straddle already carries the morning's realized volatility",
  "sample": "one run over every complete session of the full set's SPX same-day store from 2022-05-16 to its last, no split; item 81 read these days to 2026-11-13 without the control, so a pass is provisional; under 200 days is no verdict; more than 5% of the days without a 10:30 straddle is no verdict",
  "rule": "FORECAST_RULE: the coefficient on w at least 0.10 with a one-sided stationary-bootstrap t of 2.0 or more (block 10, 10,000 draws, seed 159), positive in each half either side of 2024-09-01; reported, never judged: the coefficient without the implied move on the same days and the implied move's own coefficient",
  "mechanism": "intraday volatility persists, and the same-day premium at 10:30 may not charge for all of it",
  "card": {
    "purpose": "Ask whether the first hour's width tells us anything about the rest of the day that the options market at 10:30 does not already charge for.",
    "hypothesis": "A wide first hour forecasts a wide rest of the day even after the same-day straddle's price is taken into account.",
    "hope": "Volatility the premium under-prices, which a long-premium trade could be built on.",
    "if_pass": "A long-premium trade on a wide first hour is declared next as its own item, judged on the three bars.",
    "if_fail": "Item 81's finding is closed as true but already priced, and no module or automation changes."
  },
  "rivals": [
    {"explanation": "the market already prices it", "check": "the implied move is a control"},
    {"explanation": "volatility clustering across days and the gap", "check": "item 81's HAR terms and gap stay"},
    {"explanation": "one regime", "check": "positive in both halves"},
    {"explanation": "the straddle misreads the move", "check": "the at-the-money strike by parity, from two-sided quotes only"}
  ],
  "scripts": [
    "packages/backtest/scripts/first_hour_implied_item159.py"
  ],
  "tests": [
    "packages/backtest/tests/test_first_hour_implied_item159_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 81's persistence test alone, with the 10:30 same-day straddle added to its controls, over the full set's store from 2022-05-16 in one read; item 81 judged it without the control, with a design window and holdout."
}
```
