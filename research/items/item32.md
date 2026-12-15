# 32. Large options orders as a signal: the flow plan's declared test, registered

*Source: [flow-signal-plan.md](../flow-signal-plan.md), declared 2026-10-24 with its fetch, and never run.
Registered here on 2026-10-30, when the user asked for it to run. The method, the three tags, the
three cuts, the matched baseline, the trials and the pass rule are that plan's, unchanged. This entry
records only what had to be settled before the first read, and nothing here has read an outcome.*

- **Question:** does a large, opened options order (a call bought, a put sold, a put bought) predict
  the stock's next five sessions against stocks in the same relative-strength stage without one?
- **Where the edge would live:** **flow**: a buyer who pays the spread to open a large position may
  carry information, or hedging demand, the share price absorbs over the following sessions.
- **The test:** as declared in [the flow plan](../flow-signal-plan.md#the-declared-test): nine trials
  (three tags by three cuts), deflated by nine, the larger cuts at least as good as the smaller; then
  once on the holdout. The second family (40 trials) and the earnings test (two) are counted apart,
  as the plan declares.
- **Settled before the first read (2026-10-30):**
  - **The top-1% rule's look-back.** The plan reads a name's previous 20 sessions, but the fetch holds
    only the grid's every fifth session and the sessions before a report. The rule is read over the
    name's last 20 *fetched* sessions before the tag session, at least 4 of them; a name with fewer
    carries no tag that session.
  - **Thin sessions.** About 21 grid sessions from 2025-01-16 hold far fewer names than the roughly
    600 elsewhere. The plan's fetch is complete, so this is the universe's membership in the local
    bar store, diagnosed before the run. The verdict is read with and without those sessions, and
    both are reported.
  - **Reported, not judged:** a stale-tag placebo (the previous grid session's tags against this
    session's outcome window); the reading with name-sessions whose outcome window holds a report
    dropped; and the reading with the five most frequent names removed.
  - **The holdout fetch:** the grid rule carried on over 2025-07-01 to 2026-10-12 (every fifth session,
    counted on from the design grid), with the sessions before each report for the earnings test, by
    `packages/backtest/scripts/flow_fetch_plan.py` extended to the holdout. Fetching reads no outcome; the holdout is
    still read once, after the design results.
- **A gate, added 2026-10-30 before anything was read:** the second family gains **F7, no report
  ahead**: a tag is not counted when the name's next report has its reaction day inside the outcome
  window. **Mechanism:** an order placed ahead of a report may be a bet on the report, which the
  plan's earnings test asks apart; without them the tag asks about information outside reports.
  F7 on three tags at three cuts adds nine trials, so the second family is 49, deflated together.
  It replaces the reported reading with report windows dropped, which is now judged.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/flow_signal_item32.py`,
  `cherrypick.backtest.flowstudy`):**
  - **The thin 2025 sessions were a calendar change, not missing data.** 2025-01-09 (a national day of
    mourning) became a closed day in the suite's calendar on 2026-10-25, after the grid was fetched,
    so a grid recounted today drifts by one session from 2025-01-16. The study reads the fetched grid
    from the plan file and never recounts it. The with-and-without reading is kept (a session under
    80% of the median fetched name count is flagged); it should flag none.
  - **The outcome** runs from the close of the session the tag is known on (D+1) to the close five
    sessions later (D+6), name minus SPY, signed. "A report in the window" for F7 is a reaction day
    from D+2 to D+6.
  - **The top-1% rule** pools the histograms of the name's previous 20 fetched sessions, the
    pre-report ones included, at least 4.
  - **The baseline** is the same-stage names fetched whole that session, with the look-back and an
    outcome, without the tag; a name with no stage verdict is its own stage; a tagged name whose
    stage has no baseline name is dropped. The stage is the board's channel rule on adjusted closes;
    the adjustment uses dividends known later, a small look-ahead, declared here as a limit.
  - **Each session's value** is the tagged mean less its matched baseline's, sessions weighted
    equally. **The interval** is the stationary bootstrap over grid sessions (mean block 5, 20,000
    resamples) at a level of 1 − 0.05 divided by the family's trials. **A pass** needs the lower
    bound above zero. **No verdict:** fewer than 30 sessions holding the tag (a floor the plan did not
    state, set here).
  - **Larger cuts:** each larger cut's mean at least this cut's; a larger cut with no reading fails it.
  - **Second family:** F2 judged on D's raw close; F3 replaces the premium cut only, against the
    $100,000 put sale; F4's partner is sought among stored orders ($50,000 and up), so straddles are
    undercounted; F5 at the same cut on the same session; F6 over the previous 10 sessions, among
    those fetched. A filtered tag shares its unfiltered tag's baseline and must beat its mean.
  - **The earnings test:** a report with at least one first-family tag at $100,000 or more in the 10
    sessions before its reaction day; the reaction-day close against the previous close, less SPY,
    signed; a bootstrap over reports, deflated by two; a pass needs the hit-rate bound above 50% and the
    mean above the assumed 1%; at least 30 reports.
  - **The holdout** reads each design pass at its own cut, deflated by the number carried in its
    family, and is refused without a design pass list or once a spent marker exists. Its grid is the
    holdout plan's (about 65 sessions from 2025-07-03), fetched by a `fetch-flow` row.
- **Data:** the flow store (`flow.db`, 2022-05-16 to 2025-06-26 fetched) and the local bars. Results
  stay under `~/.cherrypick/data/backtest/results/research/item32/`, and this plan records the verdict
  without figures.
- **Decides:** as the flow plan's build: a tag that passes on the holdout becomes a board method, read
  from the broker's nightly orders (its steps 3 and 4); a tag that fails never enters the board, and
  the board keeps saying flow is not counted.
