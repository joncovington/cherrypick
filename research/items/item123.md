# 123. Item 122's put spread sold at 14:00, MEIC's live entry time, held or stopped at one, two or three credits

*Source: the user, 2026-12-07, after item 122 failed: move the trade to MEIC's 14:00 live entry and
replace the profit targets with a MEIC-style stop. The user's calls the same day: the short at 0.85
of the 14:00 straddle (item 122's rule), 20 wide, and stops at a loss of one, two and three credits.
Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names two rejected rows with this
setup and structure:
- **Item 122** (failed; its holdout is spent, `holdout_seen`) is this trade at 10:00 with profit
  targets. Its losses came from sessions that settled near the full width, which a target does not cut.
  This item changes two things at once, the time and the exit, and says so: it asks whether the trade
  MEIC's live rule already makes on both sides pays on the put side alone at the move, not which of
  the two changes did it.
- **Item 78** (failed) sold a weekly index put spread on the three bars.
- Also near: **items 23 and 24** (failed) moved MEIC's 0DTE condor to other deltas and other entry
  slots against 14:00; no slot from 12:00 to 13:30 led 14:00.

**Why this is not item 122 again.** Item 122's fail branch closed the fixed-time 10:00 premium and
asked a return for a new mechanism. Two are named here. A 14:00 spread holds two hours of variance, not
six, and the premium left decays fastest in the last two hours. A stop caps a loss that item 122 rode
to settlement. MEIC's studies replayed these same 0DTE sessions, and the owner read item 122's
whole window (the same calendar span) at 10:00 before this was declared, so **any pass is
provisional**.

- **Question:** does a $20-wide SPX 0DTE put spread, sold at 14:00 ET with its short at 0.85 of the
  14:00 straddle, earn on its capital after costs and beyond what its own delta held in the index
  earns from 14:00 to its exit? Held to the close, or stopped at a loss of one, two or three credits?
- **Where the edge would live:** the **late-session variance premium** on the put side, with the
  stop paying for itself by cutting the sessions that fall through the strike. **Not** the drift:
  the delta bar takes that out.
- **The entries:** every regular session from 2022-05-16 through 2026-12-04 in `SPX-60s-full.db`,
  item 122's sessions. A session the store holds no same-day expiry for is a skip, counted. Early
  closes are left out (half days are not traded). A session's entry is its 14:00 ET sample of the
  same-day expiry.
- **The expected move:** item 122's, read at 14:00. 0.85 of the at-the-money 0DTE straddle at mid
  from the 14:00 chain alone: the call's and the put's mids at the listed strike nearest spot that
  quotes both two-sided, the lower strike on a tie.
- **The structure:** item 122's.
  - Sell the highest two-sided put at or below spot less the expected move, and buy the put **20**
    points under it. One spread.
  - The long must be two-sided, both legs must carry a delta, and the credit must lie between zero
    and the width. An entry failing any of these is skipped and counted.
  - No adjustment, and no profit target.
- **Four arms on the same entries (the user's calls, 2026-12-07), Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled. The time change alone.
  - **`stop1`**, **`stop2`** and **`stop3`:** bought back at the first minute from 14:01 through
    15:59 whose buy-back mid is at least 2, 3 or 4 times the entry credit, both legs two-sided: a loss
    of one, two or three credits before costs. Held to the close otherwise. MEIC's live rule stops a
    side when its cost reaches 0.95 of the whole condor's credit, near a loss of one side credit on a
    balanced condor, so `stop1` is its nearest single-side form.
  - Holm's step-down at 0.05 runs on each arm's p, the larger of its capital and delta p. An arm the
    kit passes but Holm refuses fails.
- **Costs and fills:** the verdict fill. Mid, less core's slippage (`fees.slippage_dollars`) on each
  fill, the stop's buy-back included. Core's fee schedule: the open fee, the index exchange and
  regulatory fees on every leg, none to close, $5 per in-the-money leg at settlement. The script
  states its costs config, so the home config cannot move a verdict.
- **What each trade carries to the kit:** item 122's. Its net in whole-position dollars; its buying
  power, the width less the credit; one day held; the Treasury 3-month yield before the session as the
  bill; and its **financed delta**, the control: the spread's entry delta in index shares, from each
  leg's stored delta, times the index's move from the 14:00 spot to the arm's exit (the settlement
  close, or the spot at the stop's minute), plus the bill on the same capital.
- **Windows (the suite's split, the user's rule of 2026-12-07):** the store starts on 2022-05-16,
  after the 2020-01-01 split, so this study has **no design part**. Every session is holdout, judged
  once, on one run: `splits: []`.
- **The rule (`RULE`):** the kit's three bars on each arm over the one part: capital, tail and
  delta, t bar 2. Fewer than 100 trades is no verdict. The tail bar is a year of trades at the
  sample's own rate, 10,000 resamples, seed 123. A pass needs every bar, Holm included.
- **Coverage floor:** per arm, a part where more than 10% of its sessions could not be priced is no
  verdict for it. A session skipped whole counts against every arm. A session whose expected-move put
  lies past the store's 40 strikes either side of spot is a skip, counted here.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm's sessions, mean net, win share, mean credit and mean expected move, and how many were
    stopped, by year (the kit's long run);
  - the five worst sessions per arm, each with its financed delta;
  - each stop arm less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - each arm by MEIC's VIX band on the session's D-1 Cboe close (the owner's call, 2026-12-07): low up
    to 18, elevated up to 25, high up to 35, crisis above, MEIC's defaults. Never judged, and never
    used to pick sessions: a band filter would be a new study;
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle, and
    10 and 30 wide.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose over the window. **Check:** the delta bar.
  - *The tail:* a few sessions that fell through the strike decide it. **Check:** the tail bar, the
    five worst sessions, and the stop arms against `hold` on the same sessions.
  - *A calm span:* **Check:** the window holds 2022's bear market and April 2025's selloff; results
    by year are reported.
  - *Fills:* a stop buys back into a widening market. **Check:** the verdict fill concedes slippage on
    the stop's own minute's quotes; mid is reported beside it.
  - *A chosen setting:* **Check:** the time is MEIC's live entry, the strike, width and costs are
    item 122's, the stops are three declared levels under Holm, and the neighbors are reported, not
    judged.
- **Declared limits:**
  - The replay ticks once a minute; a stop is checked at each minute's mid and filled at that
    minute's mid less slippage, not at a resting stop's price. A move through the stop between
    minutes fills late, against the trade.
  - Delta, spot and the settlement close are the store's, as item 122 states them; how many sessions
    settled on each close is reported.
  - A position is never open past the session. A settlement close missing from the store skips the
    session, counted.
  - One day of bill on a two-hour hold overstates the bill, against the trade.
  - The owner has seen this window's sessions at 10:00 (item 122, every part); nothing from that
    reading sets a value here beyond the user's choice of time and exit.
  - With no design part there is no earlier read to tune against, and none to confirm a pass
    against: a pass is one read of the whole window, and stays provisional.
- **Data and results:** `packages/backtest/scripts/pm_put_spread_stop_item123.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten sessions, then the study). It reads only
  `SPX-60s-full.db`, the Treasury curve and Cboe's published VIX closes (the local market-files copy,
  for the bands). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item123/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass (provisional):** the put side of the late-session premium pays at the move. It becomes a
    proposal, not an arm: an XSP paper automation sized to the 2:1 rule, with a declared forward
    check. If more than one arm passes, the one the paired read favors is proposed. MEIC's live rule
    does not change on it.
  - **A fail or no verdict:** with item 122 this closes the 0DTE put spread at the expected move at
    10:00 and 14:00, held, at a target or stopped. MEIC's condor is not judged here and does not
    change. A return to it needs a new mechanism, such as a filter on which sessions to sell.
- **Result (2026-12-07): failed, every arm, by the declared rule,** judged once on the whole window.
  - `hold` failed the capital, tail and delta bars. `stop1`, `stop2` and `stop3` passed the delta bar
    and failed the capital and tail bars.
  - Against item 122 on the same sessions, the 14:00 entry leaned better than 10:00 without a
    significant difference. The stops left the mean about where holding put it, and cut the yearly
    drawdown, which is why they clear the delta bar; none earns enough on its buying power to carry
    that drawdown.
  - Reported, never judged: by MEIC's VIX band on the D-1 close, the low band earned least and the
    elevated and high bands carried the result.
  - The fail branch above applies: with item 122 the 0DTE put spread at the expected move is closed
    at 10:00 and 14:00, held, at a target or stopped. A return needs a new mechanism; a VIX-band
    filter would be a new declared study, and this reading of the bands cannot choose its band.

```register-row
{
  "title": "Item 122's put spread sold at 14:00, MEIC's live entry time, held or stopped at one, two or three credits",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 14:00 at-the-money straddle mid, long 20 points under, sold at 14:00 ET on every regular full session 2022-05-16 to 2026-12-04; held to the close, or bought back at the first minute whose mid is at least 2, 3 or 4 times the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index from 14:00 to its exit",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part, the store starts 2022-05-16); < 100 trades = no verdict; > 10% of sessions unpriced = no verdict for that arm; any pass provisional (MEIC's studies and item 122 read these sessions)",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 123; Holm at 0.05 across the four arms on each arm's larger of capital and delta p",
  "mechanism": "two hours of variance priced by the 14:00 straddle decay fastest late in the session, and a stop cuts the sessions that fall through the strike before they settle near the width",
  "card": {
    "purpose": "Test item 122's put spread moved to MEIC's 14:00 entry, held or stopped at one, two or three credits, after costs.",
    "hypothesis": "A put spread sold at the session's own expected move late in the day, with a stop, earns on its capital and beyond the index drift it carries.",
    "hope": "A stopped arm pays after costs and beyond its delta, in both windows, where item 122's morning spread did not.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule, is proposed with a forward check; MEIC's live rule does not change.",
    "if_fail": "The 0DTE put spread at the expected move is closed at both times and with every exit tried; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index and the index rose",
      "check": "the delta bar against the financed entry delta, 14:00 spot to exit"
    },
    {
      "explanation": "a few sessions through the strike decide it",
      "check": "the tail bar, the five worst sessions, and each stop arm against hold on the same sessions"
    },
    {
      "explanation": "a calm span",
      "check": "the window holds 2022 and April 2025; results by year reported"
    },
    {
      "explanation": "a stop buys back into a widening market",
      "check": "the verdict fill concedes slippage on the stop minute's own quotes; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "the time is MEIC's live entry, strike, width and costs are item 122's, three stops under Holm; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/pm_put_spread_stop_item123.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pm_put_spread_stop_item123_script.py"
  ],
  "results": []
}
```
