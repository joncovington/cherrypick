# 152. Item 110's weekend put spread held to settlement, read once over every weekend from 2020

Declared 2026-12-15, before any outcome of it is computed. A retest of item 110's `settle` arm only
(the Monday buy-back arm is not re-read). Item 110 read the weekends from 2022-05-16 to 2026-10-23
from a store built for another item and failed on both arms. The full set's near store holds the
Monday expiry at one minute on every Friday from 2020-01-03, so the same trade can be read on about
half as many weekends again, once, with no split. `research/items/item110.md` holds the source and
the mechanism.

- **Question:** does a 40-delta SPX put spread sold at Friday's close and held through the weekend
  to Monday's settlement earn on its capital after costs, and beyond what the same delta held in
  the index earns over the same span?
- **Where the edge would live:** the premium: the weekend share of a one-session put's time value,
  plus put skew. Not the drift, which the delta bar takes out.
- **Look-alikes:** item 110 (the same structure; failed) is the row this retests. Item 22 sold a
  condor across every 1DTE night and failed; items 77 and 78 sold a weekly index put and put spread
  and failed.
- **The entries:** every session D from 2020-01-03 whose closure to the next trading day E spans a
  Saturday: a Friday, or the Thursday before a Friday holiday. Early-close sessions are left out.
  An entry whose expiry falls after the last official close held has not settled and is not read.
  Counted by the calendar and the store's quotes alone, with no outcome read: 354 entries, of which
  three cannot be priced.
- **The structure (`settle`, item 110's, nothing tuned):** at 15:50 ET on D, from that bar's quote
  of the SPXW expiring E: sell the two-sided put below spot whose delta is nearest −0.40 and buy
  the put 25 points under it, one spread. Both legs two-sided and carrying a delta, the credit
  between zero and the width, or the entry is skipped and counted. No stop, no adjustment, nothing
  closed: it settles in cash at E's official close. The script's test holds the short picked, the
  net, the cost and the financed delta equal to item 110's on the same quotes.
- **Spot at entry:** the near store holds no underlying price, so the spot is the expiry's put-call
  parity forward from the same 15:50 bar. Over a weekend the forward and the spot differ by a few
  days' carry.
- **Settlement:** E's official SPX close: the public daily SPX file where it holds the day, else
  the same-day store's close when its source is the index's end-of-day print. The store's
  last-underlying-print closes are never used.
- **Costs and fills:** the verdict fill is the mid less core's slippage on each leg; core's fee
  schedule to open and per in-the-money leg at settlement. The script states its costs config, so
  the home config cannot move a verdict. The mid is reported beside it.
- **Data:** `SPX-near-1m.db` for the entry quotes and `SPX-60s-full.db` for the closes past the
  public file's end. No fetch.
- **Windows:** one run, one read, no split (`splits: []`). Item 110 read 2022-05-16 to 2026-10-23
  of these weekends for this arm, and item 22 read those nights, so **a pass is provisional by
  declaration**; the part item 110 read and the part it did not are reported apart.
- **The rule (`RULE`), the three bars on the spread's entries:**
  - capital: the net less the 3-month bill on its buying power (the width less the credit) over the
    calendar days from D to E, one-sided t at 2.0 or more;
  - tail: 10,000 draws, seed 152, the sample's own entries a year, at two years of mean net;
  - delta: the net less the spread's entry delta in index shares, held from the entry forward to
    E's close and financed on the same capital, t at 2.0 or more;
  - fewer than 100 entries is no verdict;
  - coverage: more than 10% of the weekend entries unpriced is no verdict, item 110's floor.
- **Minimum detectable effect:** a trade keeps at most its credit and loses at most its width; the
  run reports the effect its own spread of nets can detect at the t bar.
- **Reported, never judged:** the mid fill; costs and the mean at 1.5 times costs; the five worst
  entries with their financed delta; three-day closures apart from longer ones; legs finishing in
  the money; the mean financed delta beside the mean net; the part item 110 read apart from the
  rest; each skip's reason; and the long run's VIX band split and tail beside SPY's.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose. The delta bar.
  - *A calm span:* the window now holds 2020 and 2022 as well as April 2025; the VIX band split.
  - *The tail:* the tail bar, and the five worst entries.
  - *Fills:* the verdict fill concedes slippage; the mid is reported beside it.
  - *The weekends item 110 read carry it:* the unread part reported apart; a pass is provisional.
- **Declared limits:** the entry is the 15:50 bar's quote and nothing inside the minute; the spot
  is a parity forward, not a print; the bill runs over calendar days to E; the weeknight placebo
  and the setting neighbours item 110 reported are not repeated here.
- **Expected, recorded before the run:** a fail, as item 110 found on the later weekends: the
  spread's net is mostly the index's drift on its delta.
- **Data and results:** `packages/backtest/scripts/weekend_settle_item152.py`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item152/`, and the register records the verdict
  without figures.
- **Decides:**
  - **A pass:** a paper arm in automations as its forward check, with a `forward` block declared
    before it trades. Nothing live.
  - **A fail or no verdict:** the weekend put spread is closed.

```register-row
{
  "title": "Item 110's weekend put spread held to settlement, read once over every weekend from 2020",
  "legacy": false,
  "setup": "close-to-next-session",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "overnight",
  "measure": "per weekend entry, the net over the spread's buying power less the 3-month bill on it for the days held: at 15:50 ET on the last full session before a closure spanning a Saturday, sell the SPXW put expiring the next trading day whose delta is nearest -0.40 and buy the put 25 points under it, one spread at the mid less core's slippage, held to that expiry's official close",
  "expected": "a fail: as item 110 found on the later weekends, the net is mostly the index's drift on the spread's delta",
  "sample": "one run over every weekend entry the full set's SPX near store holds from 2020-01-03, no split; item 110 read 2022-05-16 to 2026-10-23 of them, so a pass is provisional; under 100 entries is no verdict; more than 10% of entries unpriced is no verdict",
  "rule": "RULE: splits [], the kit's capital and delta bars at t bar 2, the tail bar (seed 152, 10,000 resamples) at two years of mean net, min 100 entries, coverage 10%; reported, never judged: the mid fill, costs at 1.5 times, the worst entries, closure length, the part item 110 read apart, the VIX band split and the SPY reference",
  "mechanism": "a put expiring the session after a weekend is priced as if the closure traded, so its seller is paid for days on which the index cannot move, plus put skew",
  "card": {
    "purpose": "Read item 110's weekend put spread again on every weekend held since 2020, about half as many again as its first read.",
    "hypothesis": "A put spread sold at Friday's close and held to Monday's settlement earns more than the bill on its capital, and more than the same delta held in the index.",
    "hope": "A firm answer on whether the weekend pays a put seller anything beyond the index's own drift.",
    "if_pass": "A paper arm is added to automations as a forward check, declared before it trades; nothing live changes.",
    "if_fail": "The weekend put spread is closed and nothing is built."
  },
  "rivals": [
    {"explanation": "it is the index's drift on the spread's delta", "check": "the delta bar"},
    {"explanation": "a calm span", "check": "the window holds 2020 and 2022; the VIX band split is reported"},
    {"explanation": "a few weekends decide it", "check": "the tail bar and the worst entries"},
    {"explanation": "fills", "check": "the verdict fill concedes slippage; the mid is reported beside it"},
    {"explanation": "the weekends item 110 read carry it", "check": "the unread part reported apart; a pass is provisional"}
  ],
  "scripts": [
    "packages/backtest/scripts/weekend_settle_item152.py"
  ],
  "tests": [
    "packages/backtest/tests/test_weekend_settle_item152_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 110's settle arm on the full set's near store from 2020, one read on the three bars with no split; item 110 read the later weekends from another store, and item 22 read those nights."
}
```
