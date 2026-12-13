# 120. Item 27's decay exit read forward in paper, against the fixed target beside it

*Source: #1135 (tracked in #1873), the forward check item 27 passed without. The owner chose the
measure on 2026-12-06: the paired change in the two arms' marked values, counted where their books
differ, judged on paper alone. Declared before any of the ladder's paper record is read for it.*

- **Question:** in paper, does the ladder's `decay` arm (item 27's decaying target) keep pace with
  `once` (the fixed 104% target it replaced as the default) once the two hold different lots? Item
  27 judged a shorter longest hold at no more than two points a year of return. Paper cannot read a
  longest hold for years, but it can read the return side within weeks of the books parting.
- **Where the edge would live:** item 27's **payoff shaping**. A lot bought early in a long fall
  waits for a rebound a leveraged fund may not make; `decay` lowers what it waits for after day 30.
  The cost is selling lots that `once` would have sold later at its full target.
- **Look-alikes:**
  - item 26, the ladder and its once-3 base (a rejected look-alike: its fixed target failed on index
    funds against holding);
  - item 27, the rule this reads forward, not re-judged here;
  - item 95, the ladder's paper rules at one-minute resolution (a rejected look-alike);
  - item 96, the paper arms with overnight hours;
  - item 112, a paper arm judged forward on paper alone.
- **The arms:** `packages/ladder`, paper arms `decay` (judged) and `once` (its base). Both enter
  `once`, on the same funds and caps, each with its own book. For a lot's first 30 days the two
  targets are the same, so the books are identical until `decay` sells a lot `once` still holds;
  after that `decay` may buy a dip `once`'s full cap skips.
- **Measured (`paired_marked`):** each arm's marked value at a session's last usable tick: the net
  of the lots it has sold plus each lot it holds at the fund's bid, before closing costs
  (`core.excursions.armmarked`, `by_session`). Per session S, the change from the session before in
  (`decay` minus `once`). Counted only where the two open books (fund, buy session, capital) differ at
  the close of S or of the session before, or the change is not zero: while the books match, the
  arms hold the same lots and their difference says nothing. A session where either arm has no mark,
  and the one after it, are skipped, never bridged. Positive means `decay` gained on `once`.
- **Forward check, declared now** (the row's `forward` block, read by `run.py forward-checks`):
  - from 2026-12-07, the first session after the declaration; lots already open then count, their
    changes from that session on;
  - collecting until 30 counted sessions; then kill at a t of -2 or below, drift at a mean at or
    under zero, confirm otherwise;
  - judged on paper alone (`reference: null`): `once` beside it is the reference. Item 27's result
    holds per-name hold and return figures over years, nothing per paper session.
- **Rival explanations, each with its check:**
  - *Shorter holds bought by selling losers.* **Check:** the measure is the return side itself; a
    `decay` that sells at breakeven or 95% what `once` later sells at 104% reads below zero.
  - *The books never part.* **Check:** with every dip recovering inside 30 days the check stays
    collecting, and that is the reading: `decay` never engaged.
  - *One fund carries it.* **Check:** none in the judged number, which sums funds; said, not tested.
  - *Marks at the bid flatter a held lot.* **Check:** both arms are marked alike, and a sale's fees
    are a small share of the paired change.
- **Declared limits:** gross at the bid, before the closing fees; a session's value is its last
  usable tick, extended hours included, as the snapshots keep them; nothing is fetched.
- **Measurement boundary:** none. No arm, rule or cap changes; this reads what paper records.
- **Data:** the ladder's paper ledger, read-only through `core.ledgers` and
  `core.excursions.armmarked`.
- **Decides:**
  - **A kill:** `decay` is clearly behind `once`. A recommendation to review it as the ladder's
    default exit, never a config change made by the check.
  - **A drift:** the record keeps going and the reading says so. Item 27 allowed a small return cost
    for its shorter holds, so a drift is not a fail of item 27.
  - **A confirm:** `decay` stays the default exit; item 27's hold result stands unread forward.

```register-row
{
  "title": "Item 27's decay exit read forward in paper, against the fixed target beside it",
  "legacy": false,
  "setup": "dip-buy",
  "side": "bullish",
  "structure": "shares",
  "window": "multi-day",
  "measure": "per session, the change in packages/ladder paper arm decay's marked value (sold-lot net plus open lots at the bid, gross) less arm once's, counted where their open books differ at either close or the change is not zero",
  "expected": "no prior: item 27 accepted a small return cost for shorter holds, so a mean near zero is what it predicts",
  "sample": "every paper session from 2026-12-07 whose books differ; the check collects until 30 counted sessions",
  "rule": "the forward check on paper alone: from 30 counted sessions, kill at a t of -2 or below, drift at a mean at or under zero, confirm otherwise; a kill is a recommendation to review decay as the default exit, never a config change",
  "mechanism": "item 27's payoff shaping: decay waits for less rebound after day 30, at the cost of selling lots once would sell later at its full target",
  "card": {
    "purpose": "Read item 27's decaying target forward in paper against the fixed target running beside it.",
    "hypothesis": "Once the two arms hold different lots, decay keeps pace with once on marked value.",
    "hope": "The shorter holds item 27 found cost little or nothing in paper.",
    "if_pass": "Decay stays the ladder's default exit and the reading is recorded.",
    "if_fail": "Decay as the default exit is put to the owner for review; nothing changes on its own."
  },
  "rivals": [
    {
      "explanation": "shorter holds bought by selling losers",
      "check": "the measure is the return side itself, so selling early below once's later target reads below zero"
    },
    {
      "explanation": "the books never part",
      "check": "the check stays collecting, which says decay never engaged"
    },
    {
      "explanation": "marks at the bid flatter a held lot",
      "check": "both arms are marked alike; closing fees are small against the paired change"
    }
  ],
  "forward": {
    "module": "ladder",
    "schema": "ladder_lot",
    "arm": "decay",
    "base": "once",
    "measure": "paired_marked",
    "since": "2026-12-07",
    "min_obs": 30,
    "reference": null,
    "kill_z": -2.0,
    "drift_z": -1.0
  },
  "scripts": [],
  "tests": [
    "packages/orchestrator/tests/test_forward_paired.py"
  ],
  "results": []
}
```
