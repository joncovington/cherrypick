# 162. Item 65's intraday premium map from 2020, judged at the buyer's fill

*Source: #2001's re-read of item 65, on the full set's store from 2020. The owner chose on 2026-12-16
to judge each cell at the buyer's fill rather than at mids, or to map it again with no verdict.
Declared here before any of it is run.*

**A retest, said out loud.** Item 65 was a measurement read at mids over 2022-05-16 to 2026-11-06,
with no pass test. It found the chain overprices the move to the close at nearly every time and band,
with 13:30 to 14:00 the only region of one sign in both windows and every year. Items 9, 24, 58 and 61
priced structures in those windows at working fills and found the premium consumed by costs. This
read covers item 65's sessions again, and adds 2020 to 2022-05-13. On those earlier dates the store
holds only the sessions with a same-day expiry, about three a week, which is all this map reads.

**Look-alikes.** Item 65 (measurement); items 9, 24, 58, 61 (afternoon structures at fills).

- **Question:** at each time of day and band width, does a buyer of SPX closing inside the band, at
  the same-day chain's quoted prices, win more often than they pay for?
- **Where the edge would live:** **premium**, the gap item 65 found at mids, if any of it is left
  after the spread.
- **The cells:** 13 times (10:00 to 15:30 on the half hour, and 15:55) by 4 bands (±0.1%, ±0.2%,
  ±0.3%, ±0.5% of the spot at that minute), 52 cells, each judged.
- **The reading:** item 65's, on the full set's store (`SPX-60s-full.db`, 40 strikes each side). The
  probability of closing above a strike comes from the out-of-the-money call or put spread over its
  neighbours, both neighbours quoted on both sides. The judged price of the band is that of owning
  the probability at its low edge less selling it at its high edge, each spread bought at the ask of
  its long leg and the bid of its short leg. Each curve is clipped to [0, 1], made non-increasing,
  and interpolated linearly to the band's edges. Realised is 1 when the settlement close
  (`daily_closes`) is inside the band.
- **The observation:** one session per cell: realised less the band's price at the buyer's fill.
- **Window, one read:** every complete session from 2020-01-03 that holds a same-day sample, to the
  last stored when the study runs. `splits: []`.
- **The bars** (`FORECAST_RULE` in the script), per cell, all must hold:
  - the mean gap above zero at a one-sided t of 2 or more, one session one observation;
  - Holm at 0.05 across the 52 cells on that t's p;
  - the mean gap above zero on each side of 2023-07-01;
  - above zero in more than half the years with 20 sessions or more;
  - fewer than 200 sessions is no verdict.
- **Coverage floor:** a cell unpriced on more than 5% of the sessions read is no verdict (a fail
  stands). A session with no settlement close is listed and not read.
- **Only one side is judged.** A cell where the chain under-prices the move (a negative gap, a band
  worth selling) is not tested; item 65 found none at mids.
- **Minimum detectable effect:** about 1,200 sessions a cell; the run's own spread decides the
  smallest effect.
- **Reported, never judged:** item 65's gap at mids per cell, with its t, and each cell's mean price at
  mids and at the fill and its realised share.
- **Rival explanations, each with its check:**
  - *The gap is the spread:* judged at the fill, not the mid.
  - *One stretch decides:* both halves and the year majority.
  - *52 tries:* Holm across the cells.
  - *Thin early sessions:* 2020 to 2022 hold only expiry days; the year bar counts a year only with
    20 sessions in the cell.
- **Declared limits:** a band's price built from spreads over neighbouring strikes, not a traded fly;
  linear interpolation, coarse at the narrowest band; one observation a session though the cells
  share each session's close; costs are the spread only, no fees.
- **Decides:** a passing cell names a time and width for a declared long-fly test at working fills.
  No passing cell closes time of day as a lever for 0DTE premium and leaves item 65's map as a
  description of mids only.

```register-row
{
  "title": "Item 65's intraday premium map from 2020, judged at the buyer's fill",
  "legacy": false,
  "setup": "intraday-premium-map",
  "side": "neutral",
  "structure": "none",
  "window": "0dte",
  "measure": "per session and cell: 1 when SPX settles inside the band, less the band's price at the buyer's fill",
  "expected": "fail: later items found the mid gap consumed by fills",
  "sample": "every complete session from 2020-01-03 with a same-day sample, one observation per cell",
  "rule": "per cell: mean gap at the fill above zero at t 2.0 with Holm across 52 cells, both halves of 2023-07-01, a majority of years, min 200 sessions, coverage 5%",
  "mechanism": "same-day option buyers may overpay for the move to the close at some times of day",
  "card": {
    "purpose": "Re-read item 65's map of the same-day premium by time of day from 2020, at the price a buyer of the band pays.",
    "hypothesis": "At some time and band width, owning SPX closing inside the band wins more often than it costs at the quoted prices.",
    "hope": "One time and width where the premium survives the spread, to aim a fly test at.",
    "if_pass": "A long-fly test is declared at the passing time and width, at working fills.",
    "if_fail": "Time of day is closed as a lever for same-day premium; item 65's map stands as a description of mids only."
  },
  "rivals": [
    {
      "explanation": "The gap at mids is the spread.",
      "check": "Each cell is judged at the buyer's fill; the mid gap is reported beside."
    },
    {
      "explanation": "Fifty-two cells give a pass by chance.",
      "check": "Holm across the cells."
    },
    {
      "explanation": "One stretch of years carries it.",
      "check": "Both halves and a majority of years."
    }
  ],
  "scripts": [
    "packages/backtest/scripts/premium_map_fill_item162.py"
  ],
  "tests": [
    "packages/backtest/tests/test_premium_map_fill_item162_script.py"
  ],
  "results": []
}
```
