# 164. A weekly SPY put credit spread with a put calendar at its short strike: does the calendar cut the tail more than it costs?

*Source: the user, 2026-12-12, choosing among short-vega books paired with a long-vega hedge (item 137
was the first). The owner's calls of 2026-12-17: one run from 2020 on the full set's stores, both short
strikes as arms (the user's 2:1 credit rule and a 0.20 delta short), the calendar at the short strike,
judged by item 137's test. Declared before any price is read for it; only the calendar was read.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names none rejected. The test is
**item 137**'s (tail per dollar at risk, hedged over unhedged), from **item 109**'s statistic. No study
has read a SPY put spread with a calendar beside it. **Item 91** read a SPY call calendar on its own
(60/90 days, not a hedge).

- **Question:** does a SPY put calendar at the short strike, opened beside a weekly $5 put credit
  spread, leave the pair with a tail per dollar at risk at least a fifth smaller than the spread
  alone, while the pair still earns over the bill on the buying power it holds?
- **Where the edge would live:** the spread is short vega and loses when SPY falls through its short
  strike in the week. The calendar is long vega at that same strike: its back month gains when
  volatility rises on a fall, and its value peaks when SPY ends the week at the strike. **What would
  falsify it:** the pair's tail per dollar at risk is not a fifth smaller (the calendar loses too on a
  fall well through the strike, since the short front put goes deep in the money), or the pair's
  weekly net less the bill is not above zero (the calendar's debit and costs eat the spread's
  credit).
- **The spread:** each week, at the close of its first full session (a holiday or an early close
  skipped to the next), one SPY put credit spread on the week's last expiry (Friday, or Thursday when
  Friday is a holiday), $5 wide, held to expiry and settled at intrinsic off the expiry close's parity
  forward. Two arms by the short strike, both read from the entry chain:
  - **`2to1`:** the out-of-the-money short whose spread's mid credit is nearest a third of the width
    (the user's 2:1 rule), the nearer the money on a tie;
  - **`d20`:** the short nearest -0.20 delta (Black-76 off the parity forward, the kit's `Chain`).
- **The calendar:** opened at the same close at the spread's short strike: sell that week's put, buy
  the same strike on the standard monthly 21 to 56 days out, the nearest 35 (the earlier on a tie;
  35 days wide, so every week has one). At the week's expiry the front put settles at intrinsic and
  the back put is sold at the close's mid. One calendar per spread, whatever its debit.
- **The books:** per arm, the spread alone and the spread with its calendar (`2to1+cal`,
  `d20+cal`), one row per week. At risk: the spread's width less its credit, plus the calendar's
  debit.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid); no fee at expiry. 1.5 and 2 times the costs and the
  quarter-spread fill reported beside.
- **Window:** one run from 2020-01-02 (the first week the full set's SPY chains reach) to the last
  week that has expired. The data starts in 2020, so there is no design part: splits `[]`, judged
  once.
- **Pass-or-fail rule** (`FORECAST_RULE` in the script), for each hedged arm, both must hold:
  - **The tail:** `tail_ratio`, the hedged book's expected shortfall at 5% of weekly net over its
    mean dollars at risk, divided by the same for the spread alone on the same weeks, at most 0.80,
    with log `tail_ratio` under zero at t of at least 2 by a stationary block bootstrap over weeks in
    order (mean block 4 weeks, 10,000 draws, seed 164, both books drawn on the same weeks), and Holm
    across the two arms at 0.05.
  - **The cost:** the hedged book passes the kit's capital bar on the weekly rows (its net less the
    3-month bill on its dollars at risk above zero at t bar 2).
  - At least 100 weeks, and at least three weeks in which the spread lost its whole width, or no
    verdict. More than 10% of weeks unpriced (no spread on the chain) or more than 10% of priced
    weeks without a calendar is no verdict.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% two-sided, 15 strikes a
  side) opens nothing that week, counted as unpriced.
- **Minimum detectable effect:** about 350 weeks put about 18 in the 5% tail; taking item 109's
  standard error of a log tail ratio (0.12), the test detects a cut of about a fifth, the 0.80 floor.
  The measured standard error is reported locally.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** each arm's spread alone and each stress on the capital bar; the
  stresses' tail ratios; each year; the worst ten weeks of each book; the calendar's median debit and
  the share of weeks it is over $300 (the user's debit cap); the weeks unpriced or unhedged, and why.
- **Declared limits (B11):** both books are read at the entry and expiry closes only, so a week's
  low is not seen; SPY is American and settles in shares, so an early assignment of the short put is
  not modelled, and settlement is at intrinsic off the closing forward, not the official close; the
  `d20` spread risks more than the user's $350 cap a spread, and the calendar can cost more than the
  $300 debit cap, both reported, neither enforced.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the SPY end-of-day chains, two paths a week (the week's expiry and the back monthly, from
  the entry through the week's expiry), written by `plan`; a 20-path sample and its smoke, the fetch,
  the study. The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in automations for the passing pair, at a declared boundary, with its
    forward check.
  - **A fail or no verdict:** the put calendar is closed as a hedge for a weekly put spread.

```register-row
{
  "title": "A weekly SPY put credit spread with a put calendar at its short strike: does the calendar cut the tail more than it costs?",
  "legacy": false,
  "setup": "portfolio-caps",
  "side": "bull",
  "structure": "put-credit-spread",
  "window": "weekly",
  "measure": "per week, a $5 SPY put credit spread on the week's expiry held to expiry (two arms: the short at a 2:1 credit, and at -0.20 delta) alone against the same plus a put calendar at the short strike (the week's put sold, the monthly 21-56 days out nearest 35 bought, closed at the week's expiry), net of core's fees and the suite's slippage model; the tail as expected shortfall at 5% of weekly net over mean dollars at risk, hedged over alone",
  "expected": "the calendar gains on volatility rising as SPY falls toward the short strike, so the pair's tail per dollar at risk is a fifth smaller while its net still clears the bill",
  "sample": "one run from 2020-01-02 to the last expired week on the full set's SPY end-of-day chains, no design part (the data starts in 2020), judged once; < 100 weeks, < 3 weeks with the spread's whole width lost, > 10% of weeks unpriced or > 10% unhedged = no verdict",
  "rule": "FORECAST_RULE: splits [], per hedged arm tail_ratio (ES 5% of weekly net over mean at-risk, hedged over alone) <= 0.80 with log ratio < 0 at t >= 2 by stationary block bootstrap (block 4 weeks, 10,000 draws, seed 164), Holm across 2 arms at 0.05, and the hedged book's capital bar at t bar 2 on the weekly rows; min 100 weeks",
  "mechanism": "a put credit spread is short vega and loses on a fall through its short strike; a put calendar at that strike is long vega and is worth most with SPY at the strike, so it pays on the falls with rising volatility that carry the spread's losses",
  "card": {
    "purpose": "Find out whether a put calendar at the short strike makes a weekly SPY put spread's worst weeks smaller for the money it ties up, without eating its income.",
    "hypothesis": "A weekly SPY put credit spread with a put calendar at its short strike holds a tail per dollar at risk a fifth smaller than the spread alone, and still earns over the bill.",
    "hope": "The calendar pays on the weeks SPY falls toward the short strike with volatility rising, and costs little in the quiet weeks.",
    "if_pass": "A paper arm for the passing pair runs in automations, at a declared boundary with a forward check.",
    "if_fail": "The put calendar is closed as a hedge for a weekly put spread."
  },
  "rivals": [
    {"explanation": "a smaller book, not a hedge: adding the calendar's debit to the dollars at risk lowers the tail per dollar without hedging anything", "check": "the worst ten weeks of each book are reported side by side, and the capital bar is on the same dollars at risk"},
    {"explanation": "the calendar loses too on a fall well through the strike", "check": "the tail is the pair's whole weekly net, so a week both lose counts against it"},
    {"explanation": "one crash decides it", "check": "at least three weeks with the spread's whole width lost, or no verdict; each year reported beside"},
    {"explanation": "costs: the pair pays four legs a week", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs and the quarter fill reported"},
    {"explanation": "two arms, one picked after the fact", "check": "both judged, Holm across them"}
  ],
  "scripts": [
    "packages/backtest/scripts/spy_spread_calendar_item164.py"
  ],
  "tests": [
    "packages/backtest/tests/test_spy_spread_calendar_item164_script.py"
  ],
  "results": []
}
```
