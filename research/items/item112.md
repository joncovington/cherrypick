# 112. Item 78's 3-delta put spread in paper, beside the naked weekly put

*Source: the user, 2026-12-01 ("For the weeklyput experiment... can we run put spreads in parallel?
What is your suggestion for wing width?", then "yes, write the declaration and build it"), after
reading item 78's fail. Item 78 failed both spread arms on every bar, and its fail branch said short
index puts at 7 days are closed for the suite in both forms. The user chose to run the defined-risk
version in paper anyway, to watch it trade at real quotes, as they did with the ladder. Nothing here
says the trade has an edge. Declared here before the arm's first entry.*

- **Question:** what does item 78's `long3` spread do when it is sold at the close of a real session
  off the stream cache and held to the posted close? And does its paper record run at or below zero,
  or clearly below its own spread, once enough cycles have settled to say?
- **Where the edge would live:** item 57's **risk premium** (buyers pay above expected variance for
  protection against the index falling), less what the long put costs. Item 78 found that the
  defined-risk version did not earn the bill on its buying power, did not earn back a bad year within
  a year, and earned no more than its own delta. This item does not re-judge item 78. It records the
  same trade forward.
- **Look-alikes:**
  - item 78, the rule and its verdict;
  - item 69, item 57's naked put in paper in the same module and on the same cycles;
  - item 77, the naked put under the three bars;
  - item 110, a put spread sold into the weekend.
- **The arm:** `packages/weeklyput`, arm `spread-long3`.
  - **The short leg** is item 69's put exactly: the calendar, the entry session, the 15:45 to 15:55
    window with nothing filled after it, the half-day refusal, and the put nearest 10 delta with its
    bracket refusal.
  - **The long leg** is one put bought with it, item 78's `long3`. Among the quoted puts strictly below
    the short strike with a positive bid and an implied vol, it is the one whose delta is nearest 0.03.
  - **Two refusals paper adds,** each retried on the next tick of the window:
    - a 0.03 the quoted puts below the short do not bracket (`long_not_bracketed`), because the
      stream band may stop short of it;
    - a spread that takes no credit at the mids (`no_credit`), which item 78 skipped.
  - **Fills and costs:**
    - one contract a name, both legs at mid;
    - `core.fees`' slippage on both legs;
    - the opening fee for two legs with one sold;
    - held to the expiry's posted close and settled at intrinsic, with each in-the-money leg's
      charge: the cash-settlement fee on an index leg, an assignment round trip on an ETF leg. The
      ETF charge is an upper bound when both legs finish in the money, item 78's convention.
- **Names:** SPY, QQQ and IWM. **SPX is left out, a deviation from item 78, said out loud:** a 10- to
  3-delta SPX spread is tens of points wide, so one contract risks several thousand dollars, far
  beyond the account any later proposal would be sized to. The naked arm keeps all four names, as item
  69 declared.
- **Buying power (capital):** the width times 100, less the credit, item 78's. It is the same in a
  cash account and under Reg T for a defined-risk spread.
- **Measured:** each spread's net over its capital; per cycle (one expiry), the equal-weight mean over
  the names that traded it. The naked arm's same names and cycles are reported beside it. The short
  put is the same one, so the gap between the two is what the long put cost and what it saved.
- **Forward check, declared now** (the row's `forward` block, read by `run.py forward-checks`):
  - the cycle mean of `net_pnl` per `capital` from the first entry session (2026-12-04);
  - collecting until 30 cycles; then kill at a t of -2 or below, drift at a mean at or under zero,
    confirm otherwise;
  - judged on paper alone (`reference: null`). Item 78's result does not hold its per-cycle figures in
    a field the check can read, and the vendor data behind it is under the licence's purge, so it
    cannot be re-read.
- **Reported, never judged:**
  - once 80 cycles have settled (item 78's floor), item 78's three bars on the paper cycles;
  - refusals by reason, and names missed;
  - the share of ETF short legs flagged assignment-exposed;
  - the naked arm's same cycles beside it.
- **Rival explanations, each with its check:**
  - *A close-of-session quote is not the replay's end-of-day quote.* No replay of these cycles can be
    built now: the vendor's chains end with the licence. **Check:** none; this is said, not tested.
    The paper record is the arm's only evidence.
  - *The stream band misses the 3-delta strike.* **Check:** `long_not_bracketed` refusals and missed
    names are reported. The band is 1.5% to 12% under spot, which holds a 3-delta 7-day put up to an
    implied vol of about 45%, so a week more volatile than that is refused, never filled with the
    wrong strike.
  - *Early assignment of the short ETF leg.* **Check:** assignment-exposed flags are counted, and the
    ETF names stay an upper bound.
  - *A calm forward year.* **Check:** the forward check judges only the sign and a clear shortfall; the
    tail is read at 80 cycles, beside, never judged.
- **Declared limits:** one contract a name; no share carried past the expiry session (an assigned
  ETF leg is booked as sold at the same close, the module's convention); a real assignment over a
  weekend is not in the number.
- **Measurement boundary:** the arm is added on 2026-12-04, its first entry session, with a
  `measurement_breaks` row `arm_added:spread-long3` in the module's ledger. The naked arm's rule is
  unchanged; its record is not pooled with this arm's.
- **Data:** the module's ledger, read-only through `core.ledgers`. Nothing is fetched.
- **Decides:**
  - **A kill:** a recommendation to switch the arm off. The switch is the user's call, never a config
    change made by the check.
  - **A drift:** the arm keeps recording, and the reading says so.
  - **A confirm:** no live proposal comes from this item. Item 78 failed, so a live proposal would
    need a new backtest on data the suite can still read, declared before it runs.

```register-row
{
  "title": "Item 78's 3-delta put spread in paper, beside the naked weekly put",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "weekly",
  "measure": "per paper spread of packages/weeklyput arm spread-long3 (item 78's long3: the put nearest 10 delta sold at the close 7 days before a non-monthly weekly expiry, the put nearest 3 delta below it bought, held to the posted close) on SPY, QQQ and IWM: net over its capital (width x 100 less the credit); per cycle, the equal-weight mean over the names that traded it",
  "expected": "no prior: item 78 failed this trade on every bar, so the forward record is expected to be small and noisy, its tail read only beside",
  "sample": "every settled cycle from the arm's first entry session (2026-12-04); the forward check collects until 30 cycles; item 78's three bars are reported beside once 80 cycles have settled",
  "rule": "the forward check on paper alone: from 30 cycles, kill at a t of -2 or below, drift at a mean at or under zero, confirm otherwise; a kill is a recommendation to switch the arm off, never a config change",
  "mechanism": "item 57's index put premium less the cost of the long put; item 78 found it did not pay for its capital, its tail or its delta",
  "rivals": [
    {
      "explanation": "a close-of-session quote is not the replay's end-of-day quote",
      "check": "none possible: no replay of these cycles can be built once the vendor's chains are gone; said, not tested"
    },
    {
      "explanation": "the stream band misses the 3-delta strike",
      "check": "long_not_bracketed refusals and missed names reported; the band holds a 3-delta 7-day put up to about 45% implied vol"
    },
    {
      "explanation": "early assignment on the short ETF leg",
      "check": "assignment-exposed flags counted; the ETF names stay an upper bound"
    },
    {
      "explanation": "a calm forward year",
      "check": "the check judges the sign and a clear shortfall only; the tail is reported beside at 80 cycles"
    }
  ],
  "forward": {
    "module": "weeklyput",
    "schema": "weeklyput_put",
    "arm": "spread-long3",
    "measure": "cycle_mean",
    "field": "net_pnl",
    "per": "capital",
    "since": "2026-12-04",
    "min_obs": 30,
    "reference": null,
    "kill_z": -2.0,
    "drift_z": -1.0,
    "beside": ["unhedged"]
  },
  "scripts": [],
  "tests": [
    "packages/weeklyput/tests/test_spread.py"
  ],
  "results": []
}
```
