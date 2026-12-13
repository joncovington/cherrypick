# 133. The earnings paper condor's own selection rule, replayed from 2020 and held to paper's picks

*Source: the user, 2026-12-12. Item 132 failed, but its replay admitted only a minority of the paper
condor's trades over the paper window. Its admission carried item 31's own point-in-time spread and
dollar-volume tests, stricter than paper's screen, so it did not test paper's selection. The user
asked how to test paper's actual selection and chose this design: item 132's replay with item 31's
point-in-time tests off, and a declared agreement with paper's picks that must hold before any
verdict. Declared here before any of it is computed.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names item 66 (a long straddle across
a report, the other side of the premium), item 131 and item 132. **Items 31, 131 and 132** (all failed) read these names and years: 31 the module's
condor under its own and item 31's tests to 2026-07-14, 131 every event with no screen, 132 item 31's
admission plus three more gates. **The window is spent**, and this item changes one thing from 132,
after 132's result was read. That is why the agreement with paper's own picks is required: it checks
the change against an outside record, paper's ledger, not against this study's outcome.

- **Question:** does the paper condor's selection rule, replayed over 2020 to now, earn on its capital
  after costs, given a replay that picks the trades paper picked when both ran?
- **Where the edge would live:** in the selection: the module's screen admits the reports whose
  implied move is rich and whose options trade well, and the condor's premium survives costs only on
  those. **What would falsify it:** with the agreement holding, the arm's net on capital is zero or
  negative after costs, or a pass rests on one half of the window or of the names.
- **The events, the universe, the replay, the exit and the costs:** item 132's, with one change.
  Item 31's `_pit_reasons` (the at-the-money spread at most 7.5% and the 50-session median dollar
  volume at least $100M) is not applied, so the admission is the module's screen alone (the 2026-10-30
  deployed screen with the 0.85 x straddle expected move: price, term structure, the 15% at-the-money
  spread, weekly options, average volume, the expected-move floor and front-expiry cap), plus item
  132's open-interest, option-volume and dispersion gates. The judged exit is item 31's `managed`.
- **The agreement precondition (`AGREEMENT`), required before any verdict.** Over the paper window
  (2026-07-15 to 2026-12-04), matched by name and entry session against the paper ledger's closed
  `strat_test:iron_condor` trades entered in the window:
  - the replay admits at least **80%** of paper's trades, and
  - at most **25%** of the events the replay admits are ones paper did not trade.
  If either fails, the arm is **no verdict**: the replay does not stand for paper's selection. Every
  paper trade it did not admit is reported with its reason (no calendar event, a module reject by
  name, a dropped build, or a gate).
- **What each trade carries to the kit:** item 132's.
- **Windows (the suite's split):** no design part; one run, judged once: `splits: []`.
- **The rule (`RULE` and `HALVES` in the script):** the agreement, then item 132's rule: the kit's
  capital and tail bars on the one arm `paper_rule` (t 2.0; tail 10,000 resamples, seed 133, a year at
  the sample's rate; fewer than 150 trades is no verdict; no delta bar), and the mean net over capital
  at risk above zero in each time-half (2023-07-01) and each name-half.
- **Coverage floor and minimum detectable effect:** item 132's.
- **Reported, never judged:** the agreement in full (counts, both shares, the missed paper trades by
  reason); item 132's gate breakdown, paper-window summary, comparison beside the paper ledger, every
  reported reading and the skips.
- **Rival explanations, each with its check:**
  - *The replay is not paper's selection:* the agreement precondition.
  - *Paper's run was a good stretch, not its selection:* the arm over 2020 to now decides it once the
    agreement holds.
  - *The change was made after reading item 132:* said out loud; the agreement is judged against the
    paper ledger, not this study's result, and a pass is put to the user as a forward test.
  - *A few large reports decide it:* the worst 2% share and worst 5% mean, and both halves.
- **Declared limits:** item 132's, less the point-in-time stand-in for the liquidity verdict: this
  replay applies no liquidity test beyond the module's screen, so before 2026-10-28 it matches paper,
  and after it the replay may admit names the liquidity verdict refused (the agreement shows how
  many).
- **Data and results:** `packages/backtest/scripts/earnings_condor_paper_rule_item133.py`, item 132's
  chain (its paths and open interest are already in the stores). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item133/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** paper's selection earns over 2020 to now. Because the window is spent, a forward block
    on `strat_test:iron_condor` is put to the user, not a change to the module.
  - **A fail:** paper's selection does not earn over the history, and its run since 2026-07-15 is put
    down to the stretch or to its intraday fills. Retiring the paper condor is put to the user.
  - **No verdict (agreement fails):** the history cannot reproduce paper's selection on end-of-day
    data. The missed trades' reasons say what a closer replay would need, and the forward check is the
    remaining test.

```register-row
{
  "title": "The earnings paper condor's own selection rule, replayed from 2020 and held to paper's picks",
  "legacy": false,
  "setup": "earnings-premium",
  "side": "neutral",
  "structure": "options",
  "window": "weekly",
  "measure": "item 132's replay (item 31's Study over end-of-day chains, the module's own admission, order, sizing and managed exit, condor only, plus open interest >= 2,000, option volume >= 500 and dispersion <= 0.25) with item 31's point-in-time spread and dollar-volume tests off, on item 131's events 2020-01-22 to 2026-12-04; judged only if over 2026-07-15..2026-12-04 it admits >= 80% of the paper ledger's strat_test:iron_condor trades and <= 25% of its own admitted events are ones paper skipped",
  "expected": "with the agreement holding, the arm's net clears the bill on its capital at risk at t 2.0 with a tail a year's net covers, and stays above zero in both time-halves and both name-halves",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged once; the window is spent: items 31, 131 and 132 read it, and this item changes item 132's admission after 132 was read, so the agreement with the paper ledger is required before any verdict; < 150 trades = no verdict",
  "rule": "AGREEMENT over the paper window (admitted share >= 0.80, own picks paper skipped <= 0.25), else no verdict; then RULE: splits [], the kit's capital and tail bars on the one arm paper_rule, t bar 2.0, tail a year at the sample's rate, 10,000 resamples, seed 133, no delta bar; HALVES: mean net over capital at risk > 0 in each time-half (2023-07-01) and each name-half",
  "mechanism": "the module's screen admits the reports whose implied move is rich and whose options trade well, and the condor's event premium survives costs only on those",
  "card": {
    "purpose": "Test the paper condor's actual selection rule over 2020 to now, with a replay proven to pick the trades paper picked.",
    "hypothesis": "The module's own screen, without the stricter tests item 31 added, picks the earnings reports the condor earns on.",
    "hope": "The replay agrees with paper's picks, and the selected condor clears the capital and tail bars in both halves of the window and of the names.",
    "if_pass": "A forward check of the paper condor is put to the user, since the window has been read before.",
    "if_fail": "Paper's run is put down to its stretch or its intraday fills, and retiring the paper condor is put to the user; if the agreement fails, the forward check is the remaining test."
  },
  "rivals": [
    {
      "explanation": "the replay is not paper's selection",
      "check": "the agreement precondition against the paper ledger over the paper window, with every missed paper trade's reason"
    },
    {
      "explanation": "paper's run was a good stretch, not its selection",
      "check": "the arm over 2020 to now decides it once the agreement holds"
    },
    {
      "explanation": "the admission was changed after item 132 was read",
      "check": "said out loud; the agreement is judged against the paper ledger, not this study's result, and a pass becomes a forward test"
    },
    {
      "explanation": "a few large reports decide the result",
      "check": "the worst 2% share and worst 5% mean reported; a pass must hold in both time-halves and both name-halves"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/earnings_condor_paper_rule_item133.py"
  ],
  "tests": [
    "packages/backtest/tests/test_earnings_condor_paper_rule_item133_script.py"
  ],
  "results": []
}
```
