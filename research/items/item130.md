# 130. Item 97's call spread, stopped when SPX takes back the prior session's low, from 2020

*Source: the user, 2026-12-09, after item 97 failed. Item 97 passed its delta bar and beat its placebo,
but failed the capital and tail bars: its losers, held to settlement, cost close to the whole wing. The
user's calls the same day: stop the spread when SPX takes back the previous session's low; widen the
window to the most the vendor's data allows; take the previous session's low from daily bars; stop on
a one-minute close; and judge a pass as a full verdict. Declared here before any of it is computed.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names **item 97** (failed), the same
trigger and spread held to settlement. The stop was chosen after item 97's result was read, so this is
item 97's rule changed once, after a look, and it is judged as a new item.
- Item 97 read 2022-05-16 to 2026-11-20 on `SPX-60s.db`. Those sessions are seen for this trigger and
  spread, unstopped.
- Items 122, 123 and 124 read the same-day sessions from 2020-01-02 to 2022-05-13 on
  `SPX-60s-full.db`, for a put spread at the expected move with every exit they tried, and a condor.
  No study has read them for a bearish call spread on this trigger.
- **The user's call:** a pass here is a full verdict, not a provisional one. No part of the window is
  unread for SPX same-day trades, and the declaration says so rather than claiming otherwise.

- **Question:** sold when a 30-minute SPX bar breaks below the previous session's low, and bought back
  at the first one-minute sample back at or above that low, does item 97's same-day call spread earn on
  its capital after costs, beyond its own delta, with a tail a year's net covers? Does it beat the same
  stopped spread sold at a random minute on a random session?
- **Where the edge would live:** a **timing signal**. A break below the prior low marks sellers in
  control; the spread keeps that read while price stays under the low, and leaves when the market takes
  the low back, the point where the read is wrong. Item 97 found the trigger beat its placebo. The stop
  is payoff shaping unless the reclaim carries information about the rest of the session; the bars and
  the placebo with the same stop judge it.
- **The sessions:** every regular full session from 2020-01-02 through 2026-12-08 (holidays and early
  closes left out; half days are not traded) on which `SPX-60s-full.db` holds a same-day expiry. Before
  2022-05-16 most Tuesdays and Thursdays listed none: those days have no trade, and are not skips.
- **The level:** the previous trading day's daily low, from the broker's SPX daily bars (the file
  `scripts/fetch_index_bars.py` writes, backfilled to 2019-12). Not item 97's lowest one-minute close:
  the store holds no prices on the Tuesdays and Thursdays before 2022-05-16, so a Wednesday or Friday
  then had no previous session. One definition over the whole window. A session whose previous trading
  day has no daily bar has no level and no trade (counted).
- **The signal (`SIGNAL`), item 97's but for the level:** on 30-minute bars from the store's one-minute
  samples (`core.signals.from_trail`; the sample at minute m closes the minute ending at m), the first
  close below the level times (1 - 0.0003), armed at the session's start and re-armed by a close back
  above; the close below its value three bars back and below the 20-bar EMA (both across the stored
  bars); on a bar ending by 15:00 ET. A cross the two conditions stop is spent. The signal is a pure
  function in the script (`firing_minute`).
- **The structure:** item 97's. A same-day call spread at the firing bar's end minute, the short the
  listed call nearest 0.30 delta (the store's delta), the long exactly $15 higher or no trade, one
  contract, replayed by `cherrypick.automations.driver`, the engine paper runs.
- **The stop:** bought back at the first one-minute sample at or above the previous session's daily
  low (the engine's `touch` exit, its points the low less the entry spot). Held to settlement otherwise.
- **Arms:**
  - **`breakdown-call-spread-stop`:** the stopped spread. The only arm judged.
  - **`breakdown-call-spread-hold`:** the same entries held to settlement, item 97's exit. Reported
    only, with the stopped arm less it on the same sessions.
- **Costs and fills:** paper's. The verdict fill is the suite's slippage model (`fees.slippage_dollars`)
  on each fill, the stop's buy-back included, with core's fee schedule. The script passes an empty costs
  config (`COSTS`), so the home config cannot move a verdict. Mid is written beside the verdict fill in
  the rows file and reported, never judged.
- **What each trade carries to the kit:** net in whole-position dollars; the wing less the credit as
  buying power; one day held; the Treasury 3-month yield as the bill; and the entry delta (the store's
  leg deltas) financed from the entry spot to the exit's: the stop minute's spot, or the settlement
  price.
- **Windows (the suite's split):** the store starts in 2020, so this study has **no design part**. One
  run, judged once: `splits: []`.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on the stopped arm's trades: capital
    and delta at one-sided t ≥ 2.0; tail, 10,000 resamples, seed 130, a year at the sample's own rate.
    Fewer than 150 trades is no verdict.
  - **`CONTROL_RULE`, against chance:** the arm's trades against its placebo's per-session means (Welch,
    normal tail). The placebo sells the same stopped spread on **every session** of the window, 20
    draws a session, seed 130, each draw an (entry minute, stop distance) pair taken together from the
    arm's own entries. The difference above zero at one-sided t ≥ 2.0, and above zero in each half
    (split 2023-07-01). Floor as `RULE`'s.
- **Coverage floor:** item 97's: a trade whose entry delta or exit spot cannot be read is left out and
  counted (`missing_delta`), and a session with no same-day expiry, no level or no quote is counted by
  its reason. No share of them is declared as a no-verdict floor; the counts are reported beside it.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:** every year; exits by kind; fees and slippage; mid beside the verdict
  fill; the hold arm (every year, exits, costs) and the stopped arm less it, paired on the same
  sessions; the placebo's summary; the planned MDE; sessions stored, without a level, fired, entered and
  traded, and each session's last reason; the long run (`study.longrun`).
- **Rival explanations, each with its check:**
  - *It is the time of day:* the placebo draws its minute from the arm's own entry minutes.
  - *It is the stop, whatever the trigger:* the placebo carries the same stop distance, drawn with its
    minute from the arm's own entries.
  - *It is the sample's drift (a bearish spread flattered by falling years):* the delta bar against the
    spread's financed delta to its exit, and every year reported.
  - *The stop was chosen after item 97's result:* said out loud above. Only this one stop is judged, at
    the level the signal already uses; no other stop is tried.
  - *The stop buys back into wide quotes:* the verdict fill concedes slippage on the stop minute's own
    quotes; mid is reported beside it.
- **Declared limits:**
  - One-minute samples: a stop is seen at a minute's close and filled at that minute's quotes; a move
    through the low inside a minute fills late, against the trade.
  - The daily low includes moves inside a minute, so it sits at or under the lowest one-minute close;
    the trigger fires a little less often than item 97's on the same sessions.
  - Before 2022-05-16 the judged sessions are mostly Mondays, Wednesdays and Fridays, and the EMA and
    rate of change read across the stored sessions only, skipping the days with no same-day expiry.
  - The daily bars are the broker's; the store's spot is the vendor's. The two can differ by a few
    hundredths; the level is read from the broker's alone.
  - The store's VIX is not read; nothing gates on it.
  - One day of bill on a same-day hold overstates the bill, against the trade.
  - The placebo's Welch t treats sessions as independent.
  - With no design part, a pass is one read of a window already seen for this trigger (item 97) or for
    other same-day spreads (items 122-124), with nothing earlier to confirm it against. Recorded as a full
    verdict at the user's call.
- **Data and results:** `packages/backtest/scripts/breakdown_call_spread_stop_item130.py study`, on the
  study kit's minute-store mode (`common.step` over `minutesource.source(MINUTE)`), queued with
  `run.py queue-chain` (a smoke over the window's first thirty sessions, then the study). It reads
  `SPX-60s-full.db`, the broker's SPX daily bars, the Treasury curve and Cboe's VIX closes (the replay's
  own). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item130/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** propose the stopped spread as a paper automation in its own group, off, with a `forward`
    block declared before it trades.
  - **A fail or no verdict:** the breakdown rule does not earn on SPX same-day options after costs with
    a stop at the reclaim either. Nothing is built; the record stays under `indicator-rule`.

```register-row
{
  "title": "Item 97's call spread, stopped when SPX takes back the prior session's low, from 2020",
  "legacy": false,
  "setup": "indicator-rule",
  "side": "bearish",
  "structure": "options",
  "window": "0dte",
  "measure": "SPX-60s-full.db, every regular full session 2020-01-02 to 2026-12-08 with a same-day expiry; 30-minute bars from the one-minute samples; the first close below the previous trading day's daily low (the broker's SPX daily bars) by 0.03% more, re-armed by a close back above, with the close below its value three bars back and below the 20-bar EMA, on a bar ending by 15:00 ET; a same-day call spread sold at that bar's end, short nearest 0.30 delta, long $15 higher, one contract, bought back at the first one-minute sample at or above that daily low, else held to settlement; replayed by the automation driver at core's costs; the same entries held to settlement reported beside it",
  "expected": "the stopped spread's net clears the bill on its buying power and its own financed delta at t 2.0 with a tail a year's net covers, and beats the same stopped spread sold at a random minute on a random session",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged once; item 97's 2022-05-16..2026-11-20 and items 122-124's 2020-01-02..2022-05-13 already seen for other rules, a pass recorded as a full verdict at the user's call; < 150 trades = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on the stopped arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 130; CONTROL_RULE: the arm's trades against its placebo's per-session means (20 draws seed 130 on every session, each an entry minute and stop distance drawn together from the arm's own entries), Welch difference > 0 at one-sided t >= 2.0 and > 0 in each half (2023-07-01); a pass needs RULE and CONTROL_RULE",
  "mechanism": "a break below the previous session's low marks sellers in control, and the market taking the low back marks the read wrong, so a call spread held only while price stays under the low keeps item 97's edge and drops its losers' worst",
  "card": {
    "purpose": "Retest item 97's breakdown call spread with a stop at the prior session's low, over every same-day SPX session the vendor holds.",
    "hypothesis": "Leaving when the market takes the low back cuts the losers that sank item 97's capital and tail bars, while the trigger keeps its lead over chance.",
    "hope": "The stopped spread clears the three bars and beats the same stopped spread sold at random.",
    "if_pass": "The stopped spread is proposed as a paper automation in its own group, off, with a forward check declared before it trades.",
    "if_fail": "The breakdown rule is closed for SPX same-day options, stopped or held; nothing is built."
  },
  "rivals": [
    {
      "explanation": "the time of day, since same-day decay differs by hour",
      "check": "the placebo draws its minute from the arm's own entry minutes"
    },
    {
      "explanation": "the stop, whatever the trigger",
      "check": "the placebo carries the same stop distance, drawn with its minute from the arm's own entries"
    },
    {
      "explanation": "the sample's drift for or against a bearish spread",
      "check": "the delta bar against the spread's financed delta to its exit; every year reported"
    },
    {
      "explanation": "the stop was chosen after item 97's result",
      "check": "said out loud in the declaration; only this one stop, at the signal's own level, is judged"
    },
    {
      "explanation": "the stop buys back into wide same-day quotes",
      "check": "the verdict fill concedes slippage on the stop minute's own quotes; mid reported beside it"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/breakdown_call_spread_stop_item130.py"
  ],
  "tests": [
    "packages/backtest/tests/test_breakdown_call_spread_stop_item130_script.py"
  ],
  "results": []
}
```
