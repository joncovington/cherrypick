# 171. A monthly at-the-money straddle bought when a name's own IV rank is low, against one bought when it is not

*Source: the owner, 2026-12-24. With volatility low the owner asked which trades are best entered
then, and for screens built on volatility bands. Buying options when a name's own IV rank is low is
the premise behind every long-volatility screen proposed (debit spreads, long-vega diagonals), and
nothing in the suite has tested it. The owner asked for this study first and chose its names the same
day. Declared before any option price is read for it.*

- **Question:** does a straddle bought when a name's own implied volatility ranks low in its past year
  earn more on the debit paid than one bought on the same names and cycles when it does not, and do the
  low-rank straddles earn above the bill and beyond their delta?
- **Where the edge would live:** **implied volatility that is low for the name itself.** If a low
  rank understates the movement that follows, or implied volatility rises back toward its usual level
  while the straddle is held, the buyer is paid for it. Against it: the variance premium runs the other
  way (implied sits above realised on average, item 46), volatility clusters, so a quiet name often
  stays quiet, and a rank is bounded, so implied volatility rising after a low rank is partly
  arithmetic. The straddle's net is the test, since it pays only when the movement and the change in
  implied volatility together beat the price paid; the change in implied volatility alone is reported
  and never judged.
- **What was seen before declaring, said out loud:**
  - Items 92 and 127 failed: IV rank at 30 or more did not pick the months when selling monthly
    premium paid, on a vol index (92) or on each name's own rank (127). This item asks the opposite
    side of the same reading, the buyer at a low rank, on a structure neither sold.
  - Item 46 found implied above realised across names and tenors, so the prior is that a straddle
    bought at any rank loses.
  - The store's path dates for the 32 names (which monthly expiries hold a path, from when, and that
    each session holds calls and puts across the same strikes), its strike ladders either side of
    known split dates, and the store's quality report's name-years. No quote, price or outcome was
    read for this item.
  - The screener's readings on 2026-12-23 and 2026-12-24 (today's IV ranks and quotes, from the
    broker), which prompted the question. They are not in the study's window.
- **Look-alikes (`hypotheses --similar`, 2026-12-24):** none returned. Named by hand: items 92 and 127
  (failed; IV rank as a filter for monthly short premium, the same reading and, for 127, 28 of these
  names) and item 46 (implied against realised by name). The four funds item 92 read (SPY, QQQ, IWM,
  GLD) are in this universe: it read them as short premium filtered at a rank of 30, and its holdout
  was seen, which is said here.
- **Names (`NAMES` in the script), the owner's choice of 2026-12-24:**
  - **The 32 names** whose monthly paths from 2016 the end-of-day chain store already holds: item
    127's 28 and item 92's four funds.
  - AAPL, AMD, AMZN, BAC, CAT, COST, CVX, DIS, GOOGL, HD, JPM, KO, MCD, MSFT, NVDA, PEP, PG, TJX, TSLA,
    UNH, V, WMT and XOM are stocks. GLD, IWM, QQQ, SLV, SMH, SOXL, SPY, TLT and TQQQ are funds.
  - Item 127's 28 read `tradable` on the technicals liquidity verdict of 2026-12-09, and the four
    funds do on 2026-12-24's. On 2026-12-24's verdict MCD, PEP, PG, TJX and TQQQ do not: the verdict
    moves from day to day, and the names are kept as the owner chose them. A verdict is hindsight
    either way (B11), and a point-in-time bar is applied at each entry (below).
- **The trade (`SPEC`):**
  - **Cycle:** each monthly expiry from 2016-03-18 to 2026-12-18 (when the third Friday is a holiday,
    the Thursday before it, the date the store holds it under).
  - **Entry:** the first trading session 60 calendar days before the expiry, or the next, and none
    under 45 days. One entry per name per cycle, read at the session's close from the end-of-day chain.
  - **Structure:** one long call and one long put at the listed strike nearest the chain's parity
    forward that both sides quote two-sided, the lower strike on a tie.
  - **Point-in-time liquidity:** each leg's bid-ask at entry must be inside `core.legbars`' spread bar
    (10% of its mid, or a nickel), or the entry is skipped and counted. Open interest is not in the
    store, so it is not checked.
  - **Exit:** sold at the first close at or inside 21 days to the expiry on which both legs quote
    two-sided. No target and no stop. A straddle with no such close is settled at the expiry close's
    parity forward, each leg in the money charged its exercise.
  - **Splits:** an entry with a split's ex-date after it and on or before its expiry is skipped and
    counted. The store restates a path's strikes from the ex-date, so a straddle opened before it
    cannot be marked on the strikes it was bought at. Ex-dates are the kit's calendar
    (`study/splits.csv`) and one it lacks, TJX's of 2018-11-07, seen in the store's strike ladder.
  - **Money:** mid with core's slippage model (the verdict fill), core's option fees, settlement fees,
    every column apart. Buying power is the debit paid.
- **The reading (`SPEC["iv"]`), read on the session before entry, item 127's and copied from it:**
  - **The reading:** each session, the mean of the Black-76 implied vols of the out-of-the-money put
    and call nearest the forward, on the monthly expiry nearest 30 days out (14 to 66 days), from the
    name's own chain.
  - **The rank:** that session's reading placed in the readings of the 252 trading sessions ending
    with it, (last − low) / (high − low) × 100. It needs a reading that session and at least 200 in
    the year; otherwise the entry is skipped and counted. A name's first year of paths only builds its
    readings.
  - **Judged:** rank under 20. **Reported only:** under 10, under 30, the straddles at 20 or more, and
    every straddle.
  - This is not the screener's rank: the lists read the broker's or Dolt's IV rank for the day, which
    has no history here. The two are the same idea on different series.
- **Arms:** judged `low` (rank under 20). Reported only: `rest` (rank 20 or more), `base` (every
  straddle), `under10` and `under30`.
- **Window, one run:** one read over the whole window, from each name's first rank (about 2017) to the
  last cycle. `RULE` has `splits: []`: there is no holdout, and a fail cannot be re-tuned against the
  same cycles.
- **The rule, two literals in the script; a pass needs both:**
  - **`COMPARE_RULE`, the test:**
    - per entry, net over the debit paid, the low-rank straddles against the rest on the same names
      and cycles;
    - the difference of means at one-sided **t ≥ 2.0**, standard errors clustered by cycle (CR1);
    - the difference must also be above zero in each time-half (cut at 2022-01-01) and in each
      name-half (`core.robustness.name_half`, B9);
    - fewer than 100 entries on either side is no verdict.
  - **`RULE`, the floor:**
    - the kit's three bars on the low-rank straddles, one row per entry: capital (net less the 3-month
      bill on the debit over the days held), tail (the 99th-percentile one-year drawdown under two
      years of mean net, 10,000 resamples, seed 171, a year at the sample's own rate) and delta (each
      entry's delta financed on its own debit);
    - **t ≥ 1.0**; fewer than 100 entries is no verdict.
    - Rows of one cycle move together across names, so the kit's t overstates here. That is why these
      bars are a floor (the low-rank straddles earn above the bill and beyond their delta) and the
      comparison, clustered by cycle, is the test.
  - A failure of either rule fails the arm; a pass needs both; anything else is no verdict.
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor in the store's quality
  report as the study finds it (60% two-sided, 15 strikes a chain) is dropped from both sides, and
  named in the result.
- **Reported, never judged:**
  - the comparison in the whole run, each time-half and each name-half;
  - `rest`, `base`, `under10` and `under30` under the same bars;
  - per arm: entries, win rate, mean and total net, mean return on the debit, days held, exits by
    kind, the mean change in the at-the-money implied vol from entry to exit, and the mean implied
    move (the debit over the forward) beside the mean realised move;
  - the low-rank straddles and the rest by name, by year, funds apart from stocks, and without
    2020-02 to 2020-04;
  - the low-rank straddles' costs at 1.5 and 2 times; `long_run`.
- **Rival explanations, each with its check:**
  - *Delta, not volatility (a low rank found in rising markets):* the delta bar on the low-rank
    straddles; an at-the-money straddle starts near flat.
  - *Reports:* a stock's straddle held 39 days often crosses an earnings report, and the report's
    move is in the price. **Check:** funds, which have none, are reported apart from stocks. Report
    dates are not read, which is a declared limit.
  - *One crash:* the rank was low on many names in early 2020. **Check:** each group reported without
    2020-02 to 2020-04, and the tail bar.
  - *A few names:* both name-halves must agree, and every name is reported.
  - *The rank's arithmetic:* a low rank can only rise. **Check:** the verdict reads the straddle's
    net, and the change in implied vol is reported apart.
  - *Items 92 and 127 were seen first:* said above; the edge of 20 is not taken from either.
- **Minimum detectable effect:** computed at the cycle, the unit that bounds the power, on the test's
  own statistic: each cycle's mean return on the debit over the low-rank straddles less that over the
  rest, by `core.robustness.planned_mde` (paired, within the cycle), and reported beside the verdict
  under the results directory (a licensed figure, so not here).
- **Robustness (B13), reported beside the verdict and never used to re-choose:** the ranks of 10 and
  30 as the edge's neighbours; the costs at 1.5 and 2 times (`cost_stress`); each year's worst
  drawdown (`long_run`); the name-halves. `max_size` is not reported: each entry is one straddle.
- **Declared limits (B11):**
  - The exit is read once a session, at the close; early exercise is not modelled (the straddle is
    long, so it is the holder's choice).
  - The names are today's list (hindsight).
  - Leveraged funds (SOXL, TQQQ) carry their own decay and their own volatility.
  - A name's first year only builds its readings.
  - Rows of a cycle are not independent, which the comparison's clustering reads and the floor's t
    does not.
  - Report dates are not read, so a report inside the holding period is not separated.
  - The store's paths were fetched for other studies, so their start dates vary. A path is used from
    66 days before its expiry.
- **Forward check:** none at declaration. A pass changes a screen (below), and its forward check is
  declared in that change before it ships.
- **Data:** the vendor's end-of-day chains.
  - `plan` declares, per name and monthly expiry, a path the store already holds whole from 66 days
    before the expiry, else that path. The chain's fetch rows fetch only the few the store lacks.
  - The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a low IV rank is proposed as the entry condition of a long-volatility screen (the
    long-vega diagonal mode of the time-spread scanner), with its forward check, and the debit-spread
    list may rank its rows by it.
  - **A fail or no verdict:** no long-volatility screen is built on a low IV rank. The debit-spread
    list keeps the rank as a shown column under its "no tested edge" label.

```register-row
{
  "title": "A monthly at-the-money straddle bought when a name's own IV rank is low, against one bought when it is not",
  "legacy": false,
  "setup": "low-implied-volatility",
  "side": "neutral",
  "structure": "long-straddle",
  "window": "monthly",
  "measure": "per entry, net over the debit paid of a monthly at-the-money straddle bought 60 days out and sold at 21 days, on 32 options-tradable names from the vendor's end-of-day chains, the straddles bought when each name's own 30-day at-the-money IV rank (252 sessions) is under 20 against those bought at 20 or more, standard errors clustered by cycle; the low-rank straddles also under the kit's three bars",
  "expected": "straddles bought when a name's own implied vol ranks low in its year earn more on the debit than those bought when it does not, and earn above the bill and beyond their delta",
  "sample": "one run over the whole window, from each name's first rank (about 2017) to the 2026-12-18 cycle, no split; under 100 entries a side = no verdict",
  "rule": "COMPARE_RULE: low-rank less the rest in net over the debit, one-sided t >= 2.0 clustered by cycle, above zero in each time-half (cut 2022-01-01) and name-half; RULE (the floor): the kit's capital, tail and delta bars on the low-rank straddles, one row per entry, t bar 1.0, min_n 100, tail the 99th-percentile one-year drawdown under two years of mean net (max_ratio 2.0), a year at the sample's rate, 10,000 resamples, seed 171; a pass needs both",
  "mechanism": "implied vol that is low against a name's own past year may understate the movement that follows, or rise back while the straddle is held, so long premium bought then may be worth more than it cost",
  "card": {
    "purpose": "Find out whether a low IV rank on a name marks a good time to buy its options, before any long-volatility screen is built on that idea.",
    "hypothesis": "A straddle bought when a name's own IV rank is low earns more on what it cost than one bought on the same names in other months, and earns above the bill.",
    "hope": "The low-rank straddles beat the rest in the whole run, in both time-halves and both name-halves, and clear the three bars.",
    "if_pass": "A low IV rank is proposed as the entry condition of a long-volatility screen, the long-vega diagonal mode of the time-spread scanner, with its forward check, and the debit-spread list may rank its rows by it.",
    "if_fail": "No long-volatility screen is built on a low IV rank, and the debit-spread list keeps the rank as a shown column under its no-tested-edge label."
  },
  "rivals": [
    {"explanation": "delta, not volatility: low ranks fall in rising markets", "check": "the delta bar on the low-rank straddles; an at-the-money straddle starts near flat"},
    {"explanation": "earnings reports inside the holding period", "check": "funds, which have none, reported apart from stocks; report dates not read is a declared limit"},
    {"explanation": "one crash: ranks were low on many names in early 2020", "check": "each group reported without 2020-02 to 2020-04; the tail bar"},
    {"explanation": "a few names decide it", "check": "both name-halves must agree; every name reported"},
    {"explanation": "the rank's arithmetic: a low rank can only rise", "check": "the verdict reads the straddle's net; the change in implied vol is reported apart"},
    {"explanation": "items 92 and 127 were seen first", "check": "said in the declaration; the edge of 20 is taken from neither"}
  ],
  "scripts": [
    "packages/backtest/scripts/low_ivr_long_straddle_item171.py"
  ],
  "tests": [
    "packages/backtest/tests/test_low_ivr_long_straddle_item171_script.py"
  ],
  "results": []
}
```
