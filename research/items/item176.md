# 176. Monthly calendars and diagonals on SPY, QQQ and IWM, with a half-debit exit and a 30-day limit: a retest of item 143 on partly read data

*Source: the owner's rules for hand trades in 2027 (2027-01-01): a time spread sells the front monthly
and buys the next one, is closed at a loss of half its debit, and is held at most 30 days. The owner's
calls of the same day: the gain is taken at a quarter of the debit, for comparison with item 143; entry
at 45 days; put diagonals included; one read from 2016, knowing that 2020 on was partly read. Declared
before any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` finds no rejected look-alike by its
tags. These are close, and all failed or confirmed nothing:

- **143:** monthly calendars, call diagonals and butterflies on about 150 names from 2020, closed at 21
  days or stopped at a quarter of the debit. Every arm failed against holding.
- **144 and 148:** monthly call diagonals on the same names, at other deltas. Every arm failed.
- **91:** a SPY at-the-money call calendar at 60 and 90 days. **38 and 166:** weekly SPY double calendars.
- **54:** the front and back IV ratio as a predictor. **170:** a PMCC on equity ETFs after an RSI dip.

**What was already read.** SPY, QQQ and IWM from 2020 were three of item 143's names. Its pooled result
was read before this was declared; the three names' own results were not. Put diagonals, a stop at half
the debit, a limit of 30 days held, and these ETFs on their own are new. The years 2016 to 2019 are new
for the calendar and the diagonals at this tenor.

- **Question:** on SPY, QQQ and IWM, does a monthly time spread run by the owner's two exit rules earn
  more than the bill on its debit, after costs and beyond its delta? Does either exit beat holding?
- **Where the edge would live:** the front month decays faster than the next, on the options with the
  tightest quotes there are. **What would falsify it:** what it earns is only its delta, or the costs
  and the fall in the back month's IV take the decay.
- **The entry:** for each ETF and each standard monthly, the first trading session 45 calendar days or
  fewer before it, at its close. The back month is the next standard monthly. One contract of each leg.
  - **`calendar`:** sell the front's call at the strike nearest the forward and buy the back's call at
    the same strike, both two-sided.
  - **`call_diagonal`:** sell the front's out-of-the-money call nearest 30 delta and buy the back's call
    at the strike nearest the forward, below the short.
  - **`put_diagonal`:** the mirror with puts: the long put's strike is above the short's.
  - A shape the chain cannot make is unpriced for that shape; one that is not a debit at mid is a rule
    skip.
- **The exits, on the same trades:** marked at each close's mid (a leg unquoted keeps its last mid).
  Every exit takes a gain of a quarter of the debit at the first close it is reached.
  - **`hold`:** otherwise closed at the session before the front expiry's last session.
  - **`half`:** otherwise closed at the first close with a loss of half the debit, else as `hold`.
  - **`day30`:** otherwise closed at the first session 30 calendar days or more after entry, else as
    `hold`.
  - **`rules`:** the half-debit close or the 30-day close, whichever comes first.
- **The unit judged:** the month. The three ETFs move together, so their trades in one cycle sum into
  one row: net, debit and financed delta add, and the bill charged is the sum of the trades' bills.
- **The arms judged:** nine.
  - Each shape under `rules` (`calendar`, `call_diagonal`, `put_diagonal`), on its own net.
  - Each shape's `half` and `day30` against its `hold` (`calendar:half` and so on): the exit's net less
    hold's on the same trade, on the debit over hold's days as item 143 charged it, with no delta of its
    own.
- **Costs:** the broker's fees from `core.fees` (open and close, by contract) and the suite's slippage
  model on each leg.
- **Window:** one run, entries from 2016-01-04 to the last finished cycle, about 130 months. One read,
  splits `[]`.
- **Pass-or-fail rule** (`RULE` in the script), per shape: the kit's capital, tail and delta bars, t bar
  2, at least 100 months, the tail at the sample's own rows a year with 10,000 resamples, seed 176, at
  most two years of mean net (`tail.max_ratio` 2.0), and Holm at 0.05 across the three shapes on capital
  and delta. The six exits against hold read `EXIT_RULE`: capital and tail with the same values, no
  delta, and no Holm, since each answers its own question and none is chosen among the others.
- **Coverage floor:** an entry whose front or back chain is below 60% of quotes two-sided or 15 strikes
  a side is not entered and counts as unpriced for every shape. More than 10% of an arm's eligible
  entries unpriced is no verdict.
- **Minimum detectable effect:** the sample is small, about 130 months, so only a large edge can pass.
  The smallest monthly mean it detects at t 2 is read from each arm's own spread beside its verdict, and
  a fail then means "no edge larger than that".
- **Name split (B9):** does not apply, three names. Each is reported alone.
- **Robustness (B13), reported beside and never judged:** every shape and exit on its own trades, and
  each shape under `rules` at 1.5 and 2 times the costs; each of those by ETF, before and from 2020, and
  for the trades whose debit a small account could size; each judged arm by year and by VIX band; how
  trades closed and why entries were skipped. A shape whose net is not above zero at 1.5 times the costs
  is not proposed for paper. No neighbour of the target, the stop or the 30 days is run.
- **Declared limits (B11):** daily closes only, so a stop or target within a day is not seen and is
  taken at that day's close, past its level; early assignment, which a dividend makes likelier on a
  short call, is not modelled; the forward and deltas come from each chain at r = 0; the three ETFs are
  today's most traded ones; marks are mids, with costs taken off.
- **Forward check:** a pass declares its paper arm's forward block before that arm trades.
- **Data:** the ETFs' end-of-day chains, two requests per entry (front and back) from the entry through
  the session before the front expiry (`plan` writes them; a 20-path sample and its smoke, the fetch of
  the paths not stored, the study). The register, the Result and every result file stay under the home's
  data directory.
- **Decides:**
  - **A pass on a shape:** that shape is proposed as a paper arm at a declared boundary, with its
    forward check. Nothing goes live on it.
  - **A fail or no verdict on a shape:** it has no tested edge on these ETFs, and the time-spread
    scanner keeps saying so.
  - **The exits:** one that passes against hold gets `tested` evidence in manage's rules for that
    shape. One that does not stays the owner's own limit on a loss, labelled as not tested to earn more.

```register-row
{
  "title": "Monthly calendars and diagonals on SPY, QQQ and IWM, with a half-debit exit and a 30-day limit: a retest of item 143 on partly read data",
  "legacy": false,
  "setup": "time-decay",
  "side": "neutral",
  "structure": "time-spread",
  "window": "monthly",
  "measure": "per standard monthly, the summed net of SPY, QQQ and IWM trades in one shape (a call calendar at the money, or a diagonal short the front's 30-delta call or put over the next monthly's at-the-money one), entered 45 days before the front expiry, taken at a gain of a quarter of the debit and closed at a loss of half of it or at 30 days held; and, per shape, each of those two exits less holding to the session before the front expiry on the same trades; net of core's fees and the suite's slippage model",
  "expected": "a fail on most arms: every earlier time spread failed, the diagonals on delta",
  "sample": "one run of entries from 2016-01-04 to the last finished cycle, no split, judged once; about 130 months of three ETFs; < 100 months = no verdict; > 10% of eligible entries unpriced = no verdict; 2020 on was partly read in item 143",
  "rule": "RULE, per shape: splits [], capital, tail and delta bars, t bar 2, min 100 months, tail a year at the sample's rate, 10,000 resamples, seed 176, at most two years of mean net (max_ratio 2.0), Holm at 0.05 across the three shapes on capital and delta; EXIT_RULE, per exit against hold: the same capital and tail bars, delta not applicable, no Holm; coverage max skipped share 0.10 in both",
  "mechanism": "a front-month option loses its time value faster than the next month's, so a spread short the front and long the next earns the difference while the price stays near the strikes",
  "card": {
    "purpose": "Find out whether monthly calendars and diagonals on the big index ETFs earn anything when run by the owner's own exit rules, and whether those rules help.",
    "hypothesis": "At least one of a calendar, a call diagonal and a put diagonal, closed at a loss of half its debit or after a month held, earns more than bills after costs and beyond its market direction.",
    "hope": "One shape clears every bar over about ten years, and the two exits lose less than holding on.",
    "if_pass": "That shape is proposed as a paper arm of the automations module with a forward check, and manage's rules mark a passing exit as tested for that shape.",
    "if_fail": "The time-spread scanner keeps saying the shape has no tested edge, and manage's exits for it stay a limit on the loss rather than a tested gain."
  },
  "rivals": [
    {"explanation": "the diagonals only earn the market's rise", "check": "the delta bar charges each trade its entry delta financed on the same debit; the put diagonal leans the other way"},
    {"explanation": "three ETFs that move together are counted as three results", "check": "their trades in a cycle sum into one month row before anything is judged"},
    {"explanation": "three shapes, one lucky", "check": "Holm at 0.05 across the shapes on capital and delta"},
    {"explanation": "an exit looks better only because the target is taken early", "check": "every exit takes the same target on the same trades, so the paired difference is the exit alone"},
    {"explanation": "costs", "check": "core's fees and the slippage model on every leg; a shape not above zero at 1.5 times the costs is not proposed for paper"},
    {"explanation": "one era, or the years item 143 read", "check": "before and from 2020 reported apart, and each judged arm year by year"}
  ],
  "scripts": [
    "packages/backtest/scripts/monthly_time_spreads_item176.py"
  ],
  "tests": [
    "packages/backtest/tests/test_monthly_time_spreads_item176_script.py"
  ],
  "results": []
}
```
