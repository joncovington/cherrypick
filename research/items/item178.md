# 178. Which monthly put spread is dear against the others: names ranked by a volatility forecast, and by strikes priced above their neighbors

*Source: the owner's question of 2027-01-02, whether an edge can be found where implied vol runs above a
volatility forecast, or where one strike is priced out of line with its neighbors. Declared before any
option price is read for it.*

- **Question:** among the put credit spreads on offer in the same month, do the ones that look dearest earn
  more on their max loss than the ones that look cheapest, after costs and beyond their delta? "Dear" is
  read two ways, one arm each: against a forecast of the name's own volatility, and against the
  neighboring strikes.
- **Where the edge would live:** **relative mispricing.** Implied vol runs above what follows on average, and
  the suite's studies found that the few large moves take most of it back. Those moves mostly hit every name
  at once, so setting the dearest spreads against the cheapest of the same month takes much of the market's
  move out and leaves the pricing. **What would falsify it:** the top third earns no more than the bottom
  third, or what it earns is its delta, its costs or its high implied vol alone.

- **Look-alikes, said out loud.** `cherrypick hypotheses --similar` names none. These are close, by hand:
  - **The scratch edge tests of 2026-10-19** (sparse chains, no register row): short puts sorted by implied
    over realized vol were flat on 16 names, and two price features failed on 36 more. Arm `forecast` is
    nearest to this. What differs: full chains, a defined-risk spread, names ranked inside one month, reports
    handled, a fitted forecast in place of trailing volatility, and the score in dollars of max loss.
  - **Item 92** (failed): realized under implied as a yes-or-no entry filter on four funds.
  - **Item 127** (failed): a name's own IV rank as an entry filter, on these names and this trade.
  - **Item 46** (one cell passed) and **57**, **77**, **78**: the average premium by fund, tenor and strike,
    never one name against another.
  - No study has read a strike against its neighbors.
- **What was seen before declaring:**
  - Item 127's verdict, and its rows for the 2016 to 2019 entries on these names: two rows, and the spread of
    its spread-trade returns inside a month, used to judge whether a study this size could find anything. No
    ranking was computed. Its entries from 2020 were not read.
  - Counts from dates only: which names hold a stored path for each monthly expiry, and how many have no
    report between entry and the 21-day exit. The floor of names a month below was chosen from those counts.
  - How far back the daily share prices reach, and the forecast itself run on them, on public prices alone:
    it foretold the variance to expiry about as well as the last 21 sessions' did. Nothing was re-tuned.

- **Names:** item 127's 28, the liquid names whose monthly paths from 2016 the store holds. Stocks: AAPL,
  AMD, AMZN, BAC, CAT, COST, CVX, DIS, GOOGL, HD, JPM, KO, MCD, MSFT, NVDA, PEP, PG, TJX, TSLA, UNH, V, WMT,
  XOM. Funds: SLV, SMH, SOXL, TLT, TQQQ. SPY, QQQ, IWM and GLD are left out, as item 127 left them out: item
  92's result on this base trade, its later years included, was seen.
- **The month:** each standard monthly expiry from 2016-03-18 to 2026-11-20 (the Thursday before a holiday
  third Friday).
- **The signal session** is the last trading session before the entry session. **The entry session** is the
  first 60 calendar days before the expiry, or the next, and none under 45 days. Everything a score uses is
  known at the signal session's close; the trade is priced at the entry session's close, so a quote that was
  only stale or wide on the signal day is not traded at.
- **The trade, the same for both arms:** a put credit spread, short the put nearest 20 delta and long the put
  nearest 10 delta below it, both picked on the signal session's chain and traded at those strikes a session
  later. Deltas are Black-76 at r = 0 off the chain's mids and parity forward (`study.chains`).
  - **Left out before ranking, counted by reason:** a stock with a report from the signal session through the
    21-day exit, or whose known report dates do not bracket
    that span (dates within ten days of each other are one report); a leg without a two-sided quote; a
    short leg wider than `core.legbars`' spread bar; a split between the
    signal session and the expiry, whose strikes the store restates; a name either arm cannot score.
  - **Not filled at the entry session** (no two-sided quote on a leg, or the short leg wider than the bar):
    the name keeps its place in the ranking and has no row, counted.
- **Management, the owner's credit-trade rules, as item 127 ran them:** half the credit; a stop when the loss
  equals the credit, or at half the max loss where that stop cannot fire; out at 21 days; read at each close;
  no rolls.

- **Arm `forecast`, the score:** the spread's credit at mid, less what the spread is worth at the forecast
  volatility, over the max loss. It is before costs: a few dollars of them is a larger share of a small max
  loss, and would sort the names by size. The trades it is judged on carry every cost.
  - **The forecast:** a pooled least-squares regression over the 28 names of the log of the variance over the
    next 42 sessions on the logs of the mean daily variance over the last 1, 5, 21 and 63 sessions, with an
    intercept. A day's variance is the squared overnight return plus the Garman-Klass variance of its open,
    high, low and close.
    - It is refitted each month on every name-session from 2012-01-01 whose 42-session target ended before the
      signal session, and turned back from logs with the mean of the exponentiated residuals.
    - Report sessions and the session after each are left out of both sides of the regression: a mean is
      over the last kept sessions. A day's variance is never taken below 1e-8.
    - Prices are on today's share basis by the kit's split calendar and two TJX splits beside it
      (2012-02-03, 2018-11-07). Dividends stay in the overnight return.
  - **From forecast to price:** the forecast daily variance times the sessions left to expiry, plus, when a
    report falls after the 21-day exit and on or before expiry, the mean squared two-session move over the
    name's last eight reports (at least four, or the name has no score). The
    square root of that total over the chain's own total (the at-the-money
    implied variance times its time) is one ratio, and every leg's own implied vol is scaled by it. So the
    name's own skew is kept, and the score speaks of the level alone.
  - **At-the-money implied vol** is the mean of the out-of-the-money put's and call's nearest the forward.
- **Arm `strike`, the score:** the spread's credit at mid, less what the spread is worth when each leg is
  priced off its neighbors, over the max loss, before costs too.
  - **The neighbors:** for each leg, the three nearest listed strikes on each side of it with two-sided
    quotes, at least two a side; the spread's other leg is never one of them. A quadratic in log strike over
    forward is fitted to their implied vols by least squares, each weighted by the inverse square of its
    bid-ask in vol (never under a cent), and read at the leg's strike. The leg's own quote is not in its fit.
  - There is no cut-off for how dear a strike must be: the score only ranks.
- **Ranking:** in each month the scored names are ordered by the arm's score; the top and bottom thirds are
  each a third of the names, rounded down, ties by symbol. A month with fewer than **9** scored names, or with
  no filled trade on either side, has no row.

- **The unit judged:** the month. A third's return is the mean over its filled trades of net over max loss.
- **The pass rule, two literals in the script; an arm passes only on both:**
  - **`RANK_RULE`, the test:** the top third's return less the bottom third's, one number a month.
    - mean above zero at one-sided **t >= 2.0**, Newey-West with lag 1, since a trade can run a few sessions
      into the next month's;
    - above zero in both time-halves, cut at entries from 2021-06-01;
    - above zero in both name-halves (`core.robustness.name_half`), ranked inside each half;
    - above zero at 1.5 times the costs;
    - above zero with each trade's entry delta, financed on its max loss, taken off.
    - Fewer than **80** months is no verdict.
  - **`RULE`, the floor:** the kit's capital, tail and delta bars on the top third alone, one row a month (its
    trades' net, max loss, bill and financed delta summed), **t >= 1.0**, at least 80 months, the tail at the
    sample's own rows a year, 10,000 resamples, seed 178, at most two years of mean net. It asks that the
    picked trades make money of their own, not only lose less than the others.
  - **Two arms:** t 2.0 is above Holm's one-sided bar for two (about 1.96), so Holm never binds.
- **Window:** one run, one read, splits `[]`.
- **Coverage floor:** a name-year below 60% of quotes two-sided or 15 strikes a chain in the store's quality
  report (`storequality.meets`) is dropped and named. More than 10% of ranked names not filled at the entry
  session is no verdict for that arm.
- **Minimum detectable effect:** `core.robustness.planned_mde`, paired, on each arm's own monthly
  differences, reported beside the verdict under the results directory. A fail then reads "no difference
  larger than that".

- **Rival explanations, each with its check:**
  - *Only high implied vol:* a ranking by at-the-money implied vol alone is reported beside both arms.
  - *Trailing volatility would do as well:* a ranking by implied over the last 21 sessions' realized vol is
    reported beside `forecast`.
  - *Funds against stocks, not the signal:* in the thin month of each quarter most of the names left are
    funds. Both arms are reported on the stocks alone, and on months with 12 or more names.
  - *Delta or a falling market:* the delta-adjusted difference is judged, and the floor has the delta bar.
  - *Stale quotes:* the entry is a session after the score; the same trades priced at the signal session are
    reported, and the gap is what a stale quote would have faked.
  - *The result only sorts by costs:* they are out of the score, but a few dollars is still a larger share of
    a cheap name's small max loss in the result. A ranking by costs over max loss alone is reported beside
    both arms, and each arm's difference before costs.
  - *Costs:* fees and slippage on every leg both ways, and 1.5 times them in the test.
  - *One crash:* both arms reported without entries from 2020-02 to 2020-04.
- **Reported, never judged:** the middle third, so a smooth order can be told from one odd third; the rank
  correlation of score and return each month; entries from 2020 alone, which item 127 did not read; each
  name, each year and each VIX band; exits by kind; months with a report priced into the forecast apart; the
  trades held to settlement; the forecast's own error against implied vol's; costs at 2 times; how often the
  two arms pick the same names.
- **Direction is a control here, not an arm.** No drift enters either score. Items 1, 94 and 172 tested entry
  signals with a direction and failed.
- **Robustness (B13), beside a pass and never used to re-choose:** quarters and halves in place of thirds;
  the forecast without its 1-session and without its 63-session term; two and four neighbors a side;
  `cost_stress`; `drawdown_range`; `long_run`.
- **Declared limits (B11):**
  - The names are a list of 2026 (hindsight); ranking inside a month softens that, and does not remove it.
  - The 2016 to 2019 entries on these names were read by item 127 for another question.
  - Report dates are the actual ones, where a trader would have had an estimate.
  - Closes only: a stop is taken at the close past its level. Early assignment is not modelled.
  - A quarter's thin month ranks about nine names, so its thirds are about three.
  - Choosing a different strike on the same name, in place of a different name, is not tested.
- **Forward check:** a pass declares its paper arm's forward block before that arm trades.
- **Data:** the vendor's end-of-day chains, nearly all stored (`plan` requests the few that are not), the
  technicals history store's daily prices, and report dates from Yahoo joined with Dolt's.
  `plan` reads the prices and the report dates once into the results folder, and their hashes go in the
  result's `files`. The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **An arm passes:** the credit-spread screener is proposed to show and order by that arm's score, marked as
    tested, with a paper arm taking the top third under a forward check.
  - **Both fail or no verdict:** the screeners show no "edge" figure built from implied vol against a forecast
    or a fitted curve, and the credit-spread list keeps its "no tested edge" note.

```register-row
{
  "title": "Which monthly put spread is dear against the others: names ranked by a volatility forecast, and by strikes priced above their neighbors",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "monthly",
  "measure": "per monthly expiry, the mean net over max loss of the 20/10-delta put credit spreads in the top third of 28 liquid names less the bottom third's, ranked at the close before entry by expected profit before costs over max loss, priced at a pooled volatility forecast (arm forecast) or at each leg's neighboring strikes (arm strike); entered 60 days out, managed by the owner's credit-trade rules, no report before the 21-day exit, net of core's fees and the suite's slippage model",
  "expected": "a fail is likelier than a pass: implied-over-realized and IV-rank filters failed, and a gap between neighboring strikes may be smaller than the bid-ask",
  "sample": "one run, expiries 2016-03-18 to 2026-11-20, no split, judged once; at most 129 months; a month needs 9 scored names; < 80 months = no verdict; > 10% of ranked names not filled = no verdict; item 127 read the 2016-2019 entries for another question",
  "rule": "RANK_RULE per arm: monthly top-third less bottom-third return on max loss, one-sided Newey-West (lag 1) t >= 2.0, above zero in both time-halves (cut 2021-06-01) and name-halves, at 1.5x costs and net of financed entry delta; RULE (the floor) on the top third, one row a month: the kit's capital, tail and delta bars, t bar 1.0, min 80 months, tail a year at the sample's rate, 10,000 resamples, seed 178, at most two years of mean net (max_ratio 2.0); a pass needs both",
  "mechanism": "the average premium is taken back by moves that hit every name at once; the dearest spreads set against the cheapest of the same month keep the pricing and drop much of that move",
  "card": {
    "purpose": "Find out whether the credit-spread screener can rank spreads by a real pricing edge instead of by implied vol or probability of profit.",
    "hypothesis": "In the same month, the put spreads that look dearest against a volatility forecast, or against their neighboring strikes, earn more on their max loss than the ones that look cheapest.",
    "hope": "At least one of the two rankings separates good spreads from poor ones in both halves of the years and of the names, and its top third makes money beyond its delta.",
    "if_pass": "The credit-spread screener is proposed to order its rows by the passing score, marked as tested, and a paper arm of the automations module takes its top third under a forward check.",
    "if_fail": "The screeners show no edge figure built from implied vol against a forecast or a fitted curve, and the credit-spread list keeps its no tested edge note."
  },
  "rivals": [
    {"explanation": "the score only picks high implied vol", "check": "a ranking by at-the-money implied vol alone is reported beside both arms"},
    {"explanation": "trailing volatility would rank as well as the forecast", "check": "a ranking by implied over the last 21 sessions' realized vol is reported beside"},
    {"explanation": "funds against stocks, not the signal", "check": "both arms reported on the stocks alone and on months with 12 or more names"},
    {"explanation": "delta: the top third leans further into the market", "check": "the difference net of each trade's financed entry delta must be above zero; the floor has the delta bar"},
    {"explanation": "a stale or wide quote looks like a dear strike", "check": "the trade is priced a session after the score; the same trades at the signal session are reported beside"},
    {"explanation": "the result only sorts by costs over max loss", "check": "the score is before costs; a ranking by costs over max loss alone, and each arm's difference before costs, are reported beside"},
    {"explanation": "costs", "check": "core's fees and the slippage model on every leg both ways; the difference must hold at 1.5 times them"},
    {"explanation": "one crash and its rebound", "check": "both arms reported without 2020-02 to 2020-04; the tail bar"},
    {"explanation": "a few names decide it", "check": "both name-halves must agree; every name reported"}
  ],
  "scripts": [
    "packages/backtest/scripts/relative_value_spreads_item178.py"
  ],
  "tests": [
    "packages/backtest/tests/test_relative_value_spreads_item178_script.py"
  ],
  "results": []
}
```
