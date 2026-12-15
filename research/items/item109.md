# 109. The book's caps on one income rule's trades: does each cut the tail more than it cuts the size?

Declared 2026-11-22, before any outcome of it is computed. manage reads the whole account against
caps: theta per day as a share of net liq (`portfolio.theta`, 0.3% shipped), the spreads' max loss
(`portfolio.buying_power`'s `spread_risk`, 35%), a fall with vol up (`portfolio.stress`, SPY −20% and
IVs +10 points losing at most 20%), a vol spike (`portfolio.vol_expansion`, SPY −5% and IVs +10 losing
at most 10%) and one expiry (`portfolio.expiry_concentration`, 20%). Each is graded `practice` or
`ours`. The 2026-11-22 literature pass found no published test of any of them, only support for the
ideas behind some (manage README's outside-evidence column). This item tests them on our own chain
history. `cherrypick hypotheses --similar` names no rejected look-alike. The nearest rows, 77, 84 and
85, judged single rules under the three bars, never a book's caps. It is a **`portfolio-caps`** item.

- **Question:** run one income rule as a book, admitting each candidate only while the book stays
  inside a cap. Is the book's tail, per dollar it holds at risk, smaller than the uncapped book's?
- **Why per dollar at risk:** any cap shrinks a book, and a smaller book loses less. That is the
  size choice, which a smaller per-trade risk would make just as well. A cap earns its place only if
  it holds less risk when the tail is coming, or sheds the trades the tail hits. The buying-power
  caps limit size alone and are expected to fail this test: their reading is the calibration table
  below, which says what each cap would have cost and spared.
- **The candidate stream:** the underlyings in `eod_chains.db` with at least 90% of the standard
  monthlies from 2016-02 through 2019-12 stored on every session 45 to 20 days out. Leveraged funds
  and the cash-settled indexes are left out. The bar was set from coverage counts alone, with no price
  read: on 2026-11-22 it keeps six funds (SPY, QQQ, IWM, GLD, TLT, SLV) and 23 stocks. A kept name's
  cycle with a gap offers nothing that cycle. On the first stored
  session at or under 45 calendar days to each standard monthly (none if that session is under 38
  days), each underlying offers one **iron condor**: shorts at the listed strikes nearest 0.20 delta
  each side (Black-76 at r = 0 off each mid and the chain's parity forward, the study kit's `Chain`),
  and both wings one width, the listed width bringing the credit at mid nearest a third of it (the
  user's 2:1 standard), searched from 1% to 10% of spot. If that credit is under 15% or over 45% of
  the width, the underlying offers nothing that cycle. The floor is below the 2:1 standard on purpose:
  on a sample of entry chains (structure only, no exit or P&L read), many 20-delta stock condors fell
  short of a quarter of their width even at the narrowest listed width, and a floor at a quarter
  dropped a large share of them (the counts are in the item's local results folder). This item asks
  about caps, which want a full stream. A name with a report inside the condor's life still offers
  it, as manage's rules allow.
- **Management:** manage's shipped credit rules (`DEFAULT_RULES` on the declaration date, imported
  from `cherrypick.manage.rules`, never copied): take profit at half the credit, the stop at a loss of
  one credit, and out at 21 days, on daily closes. Fills at mid less the declared slippage, with costs
  from core.
- **The book:** net liq starts at $100,000 and is marked daily at mid. Each trade is sized to manage's
  per-trade risk (`risk.max_risk_pct`, 2% of net liq at entry, whole contracts). A session's
  candidates are admitted richest first (credit over width, ties by symbol), each only if the book
  with it stays inside the arm's cap. A trade is never closed to make room: caps gate entries only, as
  manage's do.
- **The cap figures are manage's own:** the stress and vol-expansion P&L from
  `cherrypick.manage.portfolio.book_pnl` (term-weighted, as `portfolio.stress` and
  `portfolio.vol_expansion` call it), theta from its `leg_greeks`, and every cap's value from
  `cherrypick.manage.rules.DEFAULT_RULES`, imported, never copied. The script refuses to run if any
  shipped value differs from this declaration. Two inputs are the study's, since history has no
  broker: each name's beta is its OLS beta to SPY over the 252 daily returns before the session, on
  the suite's stored daily closes, a fall over 45% in one day taken as a split and left out (the live
  rule reads the broker's); and each leg's IV comes from its own mid, carried from the last session
  that quoted it.
- **The arms (each judged against `none`):**
  - `none`: no book cap, only the per-trade size;
  - `bp25`, `bp35`, `bp50`: the spreads' max loss at most 25%, 35% or 50% of net liq;
  - `theta3`, `theta5`: theta (without legs 2 days or less from expiry, as manage reads it) at most
    0.3% or 0.5% of net liq a day;
  - `stress20`: SPY −20% (each name by beta) with IVs +10 points term-weighted, losing at most 20%;
  - `volexp10`: SPY −5% with IVs +10 points, losing at most 10%;
  - `expiry20`: one expiry's trades able to lose at most 20%;
  - `all`: every cap above at its shipped value together (`bp35`, `theta3`, `stress20`, `volexp10`,
    `expiry20`).
- **The statistic:** `tail_ratio`, the arm's expected shortfall at 5% of weekly (last session to last
  session) net-liq returns over its mean spread risk as a share of net liq, divided by the same for `none`. Its
  standard error comes from a stationary block bootstrap over weeks in order (mean block 4 weeks,
  10,000 draws, seed 109), both books drawn on the same weeks.
- **Windows:** one run from 2016-01-04, cut at **2021-01-01** (design before, holdout from). The design
  part holds the February 2018 volatility crash, the late-2018 fall and March 2020. The holdout holds
  2022 and April 2025.
- **The rule (`RULE`), each arm against `none`, Holm across the nine arms:**
  - **Design:** `tail_ratio` at most 0.80, with log `tail_ratio` under zero at Holm-adjusted t of at
    least 2. An arm whose tail passes still fails if its mean weekly return per dollar at risk is
    below `none`'s at t ≤ −2: a cap that sheds the tail by shedding the return is not a tail control.
  - **Holdout:** `tail_ratio` below 1.
  - An arm with fewer than 100 trades in a part, or whose cap refused an entry on fewer than three
    sessions in it (a cap that does not bind is the uncapped book), is no verdict for that part, with
    the counts reported.
- **Minimum detectable effect:** about 260 design weeks put 13 in the 5% tail, and most come from two
  episodes, so the standard error of a log tail ratio is assumed near 0.12. The design detects a cut
  of about a fifth, which is the 0.80 floor. The run reports the measured standard error. A fail reads
  "no cut that large", and with this few crises that is the most any answer can say.
- **Reported, never judged (the calibration table):** for each arm and part, net return, worst
  drawdown and its length, worst week, expected shortfall, mean and peak spread risk, the share of
  sessions the cap bound, and each named episode's drawdown (2018-02, 2018-Q4, 2020-03, 2022, 2025-04).
  Also: `none` scaled down to each arm's mean spread risk, so a cap is set beside plain smaller
  sizing; `none` and `all` admitting in symbol order; `stress20`, `volexp10` and `all` on a 756-return
  (three-year) beta; and an earnings arm (`earnings10`, the 10% cap, from 2020 against `none` from
  2020), read for item 108.
- **Rival explanations, each with its check:**
  - *A cap only shrinks the book:* the ratio is per dollar at risk, and scaled-down `none` is
    reported beside it.
  - *One crisis decides it:* episode drawdowns are reported apart, and the holdout is read on its own
    crises.
  - *The order of admission picks the trades:* the order is fixed before the run; symbol order is
    reported in its place.
  - *Our beta is not the broker's:* reported on the name's three-year beta in its place.
- **Declared limits:** 2008 is not in our chains, so the worst crash the caps are meant for is
  missing; the declared episodes are smaller ones. Daily closes miss intraday gaps. One rule's
  condors stand in for a book of mixed trades; a book of calendars or diagonals carries vega the
  other way, and is not tested. The universe is our stored names, picked by coverage. A pass is
  evidence about these caps on this kind of book, not a calibrated number for every account.
- **Data and results:** `packages/backtest/scripts/book_caps_item109.py plan` (coverage, the chain
  paths, the report dates from Dolt), a `smoke` on four names through 2016, a fetch of any session
  still missing from 2021 on (the subscription serves end-of-day chains from then; older gaps stay
  gaps), then `study`, queued with `run.py queue-chain`. The study writes every candidate per contract
  (`candidates.json`, item 108's input). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item109/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass for an arm:** that cap does more than size the book. Its rule is graded `tested`, and
    its number can be set from the calibration table as a change on its own.
  - **A fail or no verdict:** the cap is a size choice, not a tail control. It stays `ours` or
    `practice`. The calibration table says what each level would have cost and spared, which is what
    a size choice should be made from.

```register-row
{
  "title": "The book's caps on one income rule's trades: does each cut the tail more than it cuts the size?",
  "legacy": false,
  "setup": "portfolio-caps",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "one 45-day 20-delta condor rule on 29 stored names run as a $100,000 book at 2% risk a trade, each arm admitting only inside its cap (spread risk 25/35/50%, theta 0.3/0.5%, stress 20%, vol expansion 10%, one expiry 20%, all shipped caps); weekly net-liq returns",
  "expected": "a cap cuts the 5% expected shortfall per dollar at risk by at least a fifth against the uncapped book",
  "sample": "one run 2016-01 to 2026-11 cut at 2021-01-01; < 100 trades in a part or a cap binding on < 3 sessions = no verdict for that part",
  "rule": "RULE: per arm against none, Holm across nine arms: design tail_ratio <= 0.80 with log ratio t >= 2 (stationary block bootstrap over weeks, mean block 4, 10,000 draws, seed 109), and return per dollar at risk not below none's at t <= -2; holdout, read only after a design pass, tail_ratio < 1",
  "mechanism": "a cap that reads the book's greeks or scenarios holds less risk when the tail is coming than a cap on size alone",
  "rivals": [
    {
      "explanation": "a cap only shrinks the book",
      "check": "per dollar at risk; scaled none reported"
    },
    {
      "explanation": "one crisis decides it",
      "check": "episodes reported apart; holdout on its own crises"
    },
    {
      "explanation": "the admission order picks the trades",
      "check": "symbol order reported"
    },
    {
      "explanation": "our beta is not the broker's",
      "check": "three-year beta reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/book_caps_item109.py"
  ],
  "tests": [
    "packages/backtest/tests/test_book_caps_item109_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```
