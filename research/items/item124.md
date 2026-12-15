# 124. Item 123's put spread sold only when the prior session's VIX closed above 18, on sessions no study has read

*Source: the user, 2026-12-07, after item 123 failed and its VIX-band reading (reported, never judged)
showed the low band earning least. The user's calls the same day: judge the filter on the store's
unread 2020 to 2022 same-day sessions, trade only above MEIC's low band (D-1's Cboe close above 18),
and keep all four of item 123's exits. Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this
setup and structure. Near it, by hand:
- **Item 123** (failed) is this trade on every session. Its fail branch named a filter on which
  sessions to sell as the next mechanism, and said its own band reading could not choose the band.
  The floor here was chosen after that reading, so it is judged only on sessions that reading never
  touched.
- **Item 122** (failed) is the trade at 10:00 with profit targets.
- **Item 78** (failed) sold a weekly index put spread on the three bars.

**Why this is not item 123 again.** The trade, strike, width, exits and costs are item 123's
unchanged; only the sessions differ. Item 123 read 2022-05-16 to 2026-12-04, and the band it points to
was seen there. This item judges the filter on the same-day sessions before that window, which the
store holds and no study has read: items 122 and 123 are the only studies on `SPX-60s-full.db`, and
both start on 2022-05-16.

- **Question:** when Cboe's VIX closed above 18 the session before, does item 123's $20-wide SPX 0DTE
  put spread, sold at 14:00 ET at 0.85 of the 14:00 straddle, earn on its capital after costs and
  beyond what its own delta held in the index earns from 14:00 to its exit? Held to the close, or
  stopped at a loss of one, two or three credits?
- **Where the edge would live:** the **late-session variance premium** on the put side when implied
  volatility is high enough that the straddle overprices the last two hours, with the low-VIX
  sessions, where the credit is thin against the costs, left out. **Not** the drift: the delta bar
  takes that out.
- **The sessions:** every regular full session from 2020-01-02 through 2022-05-13 (early closes left
  out; half days are not traded) on which the store lists a same-day SPXW expiry. Most Tuesdays and
  Thursdays in the span listed none; the store's `vendor_unlisted_days` decides, and a day it records
  is not a session and is not counted as a skip.
- **The filter:** a session is traded only when Cboe's VIX close on the trading day before it is
  above 18, the top of MEIC's low band. The close is known before the entry. A session at or below
  18, or without a prior close, is set aside, counted, and never a skip.
- **The entry, expected move and structure:** item 123's. The 14:00 ET sample of the same-day
  expiry; 0.85 of the at-the-money straddle at mid; sell the highest two-sided put at or below spot
  less the expected move and buy the put **20** points under it. The long must be two-sided, both legs
  must carry a delta, and the credit must lie between zero and the width; an entry failing any of
  these is skipped and counted.
- **Four arms on the same entries, item 123's, Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled.
  - **`stop1`**, **`stop2`** and **`stop3`:** bought back at the first minute from 14:01 through
    15:59 whose buy-back mid is at least 2, 3 or 4 times the entry credit, both legs two-sided: a loss
    of one, two or three credits before costs. Held to the close otherwise.
  - Holm's step-down at 0.05 runs on each arm's p, the larger of its capital and delta p. An arm the
    kit passes but Holm refuses fails.
- **Costs and fills:** item 123's. The verdict fill is mid less core's slippage
  (`fees.slippage_dollars`) on each fill, the stop's buy-back included, with core's fee schedule. The
  script states its costs config, so the home config cannot move a verdict.
- **What each trade carries to the kit:** item 123's: net in whole-position dollars, the width less
  the credit as buying power, one day held, the Treasury 3-month yield as the bill, and the financed
  entry delta from the 14:00 spot to the arm's exit as the control.
- **Windows (the suite's split):** every judged session is after the 2020-01-01 split, so this
  study has **no design part**. Holdout, judged once, on one run: `splits: []`. Item 123's sessions
  (2022-05-16 to 2026-12-04) are replayed in the same run under the same filter and reported beside the
  verdict, never judged.
- **The rule (`RULE`):** the kit's three bars on each arm over the one part: capital, tail and
  delta, t bar 2. Fewer than 100 trades is no verdict. The tail bar is a year of trades at the
  sample's own rate, 10,000 resamples, seed 124. A pass needs every bar, Holm included.
- **Coverage floor:** per arm, a part where more than 10% of its traded sessions could not be priced
  is no verdict for it. A session skipped whole counts against every arm. Sessions the filter sets
  aside and days with no same-day expiry are not in the count.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - how many sessions the filter set aside, and why;
  - each arm's sessions, mean net, win share, mean credit, mean expected move and stops, by year
    (the kit's long run);
  - each stop arm less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - each arm by MEIC's VIX band on the D-1 close among the traded sessions (elevated, high, crisis);
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle, and
    10 and 30 wide;
  - item 123's window under the same filter: each arm's summary, by year, by band and paired against
    `hold`.
- **Rival explanations, each with its check:**
  - *The floor fitted to item 123's sessions:* the band was picked after seeing them. **Check:** the
    verdict reads only sessions before them, which no study has read.
  - *Drift:* the spread is long the index. **Check:** the delta bar.
  - *The tail:* the window holds the 2020 crash and the 2022 selloff, both high-VIX spans the filter
    keeps. **Check:** the tail bar, the stop arms against `hold` on the same sessions, and results by
    year and by band.
  - *Fills:* a high-VIX stop buys back into wide markets. **Check:** the verdict fill concedes
    slippage on the stop minute's own quotes; mid is reported beside it.
  - *A chosen setting:* **Check:** every setting but the floor is item 123's, the floor is MEIC's own
    band edge, the four exits sit under Holm, and the neighbors are reported, not judged.
- **Declared limits:**
  - The judged sessions are mostly Mondays, Wednesdays and Fridays, the days that listed a same-day
    expiry; item 123's window has every weekday. A weekday effect is not separated.
  - The two windows mix the bands differently. The floor sets aside far fewer of the judged sessions
    than of item 123's, and the judged window holds many more crisis-band sessions (2020's crash) than
    item 123's handful. The verdict leans on bands item 123's reading barely sampled, so it tests the
    filter less sharply than that reading suggests; results by band are reported.
  - The replay ticks once a minute; a stop is checked at each minute's mid and filled at that
    minute's mid less slippage. A move through the stop between minutes fills late, against the trade.
  - Delta, spot and the settlement close are the store's, as item 123 states them.
  - One day of bill on a two-hour hold overstates the bill, against the trade.
  - The floor was chosen after item 123's band reading; nothing else from items 122 and 123 sets a
    value here.
  - With no design part a pass is one read of the judged window, with nothing earlier to confirm it
    against.
- **Data and results:** `packages/backtest/scripts/pm_put_spread_vix_item124.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten traded sessions, then the study). It reads only
  `SPX-60s-full.db` (quotes, spot, closes and its unlisted days), the Treasury curve and Cboe's
  published VIX closes (the local market-files copy, for the filter). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item124/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the put side of the late-session premium pays at the move when VIX is above MEIC's
    low band. It becomes a proposal, not an arm: an XSP paper automation sized to the 2:1 rule,
    trading only above the floor, with a declared forward check. If more than one arm passes, the one
    the paired read favors is proposed. MEIC's live rule does not change on it.
  - **A fail or no verdict:** with items 122 and 123 this closes the 0DTE put spread at the expected
    move, filtered by VIX or not. No module or automation changes.
- **Result (2026-12-07): failed, every arm, by the declared rule,** judged once on the whole run.
  - `hold` failed the capital, tail and delta bars. `stop1` passed the capital and tail bars and
    failed the delta bar. `stop2` and `stop3` passed the capital bar and failed the tail and delta bars.
  - Reported, never judged: VIX was above the floor on most of the judged sessions, so the filter set
    few aside, and the filtered stops read close to item 123's unfiltered stops on the same sessions.
    The floor added nothing measurable there.
  - After the run, items 122 and 123 and a 16-delta condor at 10:00 were replayed over the same
    sessions for a local report. These sessions are now read for the 0DTE put spread at the expected
    move, at both times and with every exit tried, and for that condor.
  - The fail branch above applies: with items 122 and 123 the 0DTE put spread at the expected move is
    closed, filtered by VIX or not. No module or automation changes.

```register-row
{
  "title": "Item 123's put spread sold only when the prior session's VIX closed above 18, on sessions no study has read",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 14:00 at-the-money straddle mid, long 20 points under, sold at 14:00 ET on every regular full session 2020-01-02 to 2022-05-13 that lists a same-day expiry and whose prior session's Cboe VIX close is above 18; held to the close, or bought back at the first minute whose mid is at least 2, 3 or 4 times the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "on sessions after a VIX close above 18, the spread earns on its capital and beyond its own delta held in the index from 14:00 to its exit",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged on 2020-01-02..2022-05-13, sessions no study has read; item 123's 2022-05-16..2026-12-04 under the same filter reported, never judged; < 100 trades = no verdict; > 10% of traded sessions unpriced = no verdict for that arm",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 124; Holm at 0.05 across the four arms on each arm's larger of capital and delta p",
  "mechanism": "when implied volatility is high the 14:00 straddle overprices the last two hours, and leaving out the low-VIX sessions drops the ones where the credit is too thin to carry the costs",
  "card": {
    "purpose": "Test item 123's put spread only after a prior VIX close above MEIC's low band, on sessions no study has read.",
    "hypothesis": "Late-day put premium sold at the expected move pays when volatility is elevated, where across every session it did not.",
    "hope": "A filtered arm pays after costs and beyond its delta on the unread sessions, and leans the same way on item 123's.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule and trading only above the floor, is proposed with a forward check; MEIC's live rule does not change.",
    "if_fail": "The 0DTE put spread at the expected move is closed, filtered by VIX or not; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the floor was fitted to item 123's sessions",
      "check": "the verdict reads only the 2020-2022 sessions before them, which no study has read"
    },
    {
      "explanation": "the drift: the spread is long the index",
      "check": "the delta bar against the financed entry delta, 14:00 spot to exit"
    },
    {
      "explanation": "a few high-VIX sessions through the strike decide it",
      "check": "the tail bar, each stop arm against hold on the same sessions, results by year and by band"
    },
    {
      "explanation": "a stop buys back into a wide high-VIX market",
      "check": "the verdict fill concedes slippage on the stop minute's own quotes; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "every setting but the floor is item 123's, the floor is MEIC's own band edge, four exits under Holm; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/pm_put_spread_vix_item124.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pm_put_spread_vix_item124_script.py"
  ],
  "results": []
}
```
