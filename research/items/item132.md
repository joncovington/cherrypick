# 132. The earnings module's iron condor with every paper gate it can be given, from 2020

*Source: the user, 2026-12-12. The earnings paper ledger's `strat_test:iron_condor` made money from
2026-07-15, but item 131's replay of every event on the same names in the same months did not: on the
events paper traded the replay agreed with paper, and the events paper did not trade lost. The user
asked which gates choose paper's trades, and whether that choice can be repeated on future reports.
The user settled the scope the same day: item 31's gated condor plus the three gates item 31 left off,
2020 to now, under today's deployed screen with the 0.85 x straddle expected move. Declared here before
any of it is computed.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names item 66 (a long straddle across
a report, the other side of the premium) and item 131 (below). **Item 31** (failed) replayed the module's own admission for
the condor (price, term structure, at-the-money spread, weekly options, average volume, its own
point-in-time dollar-volume and spread tests) on 2020-01-22 to 2026-07-14 and found it lost after
costs. It left three of the module's gates off: the open-interest floor (the end-of-day store held no
open interest), the option-volume floor, and the realized-move dispersion ceiling; it reported its
trades split at the dispersion ceiling but never gated on it. **Item 131** (failed) traded every event
on these 187 names, 2020-01-22 to 2026-12-04, with no screen but the expected-move floor and the
front-expiry cap. This item reads the same events and the same years as both: **the window is spent**,
so a pass here is weak evidence, and the declaration says so. What it adds is the three gates, applied
on top of item 31's admission, and a reading of how far the replayed gates agree with what paper chose.

- **Question:** does the earnings module's condor, admitted by every paper gate the history can
  reproduce, earn on its capital after costs from 2020, where the condor under fewer gates did not?
- **Where the edge would live:** a **risk premium** on the event, kept only where the gates pick names
  whose report moves are steady (dispersion), and whose options trade enough that the fill is real
  (open interest, option volume). **What would falsify it:** the gated condor's net on capital is zero
  or negative after costs, or its pass rests on one half of the window or one half of the names.
- **The events:** item 131's, imported (`events()`): Dolt's `earnings_calendar` rows with a stated
  timing from 2020-01-22 through 2026-12-04 on the 187 names, each with its front weekly, an early-close
  entry session left out.
- **The universe (187 names):** item 131's: item 31's 141 names and the 46 more the paper condor
  traded. Both lists are hindsight; results on each are reported apart.
- **The replay:** item 31's (`earnings_item31.Study`): the earnings module's own admission, order,
  sizing and management code run over the end-of-day chains through item 31's fake broker, with item
  31's study config (the screen deployed on 2026-10-30; win rate, IV/RV and market cap recorded, not
  gated; the 0.85 x straddle expected move; the module's wing bands; one contract a leg; a $5,000
  risk cap). The condor only; no paired control.
- **The three gates added, at the module's deployed values and definitions:**
  - **Open interest:** the front expiry's open interest over every strike and both rights on the
    entry session, from the open-interest store (`fetch-oi`), at least 2,000. A name-day the store
    does not hold is rejected, as the module rejects an unverified open interest.
  - **Option volume:** the front expiry's day volume over every strike and both rights, at least 500.
    None is a reject.
  - **Dispersion:** the population standard deviation of the previous eight absolute reaction moves,
    at most 0.25. A name with fewer than two earlier reports is not gated, as in the module.
- **The exit (judged):** item 31's `managed`, the module's own: the 50% take profit, the stop at 1.5
  times the credit, the PEAD close and the backstop, each seen at a session's close. Costs as item 31:
  core's fees, the module's slippage share of the spread, the settlement fee. Columns that add up.
- **What each trade carries to the kit:** net in whole-position dollars, capital at risk as buying
  power, calendar days held, and the Treasury 3-month yield as the bill. A condor is neutral: no delta
  bar.
- **Windows (the suite's split):** the earnings calendar starts in 2020, so this study has **no design
  part**. One run, judged once: `splits: []`.
- **The rule (`RULE` and `HALVES` in the script); a pass needs both:**
  - **`RULE`:** the kit's capital and tail bars on the one arm `gated`: capital at one-sided t of at
    least 2.0; tail, 10,000 resamples, seed 132, a year at the sample's own rate. Fewer than 150
    trades is no verdict.
  - **`HALVES`:** mean net over capital at risk above zero in each time-half (split 2023-07-01) and in
    each name-half (`robustness.name_half`). A pass the bars give that fails here is recorded as a
    fail, with the half named.
- **Coverage floor:** an event the replay cannot build (no chain, no back chain, no quote on a leg, over
  the risk cap) is counted by reason. No share of them is declared as a no-verdict floor; the counts are
  reported beside the verdict.
- **Minimum detectable effect:** computed by the run from the spread of its own trades, stated beside
  the verdict.
- **Reported, never judged:**
  - **`base`** (item 31's admission alone, over this window), **each gate alone**, and the trades each
    gate turns away, each with its count, net, mean on capital and win rate.
  - **The paper window** (2026-07-15 to 2026-12-04) apart, for `base` and `gated`. It is far under
    `min_n` and decides nothing.
  - **Beside the paper ledger** (`strat_test:iron_condor`, closed rows), over the paper window, by name
    and entry session: paper trades the gates admit, paper trades the gates turn away (by gate), paper
    trades the replay never traded, and gated events paper skipped, with each side's net. This tells
    "the gates do not help" apart from "the replayed gates are not paper's gates".
  - Net, gross, fees and slippage; win rate; the worst 5% mean and the worst 2% share of losses; exits
    by kind; item 31's other exits on the same entries (`first_morning`, `held_to_expiry`,
    `no_pead`); every year; both halves; item 31's names apart from the paper names; the 20 worst
    trades; skips by reason; the long run.
- **Rival explanations, each with its check:**
  - *The paper's run was a good stretch, not its gates:* the gated arm over 2020 to now decides it,
    with the paper window reported apart.
  - *The replayed gates are not paper's gates:* the agreement with the paper ledger above.
  - *A few large reports decide it:* the worst 2% share and worst 5% mean are reported, and a pass
    must hold in both halves of the window and of the names.
  - *The window is spent:* said out loud above; a pass here is put to the user as a forward test, never
    as a finished answer.
- **Declared limits:**
  - End-of-day chains: entry at the entry session's close, not the module's 15:30 to 15:55 window; a
    target or stop is seen only at a session's close.
  - The option volume is the whole day's; paper reads it at entry, before the close.
  - The open interest is the vendor's for the entry session (the prior close's count).
  - The suite's liquidity verdict, which paper has gated on since 2026-10-28, has no history; item 31's
    point-in-time dollar-volume and spread tests stand in for it.
  - The gates paper applied before 2026-08-25 (win rate, IV/RV, market cap) and the event-move
    expected move it has used since 2026-11-06 are not replayed (the user's call).
  - Both name lists are hindsight.
- **Data and results:** `packages/backtest/scripts/earnings_condor_gates_item132.py`, on the study
  kit's end-of-day chain mode, queued with `run.py queue-chain`: the plan, the open-interest plan and
  fetch, a 20-path sample fetch and a smoke, the full chain fetch, then the study. It reads the
  end-of-day chain store, the open-interest store, Dolt's `earnings`, `stocks` and `options` databases,
  the Treasury curve and the paper ledger's closed condors. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item132/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the full gate set is what makes the condor earn. Because the window is spent, it is put
    to the user as a forward test of the gated condor at a declared boundary, not as a change to the
    module.
  - **A fail or no verdict:** the gates the history can reproduce do not make the earnings condor earn,
    and paper's results since 2026-07-15 are put down to the stretch, the intraday entry and exits, or
    the gates the history cannot reproduce. Retiring `strat_test:iron_condor`, or a study of its
    intraday exit, is put to the user.

```register-row
{
  "title": "The earnings module's iron condor with every paper gate it can be given, from 2020",
  "legacy": false,
  "setup": "earnings-premium",
  "side": "neutral",
  "structure": "options",
  "window": "weekly",
  "measure": "item 131's events (Dolt earnings_calendar stated-timing reports 2020-01-22 to 2026-12-04 on 187 names) replayed through item 31's Study (the earnings module's own admission, order, sizing and managed exit over end-of-day chains, the 2026-10-30 screen, the 0.85 x straddle expected move), condor only, then gated on front-expiry open interest >= 2,000, front-expiry option volume >= 500 and realized-move dispersion <= 0.25",
  "expected": "the gated condor's net clears the bill on its capital at risk at t 2.0 with a tail a year's net covers, and stays above zero in both time-halves and both name-halves",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged once; the window is spent: item 31 read 2020-01-22..2026-07-14 for the module's gated condor and item 131 read 2020-01-22..2026-12-04 on these names; the paper condor's 2026-07-15..2026-12-09 results were seen before this was declared; < 150 trades = no verdict",
  "rule": "RULE: splits [], the kit's capital and tail bars on the one arm gated, t bar 2.0, tail a year at the sample's rate, 10,000 resamples, seed 132, no delta bar (a neutral structure); HALVES: mean net over capital at risk > 0 in each time-half (2023-07-01) and each name-half; a pass needs both",
  "mechanism": "the implied move into a report overstates the move that follows, and the premium survives costs only where the name's moves are steady and its options trade enough for the fill to be real",
  "card": {
    "purpose": "Find out whether the earnings paper condor's gates are what made it earn, by replaying every gate the history can give it from 2020.",
    "hypothesis": "The open-interest, option-volume and move-dispersion gates that item 31 left off pick the reports the condor earns on.",
    "hope": "The gated condor clears the capital and tail bars and holds in both halves of the window and of the names.",
    "if_pass": "The gated condor is put to the user as a forward test at a declared boundary, since the window has been read before.",
    "if_fail": "The paper condor's results are put down to its stretch or its intraday fills, and retiring it or a study of its intraday exit is put to the user."
  },
  "rivals": [
    {
      "explanation": "the paper's run was a good stretch, not its gates",
      "check": "the gated arm over 2020 to now decides it; the paper window is reported apart"
    },
    {
      "explanation": "the replayed gates are not paper's gates",
      "check": "the admission beside the paper ledger over the paper window: admitted, turned away by gate, never traded, and gated events paper skipped"
    },
    {
      "explanation": "a few large reports decide the result",
      "check": "the worst 2% share and worst 5% mean reported; a pass must hold in both time-halves and both name-halves"
    },
    {
      "explanation": "the window is spent",
      "check": "said out loud in the declaration; a pass is put to the user as a forward test, never as a finished answer"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/earnings_condor_gates_item132.py"
  ],
  "tests": [
    "packages/backtest/tests/test_earnings_condor_gates_item132_script.py"
  ],
  "results": []
}
```
