# 157. Credit-spread selectors on the owner's 2:1 structure, from 2020, on the names the chain store holds

*Source: the study review of 2026-12-14. Items 14, 15 and 17 read again as one family: item 14's
selectors, item 17's eight setup-sides and item 15's early exit, at the owner's single 2:1 structure
sized to the account. Declared here before any of it is run.*

**A retest, said out loud.** The 2:1 structure (a credit near a third of the width) puts the short
near the money, close to item 14's A' and C' structure, which failed. Items 17, 18 and 94 read the
mean-reversion signal before, so a pass for `reversion` or `reversion-early` is provisional. Item 15's
early exit was read on `mr-300m` put spreads before. The look-alikes are items 14, 15, 17, 18 and 94.

- **Question:** does any setup or the signal board pick a name and a side well enough that a credit
  spread at a credit of a third of its width, at most $350 at risk on one contract, earns above the
  bill, survives its tail and beats the stock delta it carries?
- **Where the edge would live:** a **selection signal**. Near the money, a credit spread's payoff is
  mostly direction; the premium alone measured fair to slightly negative after costs (items 14-16).
- **The arms** (eleven, one Holm family):
  - **`trend`, `pullback`, `reversion`, `breakout`:** the chart setup's long entry
    (`cherrypick.technicals.setups`, as declared there), a put spread.
  - **`trend-short`, `pullback-short`, `reversion-short`, `breakout-short`:** the setup's short mirror,
    a call spread.
  - **`board-put`, `board-call`:** the signal board (`scripts/board_history.py`'s build): a put spread
    when three or more of its methods turn bullish from fewer the session before, a call spread when
    three or more turn bearish. One open trade a side a name. Single names only, as the live board.
  - **`reversion-early`:** `reversion`'s trades closed once the spread costs half its credit or less on
    an end-of-day mark, else at 21 days to expiry, else held (item 15's exit).
  - Every other arm holds to expiry.
- **The reference** (item 14's D), reported, never judged: SPY, QQQ and IWM with no selector, a put
  spread and a call spread every fifth session.
- **Entry:** at the end of the session after the signal, on that session's chain, the latest standard
  monthly 30-45 days out (none, no trade). A setup's signal counts as the technicals study counts it
  (`study.counted`: in its universe, outside a suspected corporate action's shadow).
- **The structure** (the owner's 2:1 rule, the same for every arm): of every out-of-the-money short and
  a long further out, the pair whose working credit (`core.legbars.structure_prices`, halfway between
  mid and natural) is nearest a third of the width, inside 30-40% of it, with a max loss of at most
  $350 on one contract. A tie goes to the short further out of the money, then the narrower width.
  No pair, no trade, counted.
- **Exit and costs:** held to expiry, settled at intrinsic from the stock's raw close on the expiry
  session (local bars), capped at the width, or the expiry chain's parity forward where no close is
  held; `core.fees` to open, to close early, and $5 for each leg settled in the money.
- **Excluded,** as item 14: an earnings report between entry and expiry (Dolt's calendar), an
  ex-dividend date inside a call spread (early assignment is not modelled), a suspected unadjusted
  split inside the trade.
- **The names:** every name whose monthly paths from 2020 the end-of-day chain store already holds,
  fetched for other studies, less the leveraged and volatility funds and the index roots; funds and
  single names together. On each session a name counts only while its 50-session median dollar volume
  on raw bars is at least $100M the session before entry. The list is hindsight (the names were
  fetched because they are traded now), declared.
- **The observation:** one trade, its net over the buying power it held (the width less the credit),
  less the 3-month bill on that for its days held.
- **Window, one read:** every entry from 2020-01-22 (Dolt's earnings calendar is exact from here)
  whose expiry the local bars reach when the plan runs, `splits: []`. The board's arms end where its build ends.
- **The bars** (`RULE` in the script), per arm, every one must hold:
  - **capital:** the mean return above zero at a one-sided t of 2 or more;
  - **delta:** above the same entry delta financed on the same capital, at t 2 or more;
  - **tail:** the 99th-percentile one-year drawdown of a bootstrap (10,000 resamples, seed 157, a
    year being the sample's own trades a year) under two years of mean return;
  - Holm at 0.05 across the eleven on the capital and delta bars.
  - Fewer than 100 trades is no verdict.
- **Coverage floor:** an arm with more than 10% of its planned entries unpriced (no stored path, no
  entry chain or no settlement close) is no verdict.
- **Minimum detectable effect:** the run's own spread decides it, reported with each arm.
- **Name split:** not judged. One pooled family.
- **Reported, never judged:** each arm's net, mean, median buying power and exits by kind; the
  reference's two sides; why each signal was dropped and each entry not traded; the kit's long run,
  VIX bands and SPY tail reference.
- **Rival explanations, each with its check:**
  - *A rising market paid every put spread:* the delta bar, and the reference beside it.
  - *Eleven arms, one passes by chance:* Holm across the eleven.
  - *Names chosen by their present:* declared hindsight; a pass is checked forward before any list.
  - *A signal already read:* the retest is said out loud and a pass for it is provisional.
- **Declared limits:**
  - The universe is hindsight.
  - End-of-day marks only: an early exit is taken at the close it would have touched intraday.
  - Early assignment is not modelled; call spreads are an upper bound beside the ex-dividend exclusion.
  - Fills at the working price assume a liquid chain.
  - The board's build reads today's sector map, which favours survivors in the older years.
- **Data and results:** `packages/backtest/scripts/credit_spread_selectors_item157.py`, plan, smoke,
  then study. No fetch: every path read is one the store already holds. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item157/`, and the register records the verdict
  without figures.
- **Forward check:** a passing arm has none yet; a pass proposes one on the credit-spread tab's paper
  list before anything is traded.
- **Decides:**
  - **An arm passes:** a proposal to build the credit-spread tab's list from that selector and side,
    after its forward check.
  - **Every arm fails:** the selectors close; the credit-spread tab keeps no list of its own, and
    manage's spread candidates take no side rule.

```register-row
{
  "title": "Credit-spread selectors on the owner's 2:1 structure, from 2020, on the names the chain store holds",
  "legacy": false,
  "setup": "selection",
  "side": "both",
  "structure": "credit-spread",
  "window": "monthly",
  "measure": "per trade, net over the buying power held less the 3-month bill: the monthly 30-45 days out, the pair at a working credit nearest a third of the width inside 30-40% and at most $350 at risk, entered the session after a setup's or the board's signal, held to expiry (reversion-early: half the credit or 21 days)",
  "expected": "a selector picks names and sides well enough to earn above the bill and beyond the delta it carries",
  "sample": "one run from 2020-01-22 over the names whose monthly paths the store holds, no split; < 100 trades = no verdict; > 10% of planned entries unpriced = no verdict",
  "rule": "RULE: splits [], the kit's three bars at t bar 2 with Holm at 0.05 across the eleven arms on capital and delta, tail (seed 157, 10,000 resamples) at two years of mean return; min 100; coverage 10%",
  "mechanism": "a signal that moves the odds of finishing past the short strike by more than the costs",
  "card": {
    "purpose": "Read whether a chart setup or the signal board picks credit spreads worth selling at the owner's sizing.",
    "hypothesis": "Some setup or the board picks a name and a side well enough that a near-the-money spread earns above the bill and beyond its delta.",
    "hope": "One selector and side the credit-spread tab can list, or a clean close to the selector question.",
    "if_pass": "The passing selector and side become a proposal for the credit-spread tab's list, after a forward check.",
    "if_fail": "The selectors close; the credit-spread tab keeps no list of its own and manage's spread candidates take no side rule."
  },
  "rivals": [
    {"explanation": "a rising market paid every put spread", "check": "the delta bar and the reference"},
    {"explanation": "eleven arms tried", "check": "Holm across the eleven"},
    {"explanation": "names chosen by their present", "check": "declared hindsight; a forward check before any list"},
    {"explanation": "a signal already read", "check": "the retest is said out loud and its pass is provisional"}
  ],
  "scripts": [
    "packages/backtest/scripts/credit_spread_selectors_item157.py"
  ],
  "tests": [
    "packages/backtest/tests/test_credit_spread_selectors_item157_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "Items 14, 15 and 17 read again as one family at the owner's structure, near item 14's failed A' and C'; items 17, 18 and 94 read the mean-reversion signal before, so its pass is provisional."
}
```
