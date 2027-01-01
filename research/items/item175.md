# 175. The share dip ladder on six leveraged funds at three dip and recovery sizes, against random entries, holding the fund and bills: a retest of items 26, 27, 28, 95, 129 and 135

*Source: the owner, 2026-12-31: "can you find similar trades on leveraged funds like SOXL", at 7% down
and 4% up or "4% dip, 2% recovery". After a screen of how often each fund dips, the owner chose the four
funds and the three sizes, and added TSLL and NVDL from their 2022 starts. Declared here before any
profit is computed at these sizes.*

**A retest, said out loud.**
- **Item 26** failed every arm of the 7%/4% ladder on 17 funds, TQQQ and TNA among them. Its `scaled` arm
  sized the dip and the recovery to each fund's own volatility, which is close to what `4-2` and
  `matched` do here. It lost to random entries in both design halves and in the holdout.
- **Item 95** failed the paper rules at one-minute bars, **item 129** at real quotes against holding the
  fund, and **item 135** failed four changes to the SOXL ladder. **Item 28** found no verdict before 2011
  and on single-stock funds. **Item 27** passed only its `decay` exit, which is not used here;
  **item 120** reads that exit forward in paper.

**What was seen before declaring.** Those results, which cover TQQQ and TNA at 7%/4% over most of this
window. Also the screen of 2026-12-31: how often each fund's low reached a given dip, its dollar volume
and its correlation with SOXL, and the bars' errors named below. No fill, hold or profit at a new size.

- **Question:** on any of six leveraged funds, does buying a dip of 7%, 4% or the fund's own matched size,
  and selling each lot on a recovery of about half that, earn more on its budget than bills, than the
  same budget held in the fund, and than the same number of lots bought on random sessions?
- **Can history answer it?** Yes. Item 26's stored daily bars hold all six. Nothing is fetched.
- **Where the edge would live:** **signal**, a daily-reset fund's sharp fall reverting within days, with
  the dip set to a size each fund reaches often. Against it: the fund's path decay, a rule that keeps
  every losing lot open, and a small recovery that caps each win while the losses stay uncapped.
- **What would falsify it:** the arms earn no more than random entries, or than holding the fund.
- **Funds and windows:** one run each, from its first stored session to 2026-10-28: TQQQ (2010), TNA
  (2008), KORU (2013), TSLL and NVDL (2022), and NAIL from 2017-01-03. NAIL's earlier bars are left out:
  it traded so little that its closes did not follow its index.
- **The structure:** item 26's `once` on daily bars. One lot of $10,000 in whole shares when the session's
  low reaches the dip under the previous close, filled at the open when it opens through the level, else
  at the level. Each lot sells at its own recovery over its fill, at the open when it opens through.
  Nothing bought in a session sells in it, at most 3 lots are open, a slot freed in a session opens the
  next, one lot a session, no stop and no time limit. Each side pays 0.05% of the fill.
- **Arms, all judged:** each fund at three sizes, eighteen in all.

  | Fund | `7-4` | `4-2` | `matched` |
  |---|---|---|---|
  | TQQQ | 7% / 4% | 4% / 2% | 3.4% / 1.9% |
  | TNA | 7% / 4% | 4% / 2% | 3.7% / 2.1% |
  | NAIL | 7% / 4% | 4% / 2% | 5.4% / 3.1% |
  | KORU | 7% / 4% | 4% / 2% | 4.9% / 2.8% |
  | TSLL | 7% / 4% | 4% / 2% | 6.3% / 3.6% |
  | NVDL | 7% / 4% | 4% / 2% | 5.3% / 3.0% |

  `matched` is the dip the fund reached as often as SOXL reached 7% from 2024-01-02 to 2026-10-29, with
  four sevenths of it as the recovery. It was set from the entry side only.
- **Bars:** item 26's merge, the broker's daily candle unless it is missing or its close is over 1% from
  Yahoo's, and one addition: nor is it taken when its own low and high do not hold its open and close
  (with no Yahoo bar either, the session is left out).
  The broker's NVDL bar two sessions before its June 2026 split is the case: a right close beside an open,
  high and low at a third of it, which would replay as a deep dip that never traded. **A close nobody should buy from:** after a session whose close moved over 10 points away from
  three times its 1x fund's move (QQQ, IWM, ITB, EWY), the next session takes no new lot, in the arm and
  in its random entries. NAIL's close of 2020-03-16 raised it: it shows no fall on a day its index fell
  hard, so the next session looks like a far deeper dip than it was. On the stored bars it bars five
  sessions: NAIL and KORU on 2020-03-17 and 2020-03-18, and TNA on 2009-11-23. KORU's two closes
  together do match its index, so its case is the two closing at different prices on a wild day, not a
  false print. TSLL and NVDL have no
  such check in the store; their largest falls were compared by hand with their stocks' and agree.
- **Rows:** one per arm per session, a quiet session a row. `net` is the change in the arm's marked book,
  `bp` the budget of three lots, `rate` the 3-month bill before the session (item 28's stored curves),
  `financed` the same budget held in the fund at constant dollars.
- **Pass-or-fail rule**, per arm, both needed:
  - `RULE`, the kit's: the capital, tail and delta bars, t bar 2, at least 500 sessions; the tail at 252
    rows a year, 10,000 resamples, seed 175, at most two years of mean net; Holm at 0.05 across the
    eighteen arms on capital and delta. One read, no split.
  - `CONTROL_RULE`, the script's: 1,000 draws (seed 175) of as many entries as the arm bought, on random
    sessions, each at the open with the arm's own recovery, cap and cost. At most 5% of the draws, the arm
    counted among them, may do as well as the arm. An arm with fewer than 30 lots is no verdict here. A
    drawn session that finds the cap full is skipped, as the arm's would be. The arm's net must also stay
    above zero at 1.5 times the cost.
  - A fail on either is a fail; a no verdict on either, with no fail, is no verdict.
- **Rival explanations, each with its check:**
  - *Leverage and a rising market:* **Check:** the delta bar against holding, and the random entries.
  - *Eighteen arms, one lucky:* **Check:** Holm across them on capital and delta.
  - *One era:* **Check:** the long run, each arm year by year, reported. TSLL and NVDL hold about four
    years, most of them rising, so **a pass on either is provisional** whatever its size.
  - *Costs:* **Check:** a pass must stay above zero at 1.5 times the cost; 2 and 3 times are reported.
- **Coverage floor:** not a chain store; a session with no bar is not a row.
- **Minimum detectable effect:** computed per arm from its own rows' spread and reported beside the
  verdict. On TSLL and NVDL it will be large: a fail there says little about a small edge.
- **Name split (B9):** not applied: each fund is its own arm.
- **The matrix, reported and never judged.** Asked for by the owner on 2026-12-31 "to assist us in ladder
  selection", and added before any run. Every dip of 3, 4, 5, 6, 7, 8 and 10% with every recovery of 2, 3,
  4, 5, 6 and 8%, on the six funds and on SOXL, TECL, SPXL, FAS and LABU from their first bars: the same
  replay, in percent of the budget a year, beside holding the fund and the mean of 50 random-entry draws,
  with each half of the run, the lots a year, the longest hold and the deepest fall.
  - The skipped-session rule applies to these five too, against SOXX, XLK, SPY, XLF and XBI. It bars one
    session on SOXL and on SPXL, two on TECL, five on FAS and none on LABU.
  - It holds 462 cells, so some will look good by luck. A cell is worth a look when it beats its random
    entries, holds in both halves and its neighbours agree; the best single number is not a finding.
  - It is **not evidence for a size**. A size picked from it goes to a paper arm by the owner's choice, and
    its paper record, or a new declared study on unread sessions, is the test.
- **Reported, never judged:** lots bought, lots still open, the longest hold, the deepest fall, the net
  held, the mean of the random entries, the net at 1.5, 2 and 3 times the
  cost, and the long run.
- **Robustness (B13):** the matrix holds every judged size's neighbours, and all of it is shown. None is
  re-chosen after the run. The cost stress is part of the pass, and the bootstrap of each arm's drawdown is
  reported (`drawdown_range`). No largest size is given (`max_size`): this study sets no account size, and
  a pass goes to paper first.
- **Declared limits (B11):**
  - **Daily bars count no lot bought and sold in one session.** That leaves out more round trips at 4%/2%
    than at 7%/4%, so the small sizes read low. The one-minute store has TQQQ and TNA only.
  - `once` buys one lot a session. The ladder's live rule, `session`, can buy a second a step lower, and
    does so more often at a small dip.
  - The regular session only, and no quote spread beyond the cost; TNA, NAIL and the single-stock funds
    trade wider than TQQQ.
  - TSLL and NVDL ran at about 1.5 times their stock before 2024 and twice it since.
  - The six are today's survivors, chosen after seeing that they dip often and trade well now. `matched`
    uses frequencies from the window's last years.
  - Dividends are not in the bars. A lot open at the last session is marked at its close.
- **Expected:** a fail on most arms, the delta bar first, as in items 129 and 135.
- **Forward check:** a pass declares its paper arm's forward block before that arm trades.
- **Data:** item 26's `bars.db` and item 28's Treasury curves under the home's research folder, read-only.
  The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass on an arm:** that fund at that size is proposed as a ladder paper arm at a declared boundary,
    with its forward check. Live is a separate call of the owner's.
  - **A fail or no verdict:** the fund at that size has no tested edge, and the ladder's pages say so if
    the owner runs it in paper anyway. Live SOXL is not changed by any outcome here.

```register-row
{
  "title": "The share dip ladder on six leveraged funds at three dip and recovery sizes, against random entries, holding the fund and bills: a retest of items 26, 27, 28, 95, 129 and 135",
  "legacy": false,
  "setup": "dip-buy",
  "side": "bullish",
  "structure": "shares",
  "window": "multi-day",
  "measure": "per arm (fund and size) per session on daily bars, the change in the arm's marked book on the whole budget of three lots, less the bill on it, and less the same budget held in the fund; and the arm's net against the same number of lots bought on random sessions; a matrix of dips and recoveries on eleven funds is reported, never judged",
  "expected": "a fail on most arms, the delta bar first",
  "sample": "TQQQ, TNA, NAIL (from 2017-01-03), KORU, TSLL and NVDL from each one's first stored session to 2026-10-28, one read; < 500 sessions or < 30 lots in an arm = no verdict",
  "rule": "both, per arm: RULE, no split, capital, tail and delta bars, t bar 2, min 500 rows, tail 252 rows a year, 10,000 resamples, seed 175, at most two years of mean net (max_ratio 2.0), Holm at 0.05 across eighteen arms on capital and delta; CONTROL_RULE, at most 5% of 1,000 random-entry draws (seed 175) do as well as the arm, and its net above zero at 1.5 times the cost",
  "mechanism": "a daily-reset fund's sharp fall reverts within days, so buying a dip of a size the fund reaches often and selling each lot on about half of it back earns more than being in the fund at random times or all the time",
  "card": {
    "purpose": "Find out whether the share ladder works on leveraged funds beyond SOXL, and whether smaller dips and recoveries suit the calmer ones.",
    "hypothesis": "On at least one of six funds, buying a dip sized to the fund and selling each lot on about half of it back beats bills, holding the fund and buying at random.",
    "hope": "One fund and size clears all three comparisons, with enough lots to believe it.",
    "if_pass": "That fund at that size is proposed as a paper arm of the ladder module at a declared boundary, with its forward check.",
    "if_fail": "The ladder module's pages keep saying the rule is not a tested edge, for these funds and sizes too; live SOXL is not changed."
  },
  "rivals": [
    {"explanation": "leverage and a rising market carry any long rule", "check": "the delta bar against the same budget held in the fund, and the random entries"},
    {"explanation": "eighteen arms, one lucky", "check": "Holm at 0.05 across the arms on capital and delta"},
    {"explanation": "one era", "check": "each arm year by year, reported; a pass on TSLL or NVDL is provisional"},
    {"explanation": "costs", "check": "a pass must stay above zero at 1.5 times the cost; 2 and 3 times reported"}
  ],
  "scripts": [
    "packages/backtest/scripts/dip_sizes_item175.py"
  ],
  "tests": [
    "packages/backtest/tests/test_dip_sizes_item175_script.py"
  ],
  "results": []
}
```
