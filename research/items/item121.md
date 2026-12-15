# 121. Weeklyput's experiment as the weekly-put automations, each judged forward on its own

*Source: #1896, the owner's calls of 2026-12-06: run weeklyput's experiment as automations beside
weeklyput, a new item rather than item 69's or item 112's record carried over, one forward check per
name. The seven automations shipped off in #1917. Declared before the group's first entry; none has
traded.*

- **Question:** do the seven weekly-put automations, read forward one at a time, run at or below zero,
  or clearly below it, once enough cycles have settled to say? This is weeklyput's trade in the rules
  engine, recorded fresh. Nothing here says the trade has an edge: item 78 failed the spread, and
  item 69 is still collecting for the naked put.
- **Where the edge would live:** item 57's **risk premium** (buyers pay above expected variance for
  protection against the index falling), and for the spreads less what the long put costs. This item
  does not re-judge items 57, 69, 78 or 112.
- **Look-alikes:**
  - item 57, the naked put and its verdict;
  - item 69, the naked put in paper in `packages/weeklyput`, on the same names and cycles;
  - item 75, the automations engine and its arms;
  - item 78, the spread and its fail;
  - item 112, the spread in paper in `packages/weeklyput`, on the same names and cycles.
- **The automations** (`packages/automations`, group `weekly-put`):
  - `weekly-put-spx`, `weekly-put-spy`, `weekly-put-qqq`, `weekly-put-iwm`: one put sold at the
    quoted put nearest 0.10 delta, bracketed;
  - `weekly-put-spread-spy`, `weekly-put-spread-qqq`, `weekly-put-spread-iwm`: the same put and one
    bought at the quoted put nearest 0.03 delta, bracketed, with a spread that takes no credit at the
    mids refused (`mid_price`, `min` 0.01).
  - Each is on the weekly cycle of 7 days (item 57's calendar: no standard monthly, no weekly sharing
    a session with a monthly), entered 15:45 to 15:55 with nothing filled after it, a half day
    refused, one contract, at most two open, held to the expiry's posted close and settled at
    intrinsic.
- **Where they differ from weeklyput, each said out loud:**
  - *The delta* is the stream cache's greeks, not item 57's Black delta on the parity forward. The two
    can place a different strike on the same tick.
  - *An in-the-money ETF put* at the close is settled at intrinsic with the engine's cash-settlement
    charge, where weeklyput books an assignment round trip. The engine models no delivered shares.
  - *The naked put's capital* is its maximum loss at the mid (the strike times 100 less the credit),
    where weeklyput's is the strike times 100. A spread's is the width times 100 less the credit in
    both.
  - *Early assignment* is flagged (`assignment_exposed_at`), never booked, as in weeklyput.
- **Measured:** each position's `net_pnl` (the verdict fill) over its `capital`; per cycle, the mean
  over that automation's positions, which is its one position. Each automation is judged alone; the
  names are not pooled, and nothing is pooled with weeklyput's record.
- **Forward check, declared now** (the row's `forward` blocks, one per automation, read by `run.py
  forward-checks`):
  - the cycle mean of `net_pnl` per `capital` from 2027-01-04, the group's start and the first
    full-day entry session after the declaration (2026-12-24's cycle enters on a half day and is
    refused);
  - collecting until 30 cycles; then kill at a t of -2 or below, drift at a mean at or under zero,
    confirm otherwise;
  - judged on paper alone (`reference: null`): item 57's and item 78's per-cycle figures are not in a
    field the check can read, and the vendor data behind them is under the licence's purge;
  - each spread is read with its naked twin on the same name beside it.
- **Reported, never judged:**
  - refusals by reason (`strike:<leg>`, `off_cycle`, `mid_price`), and cycles missed;
  - the share of ETF short puts flagged assignment-exposed.
- **Not built, said out loud:** no reader puts an automation beside weeklyput's arm on the same name
  and cycles, or lists the cycles where the two picked a different strike. The two ledgers are
  separate modules; the comparison is open work on #1896, not part of this item's evidence.
- **Rival explanations, each with its check:**
  - *The cache's delta places a different put from weeklyput's.* **Check:** none yet; said, not
    tested. Each automation is judged on its own record, never against weeklyput's.
  - *The stream band misses the target delta.* **Check:** `strike:<leg>` refusals and missed cycles
    are reported; the bracket refuses rather than take the band's edge.
  - *Early assignment on an ETF put.* **Check:** assignment-exposed flags counted; the ETF names stay
    an upper bound.
  - *A calm forward year.* **Check:** the check judges the sign and a clear shortfall only.
- **Declared limits:** one contract a name; no share carried past the expiry session; a real
  assignment over a weekend is not in the number.
- **Measurement boundary:** switching the group on, with `groups.weekly-put.start` 2027-01-04.
  `since` is a floor: nothing enters before the group is switched on, so a later switch-on starts the
  record at its first entry with the blocks unchanged. Weeklyput's rules are unchanged, and it runs
  beside the group until item 69 has its 40 cycles.
- **Data:** the automations' ledger, read-only through `core.ledgers`. Nothing is fetched.
- **Decides:**
  - **A kill:** a recommendation to switch that automation off. The switch is the user's call, never
    a config change made by the check.
  - **A drift:** the automation keeps recording, and the reading says so.
  - **A confirm:** no live proposal comes from this item. The automations have no live path, and a
    live proposal would need a backtest on data the suite can still read, declared before it runs.

```register-row
{
  "title": "Weeklyput's experiment as the weekly-put automations, each judged forward on its own",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "short-put",
  "window": "weekly",
  "measure": "per automation of packages/automations group weekly-put (the put nearest 10 delta by the stream cache's greeks, bracketed, sold 15:45 to 15:55 7 days before a non-monthly weekly expiry, alone on SPX, SPY, QQQ and IWM or with the put nearest 3 delta bought on SPY, QQQ and IWM, held to the posted close): net over its capital (a naked put's maximum loss at the mid, a spread's width x 100 less the credit), the mean per cycle",
  "expected": "no prior: item 78 failed the spread and item 69 is still collecting for the naked put, so the forward record is expected to be small and noisy",
  "sample": "every settled cycle from the group's start (2027-01-04); each automation's check collects until 30 cycles",
  "rule": "one forward check per automation on paper alone: from 30 cycles, kill at a t of -2 or below, drift at a mean at or under zero, confirm otherwise; a kill is a recommendation to switch that automation off, never a config change",
  "mechanism": "item 57's index put premium, less the long put's cost for the spreads; recorded in the rules engine, never pooled with weeklyput's record",
  "card": {
    "purpose": "Record weeklyput's weekly put experiment in the automations engine, each name judged on its own.",
    "hypothesis": "Each weekly-put automation earns above zero on its capital per cycle in paper.",
    "hope": "The engine records the same trade weeklyput does, so the module can retire into it.",
    "if_pass": "The automation keeps recording; no live proposal comes from paper alone.",
    "if_fail": "Switching that automation off is put to the owner; nothing changes on its own."
  },
  "rivals": [
    {
      "explanation": "the cache's delta places a different put from weeklyput's",
      "check": "none yet: said, not tested; each automation is judged on its own record, never against weeklyput's"
    },
    {
      "explanation": "the stream band misses the target delta",
      "check": "strike refusals and missed cycles reported; the bracket refuses rather than take the band's edge"
    },
    {
      "explanation": "early assignment on an ETF put",
      "check": "assignment-exposed flags counted; the ETF names stay an upper bound"
    },
    {
      "explanation": "a calm forward year",
      "check": "the check judges the sign and a clear shortfall only"
    }
  ],
  "forward": [
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-spx", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-spy", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-qqq", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-iwm", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-spread-spy", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0, "beside": ["weekly-put-spy"]},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-spread-qqq", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0, "beside": ["weekly-put-qqq"]},
    {"module": "automations", "schema": "automations_trade", "arm": "weekly-put-spread-iwm", "measure": "cycle_mean", "field": "net_pnl", "per": "capital", "since": "2027-01-04", "min_obs": 30, "reference": null, "kill_z": -2.0, "drift_z": -1.0, "beside": ["weekly-put-iwm"]}
  ],
  "scripts": [],
  "tests": [
    "packages/automations/tests/test_weekly_put.py",
    "packages/orchestrator/tests/test_forward_weekly_put_group.py"
  ],
  "results": []
}
```
