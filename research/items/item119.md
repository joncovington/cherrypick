# 119. Does the change in the consensus EPS estimate before a report predict the surprise and the move?

Declared 2026-12-06 from #1823, before any of it is computed. Only the Dolt clone's table layouts and the
date span of its weekly estimate snapshots were read, never an estimate, a result or a price. The
question came from a crowd estimate sitting above the consensus being read as a coming beat. We hold no
crowd history (a weekly capture is collecting it, #1824), but part of what a crowd gap captures is the
consensus moving late, and that piece can be tested now.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names none. Item 1 (post-earnings drift
through a put credit spread, failed) and item 87 (an earnings calendar with a lean, failed) are the
nearest: neither used the estimate's revision as the signal, and neither is a forecast study. Item 1
bears on the drift measure, and a drift effect here would not rescue it, since that was a structure test.

- **Question, four declared tests of one signal:** does the change in the consensus EPS estimate over the
  last weeks before a report predict
  - `beat`: whether the company beats;
  - `move1`: the announcement move, the close before the report to the close of its reaction session;
  - `drift5` and `drift21`: the 5- and 21-session returns after the reaction session?
- **This is a forecast, not a trade** (as items 80 and 81): the three bars do not apply, and the rule is
  `FORECAST_RULE` in the script. Any use is a later item on the three bars. A beat effect with no return
  effect is read as priced in, and ends the line for trading.
- **Data:** the Dolt earnings clone, read once and pinned by a fingerprint of the rows read: weekly
  `eps_estimate` snapshots (consensus, analyst count) from 2017-10-26, `eps_history` (reported EPS),
  `earnings_calendar` (report date and stated timing), and `ohlcv` and `split` for prices. Nothing is
  fetched from a vendor, so the licence does not bind it. The universe is the names the liquidity verdict
  calls options-tradable (item 86's rule), by today's verdict: hindsight, declared below.
- **Reports:** calendar rows with a stated timing, report dates from 2017-12-01 through 2026-10-30 (so
  every 21-session window has closed), one per name and date. The target period is the quarter just
  ended: the latest `period_end_date` in `eps_history` that falls before the report date, within 120
  days of it, with a reported EPS. A report with no such period, or whose snapshots do not carry it, is
  dropped and counted. A name with two calendar rows for one target period keeps the latest date (a
  revised date replaces a tentative one), and the other is dropped and counted.
- **The signal:** the percent change in the consensus for the target period from the last snapshot dated
  on or before 28 days before the report to the last snapshot dated before the report, over the earlier
  consensus. Each snapshot must lie within 7 days of its mark (the snapshots are weekly), the earlier
  consensus must be at least 0.10 in absolute value, and the later one backed by at least 3 analysts; a
  report failing any is dropped and counted. The sales-estimate revision is built the same way and
  **reported, never judged**.
- **Grouping:** reports whose revision moved by more than 0.5% either way are the movers; the rest are
  the baseline (reported). Movers are cut into quintiles of the revision inside each calendar quarter
  of the report date, ranked with ties broken by symbol. A quarter with fewer than 25 movers is dropped
  and counted. The spread is the top quintile less the bottom quintile.
- **Outcomes, each known only after the report:**
  - `beat`: 1 when the reported EPS is above the later snapshot's consensus, else 0. The surprise is
    reported EPS less that consensus over the larger of its absolute value and 0.10.
  - `move1`: close of the reaction session over the close before the report, less one. A report before
    the open reacts that day, from the prior close; a report after the close reacts the next session,
    from that day's close.
  - `drift5`, `drift21`: the close 5 or 21 sessions after the reaction session over the reaction
    session's close, less one.
  - A report whose window holds a split ex-date, or lacks any of its closes, is dropped and counted.
- **Windows:** one run over the whole history, cut by the calendar year of the report. A year counts
  when at least 4 quarters qualify and it holds at least 200 movers. Cuts not named here are reported,
  never judged. Under #1771's intent a history pass is provisional until confirmed forward, which here
  is a **forward read**: the same script's `forward` step over reports dated 2026-11-01 through
  2027-05-31 (the Q4 2026 and Q1 2027 seasons), read once, after 2027-07-02 (when the last report's
  21-session window has closed). The script refuses to run earlier, a second time, on inputs fetched
  before that date, or against a smoke, and judges only the tests that passed history.
- **The rule (`FORECAST_RULE`), each test on its own:**
  - **History:** the top-minus-bottom spread has the declared sign (positive) and is at least the test's
    floor, 0.05 for `beat` (the beat rate's difference) and 0.0075, 0.010 and 0.015 for `move1`,
    `drift5` and `drift21` (mean returns); its one-sided t is at least 2.5, the standard error from a
    bootstrap that resamples the calendar quarters with replacement (10,000 draws, seed 119; 2.5 keeps
    Holm across the four tests from binding); the spread has the declared sign in more than half of the
    counted years; and in each name-half (`name_half`, a fixed hash of the symbol). Fewer than 5 counted
    years, or fewer than 2,000 movers, is no verdict.
  - **Forward:** the same spread over the forward reports has the declared sign with a one-sided t of at
    least 1.645, its standard error from a bootstrap that resamples reports within each quarter's top and
    bottom quintile (the forward window spans too few quarters to resample them), for each test that
    passed history. Fewer than 400 forward movers is no verdict yet.
    A history pass is recorded as provisional until then.
  - **The line's ending:** `beat` passing while every return test fails or has no verdict is recorded
    as priced in, in its one-line reason.
- **Minimum detectable effect:** with several hundred movers in each quintile over the history, the
  beat-rate spread is detected at about 0.05 at the t bar, the floor itself; the return floors sit near
  the measured spread's own detection limit for a daily move of a few percent and are checked against
  it. The run reports the measured limits, and a no-verdict reads "no spread larger than X".
- **Reported, never judged:** the sales-estimate revision's spreads; the baseline group's beat rate and
  returns; each quintile's beat rate, median surprise, and mean and median returns; the spread by year;
  the spread within terciles of the stock's own return over the same four weeks; with the earlier
  consensus at least 0.50; the beat measured against `eps_history`'s own estimate; the share of reports
  dropped, by reason.
- **Rival explanations, each with its check:**
  - *Analysts are catching up to the stock's own run before the report:* the spread within terciles of
    the stock's four-week return is reported.
  - *A market-wide revision wave:* quintiles are formed inside each calendar quarter, and the bootstrap
    resamples whole quarters.
  - *Small consensus numbers make percent changes noisy:* the 0.10 floor is judged and the 0.50 floor
    reported.
  - *One regime:* the sign must hold in most years and in both name-halves.
  - *Mis-stated report timing:* only stated timings are used; the reaction session follows from them.
  - *Reported EPS on a different basis than the consensus:* the beat against `eps_history`'s own
    estimate is reported beside it.
- **Declared limits:** weekly snapshots, so a revision made in the final days shows only if a snapshot
  falls after it; the clone's coverage of small names thins in the early years; the universe is today's
  liquidity verdict applied to history (hindsight, B11); stock returns only, no options. An options
  version (does the revision predict the realised move against the implied move?) needs end-of-day
  chains around each report and is a second item only if this passes. No costs, since no trade.
- **Data and results:** `packages/backtest/scripts/eps_revision_item119.py`, run as `item119/fetch` then
  `item119/study`. Results stay under `~/.cherrypick/data/backtest/results/research/item119/`, and this
  plan records the verdict without figures.
- **Decides:**
  - **A return test passes (and is confirmed forward):** the revision is a signal worth a paper arm on the
    earnings module, declared on the three bars as its own item, and pricing the licensed crowd-estimate
    history for #1824 becomes worth asking the owner.
  - **`beat` passes, returns do not:** priced in. The revision stays a note on the earnings scanner and
    #1824 stays parked until its own collection reads.
  - **All fail or no verdict:** consensus revisions add nothing the price does not already hold, and
    #1824's go or no-go leans no-go.

```register-row
{
  "title": "Does the change in the consensus EPS estimate before a report predict the surprise and the move?",
  "legacy": false,
  "setup": "earnings-signal",
  "side": "neutral",
  "structure": "forecast",
  "window": "quarterly",
  "measure": "per report on an options-tradable name, the top-minus-bottom quintile spread, inside each calendar quarter, of the beat rate, the announcement move and the 5- and 21-session drifts, quintiles by the percent change in the consensus EPS from four weeks before the report to its last snapshot",
  "expected": "a rising consensus is followed by more beats and higher returns than a falling one, the beat spread at least five points of beat rate, because the late revision carries news the estimate had not yet absorbed",
  "sample": "reports from 2017-12-01 through 2026-10-30 on the names the liquidity verdict calls tradable, read once, cut by report year; a forward read over reports dated 2026-11-01 through 2027-05-31, once; fewer than 5 counted years or 2,000 movers is no verdict",
  "rule": "4 tests, one-sided t of 2.5 from a quarter-resampled bootstrap (10,000 draws, seed 119): the spread has the declared sign and its floor, holds in more than half the counted years and in both name-halves. Forward: the declared sign at a one-sided t of 1.645, a history pass provisional until then. Reported, never judged: the sales-estimate revision, the baseline group, quintile detail, the spread within terciles of the stock's own four-week return, a 0.50 floor on the earlier consensus",
  "mechanism": "analysts that raise a number late are reacting to news the earlier estimate lacked, and the company then beats more often and the price has not fully moved",
  "card": {
    "purpose": "Test whether the consensus estimate moving up or down in the weeks before a report tells us who beats and how the stock moves.",
    "hypothesis": "Reports whose consensus rose in the last weeks beat more often and the stock moves and drifts further in their favour than reports whose consensus fell.",
    "hope": "A late revision that predicts the beat and the move, so a crowd estimate gap is worth buying history for.",
    "if_pass": "A revision signal gets its own paper-arm item on the earnings module, and pricing the crowd-estimate history for the crowd-gap study is put to the owner.",
    "if_fail": "Revisions add nothing the price does not hold, the crowd-gap study stays parked or is dropped, and no module changes."
  },
  "rivals": [
    {
      "explanation": "analysts are only catching up to the stock's own run before the report",
      "check": "the spread within terciles of the stock's four-week return is reported"
    },
    {
      "explanation": "a market-wide revision wave stands in for the signal",
      "check": "quintiles are formed inside each calendar quarter and the bootstrap resamples whole quarters"
    },
    {
      "explanation": "small consensus numbers make percent changes noise",
      "check": "a floor on the earlier consensus is judged and a higher one reported"
    },
    {
      "explanation": "one regime carries it",
      "check": "the sign must hold in most years and in both name-halves"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/eps_revision_item119.py"
  ],
  "tests": [
    "packages/backtest/tests/test_eps_revision_item119_script.py"
  ],
  "results": []
}
```
