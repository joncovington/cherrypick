# 122. An SPX 0DTE put spread sold at the expected move at 10:00 and held to the close, or taken at a profit target

*Source: a request the user received on 2026-12-07, pointing to a public tastylive video (credited
in strategy-sources.md). The trade as asked: 30 minutes after the open, sell an SPX 0DTE put spread
at the expected move and hold it through the close. The video sells one $20-wide spread a day at
10:00 ET, with the short at several definitions of the expected move (VIX- and VIX1D-based, and a
blend of 0DTE straddle and strangle prices). It closes at a 10%, 25% or 50% profit target or lets the
spread expire, at mid, with no costs. The transcript was read in scratch and deleted after this was
written. Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this
structure and window. The nearest closed evidence:
- **Item 110** (failed) sold a put spread across the weekend's closure. Its fail branch closed the
  one-session SPX premium in both its forms, and asks a return to it for a new mechanism.
- **Item 22** (failed) sold a 10-delta SPX condor across every 1DTE night.
- **Items 23 and 24** (failed) moved MEIC's 0DTE condor to other deltas and other entry slots, the
  10:00 morning slot among the references; mornings trailed the afternoon.
- **Items 77 and 78** (failed) sold a weekly index put and put spread on the three bars.

**Why this is not item 110's or item 22's question.** Those held a position across a closure, where
the premium would be paid for the hours the index cannot trade. This holds no closure: it sells the
session's own remaining variance from 10:00 to 16:00, on one side, at a strike set by the session's
own straddle. Items 23 and 24 sold both sides at a fixed delta with MEIC's per-side stop; this sells
the put side only, unstopped, with the strike set by the move rather than by delta. MEIC's studies
replayed these same 0DTE sessions, so **any pass is provisional**.

- **Question:** does a $20-wide SPX 0DTE put spread, sold at 10:00 ET with its short at the expected
  move, earn on its capital after costs, and beyond what its own delta held in the index earns from
  10:00 to its exit? Held to the close, or taken at 25% or 50% of its credit?
- **Where the edge would live:** the **intraday variance premium** on the put side. The 10:00
  straddle prices the rest of the session; if the index moves less than that on the way down, a put
  sold at the move keeps more than it pays. **Not** the drift: the delta bar takes that out.
- **The entries:** every regular session from 2022-05-16 (item 110's start, and the backtest's
  declared design window's) through 2026-12-04 in `SPX-60s-full.db`, the full set's same-day store.
  A session the store holds no same-day expiry for is a skip, counted. Early closes are left out (half days are not traded). A session's entry
  is its 10:00 ET sample of the same-day expiry.
- **The expected move (the user's calls, 2026-12-07):** 0.85 of the at-the-money 0DTE straddle at
  mid, from the 10:00 chain alone: the call's and the put's mids at the listed strike nearest spot
  that quotes both two-sided, the lower strike on a tie. The 0.85 is the convention behind the
  trading platforms' expected-move figure; the straddle itself is close to the mean absolute move,
  so this sits near two thirds of a standard deviation, not a full one. The video's VIX and VIX1D variants are left out: the store holds no VIX1D,
  and its intraday VIX comes from two sources with no marker of which. The video's blended formula
  is not rebuilt, since its hosts were unsure of its constant.
- **The structure (the video's, nothing tuned):**
  - Sell the highest two-sided put at or below spot less the expected move, and buy the put **20**
    points under it. One spread.
  - The long must be two-sided, both legs must carry a delta, and the credit must lie between zero and
    the width. An entry failing any of these is skipped and counted.
  - No stop and no adjustment.
- **Three arms on the same entries (the user's call, 2026-12-07), Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled. The trade as asked.
  - **`pt25`** and **`pt50`:** bought back at the first minute from 10:01 through 15:59 whose
    buy-back mid is at most 75% (50%) of the entry credit, both legs two-sided; held to the close
    otherwise. The video's middle and top targets. Its 10% target is left out: on a spread this far
    out, a tenth of the credit is mostly costs.
  - Holm's step-down at 0.05 runs on each arm's design p, the larger of its capital and delta p. An
    arm the kit passes but Holm refuses fails, and its holdout is not read.
- **Costs and fills:** the verdict fill. Mid, less core's slippage (`fees.slippage_dollars`) on each
  fill. Core's fee schedule: the open fee, the index exchange and regulatory fees on every leg, none to
  close, $5 per in-the-money leg at settlement. The script states its costs config, so the home config
  cannot move a verdict.
- **What each trade carries to the kit:**
  - its net in whole-position dollars;
  - its buying power, the width less the credit;
  - one day held (the bill on one day's capital);
  - the Treasury 3-month yield before the session as the bill;
  - its **financed delta**, the control: the spread's entry delta in index shares, from each leg's
    stored delta, times the index's move from the 10:00 spot to the arm's exit (the settlement close,
    or the spot at the buy-back minute), plus the bill on the same capital.
- **The rule (`RULE`):** the kit's three bars on each arm over one run, cut at **2025-07-01** (the
  backtest's declared design and holdout split): capital, tail and delta, t bar 2. Fewer than 100
  design trades or 50 holdout trades is no verdict. The tail bar is a year of trades at the sample's
  own rate, 10,000 resamples, seed 122. The holdout is read only after a design pass, Holm included.
  A pass needs every bar in every part read.
- **Coverage floor:** per arm, a part where more than 10% of its sessions could not be priced is no
  verdict for it. A session skipped whole counts against every arm. A session whose expected-move put
  lies past the store's 40 strikes either side of spot is a skip, counted here.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm's sessions, mean net, win share, mean credit and mean expected move, by year (the kit's
    long run);
  - the five worst sessions per arm, each with its financed delta;
  - `pt25` and `pt50` less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle (the full straddle among them),
    and 10 and 30 wide.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose over the window. **Check:** the delta bar.
  - *The tail:* a few sessions that fell through the move decide it. **Check:** the tail bar, and the
    five worst sessions.
  - *A calm span:* **Check:** the design holds 2022's bear market; the holdout holds April 2025's
    selloff; results by year are reported.
  - *Fills:* a far put spread is quoted a few ticks wide, and the targets cross it twice. **Check:**
    the verdict fill concedes slippage on every fill; mid is reported beside it.
  - *A chosen setting:* **Check:** the width, entry time and targets are the video's, the move is the
    plainest one the chain gives, and the neighbors are reported, not judged.
- **Declared limits:**
  - The replay ticks once a minute; a target touched and lost between minutes is missed, and a target
    is filled at the minute's mid less slippage, not at the limit.
  - Delta is the store's: the vendor's at the instant, or computed from mids (`core.chaindelta`) on
    the vendor's Value tier; null where its IV failed, and a leg without one skips the session.
  - Spot is the vendor's underlying on the same instant as each sample.
  - The settlement close is the store's: the index's end-of-day close where the vendor's index tier
    allows it, otherwise the session's last underlying price, each labeled. How many sessions
    settled on each is reported beside the verdict.
  - A position is never open past the session. A settlement close missing from the store skips the
    session, counted.
  - One day of bill on a six-hour hold overstates the bill slightly, against the trade.
- **Data and results:** `packages/backtest/scripts/em_put_spread_item122.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten sessions, then the study). It reads only
  `SPX-60s-full.db` and the Treasury curve. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item122/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass (provisional):** the put side of the intraday premium pays at the move. It becomes a
    proposal, not an arm: an XSP paper automation sized to the 2:1 rule, since a $20 SPX spread risks
    several times the per-trade cap, with a declared forward check. If more than one arm passes, the
    one the paired read favors is proposed.
  - **A fail or no verdict:** what the spread earns at the move is its drift, or nothing after costs.
    With items 23 and 24 this closes the fixed-time 0DTE short premium at 10:00, both sides and the
    put side alone. A return to it needs a new mechanism.
- **Result (2026-12-07): failed, every arm, by the declared rule.** The holdout was not read for the
  verdict.
  - `hold`, `pt25` and `pt50` each failed the capital, tail and delta bars in design.
  - Holding to the close earns about nothing after costs. The profit targets bank a share of the
    credit on most days, still take the near-full loss on the days the put settles in the money, and
    do worse than holding on the same sessions.
  - The fail branch above applies: with items 23 and 24 the fixed-time 0DTE short premium at 10:00 is
    closed, both sides and the put side alone.
  - **No clean holdout is left.** After the design failed, the owner asked for the holdout and the
    combined window to be read beside it. Every arm failed every bar there too, and the study is
    marked `holdout_seen` on its register row.

```register-row
{
  "title": "An SPX 0DTE put spread sold at the expected move at 10:00 and held to the close, or taken at a profit target",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 10:00 at-the-money straddle mid, long 20 points under, sold at 10:00 ET on every regular full session 2022-05-16 to 2026-12-04; held to the close, or bought back at the first minute whose mid is at most 75% or 50% of the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index from 10:00 to its exit",
  "sample": "one run cut at 2025-07-01; < 100 design or < 50 holdout trades = no verdict; > 10% of a part's sessions unpriced = no verdict for that arm; any pass provisional (MEIC's studies read these sessions)",
  "rule": "RULE: the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 122; Holm at 0.05 across the three arms on each design part's larger of capital and delta p; holdout read only after a design pass",
  "mechanism": "the 10:00 straddle prices the rest of the session's variance; if the index falls less than that, a put sold at the move keeps more than it pays",
  "card": {
    "purpose": "Test the 0DTE put spread sold at the expected move at 10:00, held or taken at a profit target, after costs.",
    "hypothesis": "A put spread sold at the session's own expected move earns on its capital and beyond the index drift it carries.",
    "hope": "One of the three exits pays after costs and beyond its delta, in both windows.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule, is proposed with a forward check; nothing changes on its own.",
    "if_fail": "The fixed-time morning 0DTE short premium is closed on the put side too; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index and the index rose",
      "check": "the delta bar against the financed entry delta, 10:00 spot to exit"
    },
    {
      "explanation": "a few sessions through the move decide it",
      "check": "the tail bar and the five worst sessions"
    },
    {
      "explanation": "a calm span",
      "check": "design holds 2022, holdout holds April 2025; results by year reported"
    },
    {
      "explanation": "fills on a far spread, crossed twice by the targets",
      "check": "the verdict fill concedes slippage on every fill; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "width, time and targets are the video's; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/em_put_spread_item122.py"
  ],
  "tests": [
    "packages/backtest/tests/test_em_put_spread_item122_script.py"
  ],
  "results": []
}
```
