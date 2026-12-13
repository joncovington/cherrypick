# 110. A put spread sold into the weekend: is it paid for the closure, or only for the index's drift?

*Source: a public interview the user shared on 2026-11-29 (credited in strategy-sources.md). The guest
builds a strategy by naming a "profit mechanism" first and choosing a structure last. His worked
example is SPX over the weekend. The index is closed from Friday's close to Monday's open, so
protection sold across that span should be rich. A straddle or condor lost on its call side "all the
time" because the market drifts up, so he moved to puts only. His trade: on Friday near the close, sell
the 40-delta SPX put expiring Monday and buy the put 25 points under it. Let it expire, or take it down
early on Monday. He chose 40 delta on a plateau and called the width "a risk dial". He says crossing
the bid-ask on entry and exit takes most of the return, so his own figures are at mid. He shows no
comparison against simply holding the index over the same span, though the trade is long the index. The
transcript was read in scratch and deleted after this was written. Declared here before any of it is
computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this setup,
side, structure and window. The nearest closed evidence:
- **Item 22** (failed) sold a 10-delta SPX condor across every 1DTE night from the same store, both
  windows read. Its nets by closure kind flipped sign between windows, and its note asks any return to
  the overnight SPX premium for a new mechanism, not a new delta or wing.
- **Items 77 and 78** (failed) sold a weekly index put and put spread, judged on the three bars.
- **Item 19** (failed) bought the other side of the same nights.

**This item's mechanism is not item 22's:** the weekend closure premium plus put skew, held one-sided,
judged net of the drift it carries. The delta bar is the user's control: each trade against the spread's
own entry delta held in the index over the same span, financed on the same capital. Item 22 read these
sessions, so **any pass is provisional**, and the split is item 22's own.

- **Question:** does a 40-delta SPX put spread sold at Friday's close, through the weekend, earn on its
  capital after costs, and beyond what the same delta held in the index earns over the same span?
- **Where the edge would live:** the **premium**, in one place: the weekend share of a one-session put's
  time value, priced as if the closure traded, plus put skew. **Not** the drift: the delta bar takes
  that out.
- **The entries:** every session D from 2022-05-16 through 2026-10-23 in `SPX-time-warp.db` whose
  closure to the next trading day E spans a Saturday: a Friday, or the Thursday before a Friday holiday.
  E is the expiry, so D is the last session before it. Early-close sessions are left out: the day after
  Thanksgiving is a Friday every year, and new entries are never made on a 13:00 close. A count of the
  store's sessions by the calendar alone, with no price read, gives 134 entries before the split and 93
  after it.
- **The structure (his, nothing tuned):**
  - At **15:50 ET** on D, from D's 15:50 one-minute quote: sell the SPXW put expiring E whose delta is
    nearest **−0.40** among the two-sided puts below spot. Buy the put **25** points under it. One
    spread.
  - Both legs must be quoted two-sided, and the credit must lie between zero and the width. An entry
    failing either is skipped and counted.
  - No stop and no adjustment.
- **Two arms, Holm-adjusted together:**
  - **`settle`:** held to E's official close and cash-settled. His trade as he states it.
  - **`buyback_0935`:** bought back at E's 09:35 mark (the first of 09:35 to 09:50 quoting both legs). The
    closure alone, his "take it down early on Monday".
  - Holm's step-down at 0.05 runs on each arm's design p, the larger of its capital and delta p. An arm
    the kit passes but Holm refuses fails, and its holdout is not read.
- **Costs and fills:** the verdict fill since 2026-11-07. Mid, less core's slippage (`fees.slippage_dollars`,
  an eighth of each leg's bid-ask, capped at its share of the mid), on each fill. Core's fee schedule:
  $1.00 a contract to open, the index exchange and regulatory fees on every leg, none to close, $5 per
  in-the-money leg at settlement. The script states its costs config, so the home config cannot move a
  verdict.
- **What each trade carries to the kit:**
  - its net in whole-position dollars;
  - its buying power, the width less the credit;
  - calendar days from D to E;
  - the Treasury 3-month yield before D as the bill;
  - its **financed delta**, the control: the spread's entry delta in index shares, from each leg's
    quoted delta, times the index's move from D's 15:50 spot to the arm's exit, plus the bill on the
    same capital. The exit is E's close for `settle` and the underlying at the buy-back mark for
    `buyback_0935`.
- **The rule (`RULE`):** the kit's three bars on each arm over one run, cut at **2025-01-01**: capital,
  tail and delta, t bar 2. Fewer than 100 design trades or 50 holdout trades is no verdict. The tail bar
  is a year of trades at the sample's own rate, 10,000 resamples, seed 110. The holdout is read only
  after a design pass, Holm included. A pass needs every bar in every part read.
- **Coverage floor:** per arm, a part where more than 10% of its weekend entries could not be priced for
  that arm is no verdict for it, and the parts after it are not read. An entry skipped whole counts
  against both arms; a morning with no buy-back quote counts against `buyback_0935` alone. A leg without
  a quoted delta skips the entry, since the control needs it. The store holds every weekend entry in the
  window, and the 09:35 mark quotes a 40-delta spread on each of them; neither fact needs a price read.
- **Minimum detectable effect:** a trade keeps at most its credit and loses at most its width. Assuming
  the excess over the financed delta spreads about $900 a trade, 134 design trades detect about $220 a
  trade at the t bar with 80% power. The run reports `planned_mde` from its own trades.
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm by year, by closure length (three days or longer), and by VIX band at D−1's close;
  - the five worst entries, each with its financed delta;
  - the mean financed delta beside the mean net;
  - the working fill (halfway to the touch) and mid beside the verdict fill;
  - 1.5× and 2× costs;
  - neighbours, never used to re-choose a setting: 0.30 and 0.50 delta, 15 and 50 wide, 15:45 and
    15:55 entries;
  - the **weeknight placebo**: the same rule on every closure without a Saturday. A premium that lives
    in the weekend should show there and not here.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose. **Check:** the delta bar.
  - *Any night pays, not the weekend:* **Check:** the weeknight placebo is reported beside the verdict.
  - *A calm span:* **Check:** the holdout holds April 2025's weekend gap; results by VIX band and year
    are reported.
  - *The tail:* a few weekends decide it. **Check:** the tail bar, and the five worst entries.
  - *Fills:* a near-the-money one-session spread is quoted a few ticks wide at the close. **Check:**
    the verdict fill concedes slippage; the working fill is reported beside it.
  - *A chosen setting:* **Check:** the delta, width and entry time are his, and their neighbours are
    reported, not judged.
- **Declared limits:**
  - The financed delta takes the spot as the forward over three or four days; the dividend and carry
    over a weekend are small, and the bill on the capital is in it.
  - Each arm's days are calendar days to E, so the bill runs a few hours long on `buyback_0935`.
  - A position is never open past E. A settlement close missing from `SPX-60s.db` skips the entry,
    counted.
  - The sample is small for a short with a fat left tail. A no-verdict result reads "no edge larger
    than the run's MDE".
- **Data and results:** `packages/backtest/scripts/weekend_put_spread_item110.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten entries, then the study). It reads only
  `SPX-time-warp.db`, `SPX-60s.db`'s daily closes, Cboe's VIX closes and the Treasury curve. Licensed:
  results stay under `~/.cherrypick/data/backtest/results/research/item110/`, and this plan records the
  verdict without figures.
- **Decides:**
  - **A pass (provisional):** a weekend put spread earns beyond its delta. It becomes a proposal, not an
    arm: a paper arm with a declared forward check, and the XSP version sized to the 2:1 rule, since a
    25-point SPX spread risks several times the per-trade cap.
  - **A fail or no verdict:** what the spread earns is the drift, or it does not earn at all. With item
    22 this closes the one-session SPX premium on both its two-sided and its one-sided forms. A return
    to it needs a new mechanism.
- **Result (2026-11-30): failed, both arms, by the declared rule.** The holdout was not read for the
  verdict.
  - `settle` passed the capital and delta bars in design and failed the tail bar alone: a bad year's
    drawdown outweighs a year's net.
  - `buyback_0935` failed all three bars. Bought back on the morning, it earns no more than its own
    delta held in the index.
  - The fail branch above applies: the one-session SPX premium is closed in both its forms.
  - **No clean holdout is left.** The first run's reported breakdowns (by year, VIX band and closure
    length) covered every entry, the 2025–26 holdout included, and they were read. Reports now cover
    only the parts each arm's verdict read. A return to this idea has no unseen data in this store.

```register-row
{
  "title": "A put spread sold into the weekend: is it paid for the closure, or only for the index's drift?",
  "legacy": false,
  "setup": "close-to-next-session",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "overnight",
  "measure": "SPXW put spread expiring the next session, short nearest -0.40 below spot, long 25 points under, sold 15:50 on each session whose closure spans a Saturday (early closes left out), 2022-05-16 to 2026-10-23; settled at E's close or bought back at E's 09:35; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index over the same span",
  "sample": "one run cut at 2025-01-01 (item 22's split); < 100 design or < 50 holdout trades = no verdict; > 10% of a part's weekend entries unpriced for an arm = no verdict for that arm; any pass provisional (item 22 read these sessions)",
  "rule": "RULE: the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 110; Holm at 0.05 across the two arms on each design part's larger of capital and delta p; holdout read only after a design pass",
  "mechanism": "options are priced on calendar time, so the weekend closure and put skew make a one-session put rich beyond the drift a short put spread is long",
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index",
      "check": "the delta bar against the financed entry delta"
    },
    {
      "explanation": "any night pays, not the weekend",
      "check": "the same rule on weeknight closures reported"
    },
    {
      "explanation": "a calm span",
      "check": "holdout holds April 2025; by VIX band and year reported"
    },
    {
      "explanation": "a few weekends decide it",
      "check": "the tail bar; the five worst entries reported"
    },
    {
      "explanation": "fills at the close",
      "check": "slippage in the verdict fill; working fill reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/weekend_put_spread_item110.py"
  ],
  "tests": [
    "packages/backtest/tests/test_weekend_put_spread_item110_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```
