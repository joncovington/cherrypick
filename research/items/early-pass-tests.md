# Items 1-14: the provisional looks and their declared pass tests

The declarations items 7 and 9 to 12 were judged by, as written in October 2026, kept beside their item files.

Five of the eight have been tested against their declared pass tests
([history-studies-2026-10-c.md](../history-studies-2026-10-c.md)):
- 1, post-earnings drift: closed;
- 4 and 8, the box edge and the intraday direction reads: not being built (they ran on licensed
  data, so the results are kept locally under `~/.cherrypick`, per the licence). Their yearly
  re-test (B14) runs `packages/backtest/scripts/box_touch_history.py` on one calendar year, and on one year the box
  test's "positive in two-thirds of the years holding 20 or more touches" reduces to that single
  year, so the re-test is not identical to the original test;
- 5, the EMA signal: closed;
- 6, the BWB down-day filter: closed.

That leaves 2 (MEIC afternoon entries), 3 (the mid-morning iron fly) and 7 (MEIC stop mechanics). 3
and 7 depend on an intraday fill model that is no longer being built for that routine's sake, so each now
has to justify that build on its own.

**Added 2026-10-18:**
- 9–11, three automated bots from a second public source (separate from the interview series).
- 12, GEX levels. They were in "not worth revisiting" until the backtest store made years of rebuilt
  dealer profiles available.
- 13, the second source's credit-structure screener.

**Added 2026-10-19:**
- 14, selecting credit spreads for the income lists (which names, which side), declared before
  any fetch; its first step is a probe of how far back ThetaData's end-of-day chains reach.

## Provisional now, re-tested after the unlock (decided 2026-10-18)

**Where this stands:** there is no validation step and no unlock. Data recorded by our own recorders
or fetched from a subscribed vendor is taken as recorded. A result marked provisional only because
history had not unlocked is a full verdict on the windows it read; the register's outcome says
"provisional" only where the data was read before the declaration (as the exception below) or a
holdout was too small. Runs made while the lock stood recorded no trial, so the trial count a later
run is deflated by covers only the runs since. The rest of this section is the declaration as it
was made.

9–12 needn't wait for validation to unlock vendor history (`validate.UNLOCK_SESSIONS`, ~2026-10-26).
Each gets a provisional look now, and a re-test once validation unlocks.

- **Now: a provisional look, on the design window only** (2022-05-16 to 2025-06-30). It's the
  runner's `--provisional`: no trial recorded, marked provisional in every report and reader, never
  shown to the advisor. 9–12 aren't flies or MEIC rules, so their looks are scratch studies that read
  the store directly, as the 10-17 IC-start study did. They follow the same rules by hand:
  - clip to the design window;
  - write under `~/.cherrypick/data/backtest/results/`, labelled provisional;
  - record no trials.

  **None of them reads the holdout.** A look that touched it would spoil the re-test below.
- **After the unlock: the re-test, on the most recent window.**
  - Re-run validation (`python -m cherrypick.backtest validate --cadence 60`).
  - Re-run each item's spec on the design window as a trial. Every variant tried in the provisional
    look counts toward the trial count, so DSR deflates for the search.
  - Then spend the holdout (2025-07-01 to 2026-10-12) **once** per spec that still passes. Only that
    result is evidence; a provisional look can only send an item to its re-test or close it.
- **Declare each pass test before the look**, and use the same one for the re-test. A threshold
  moved between the look and the re-test is a new spec.
- **What can't run yet:** 11 needs the next-day expiry fetched first. 13 reads Dolt rather than the
  vendor store, so the lock doesn't apply. It still keeps its newest year aside as its own holdout,
  with the same once-only rule.
- **One deliberate exception (2026-10-18).** The MEIC stop and entry-window arms `pm-hold`,
  `pm-095`, `pm-200`, `day-095` and `day-200` (items 2 and 7) were run provisionally over the
  holdout dates by the operator's choice, as well as over the design window. For those arms the
  holdout is **already seen**: their after-unlock re-test can't count it as out of sample. Any
  evidence for them needs fresh sessions, those after 2026-10-12. Every other spec keeps its holdout
  clean.
- **Added 2026-10-19: `pm-200-1400`**, with the same consequence. It's `pm-200` entering once a
  day, 14:00–14:30, and it was suggested by `pm-200`'s own ledgers. Its provisional replay covers
  the full vendor history by choice, holdout dates included, so its evidence also has to come from
  sessions after 2026-10-12. Its first four recorded sessions (10-13 to 10-16) are such sessions:
  provisional and far too few to judge.
- **Added 2026-10-19: `pm-200-1400-w5`**, with the same consequence. It's `pm-200-1400` with SPX
  wings one strike (5 points) wide instead of 10, run over the same full history to answer whether
  live could trade the rule at half the buying power. It did worse than the 10-wide in the paired
  sessions and in nearly every quarter, and isn't adopted: live trades `pm-200-1400`'s rule at 10
  wide from 2026-10-19. The figures stay under `~/.cherrypick`.

## Declared pass tests for the provisional looks (2026-10-18, before any look ran)

These apply to the looks and, unchanged, to their re-tests. They're stricter than each item's
"build only if", and a result that misses them closes the item.

**Common to all:**
- **Halves:** H1 is 2022-05-16 to 2023-12-31; H2 is 2024-01-01 to 2025-06-30.
- **Intervals:** 95% intervals come from a day-level bootstrap (2,000 resamples, fixed seed).
- **Fills:** credit at mid; at mid − $0.10 (his order, assumed to fill: optimistic); and a quarter
  and a half of the way from mid to natural (q25, half). **q25 is the basis for every pass.**
- **Costs:** `core.fees`' open fee, plus $5 per ITM leg at settlement.
- **Entry minute:** the first fully quoted one-minute sample in the entry window.

**The tests:**
- **9, sandwich.** Shorts at the strikes nearest spot ± 5 and 5-wide wings, entered 13:45–14:00.
  Four filter settings: none; VIX < 24; mid credit ≥ $2.50 (reward to risk ≥ 1); both.
  - *Passes if* at q25 the setting's mean net is positive in at least three of 2022, 2023, 2024 and
    2025 H1, **and** its overall interval's lower bound is above zero.
  - A filter earns its place only if it raises the q25 mean over the unfiltered rule in both halves.
- **10, flatfly.** Entered 10:00–10:05. The prior-close-centred fly is paired with the spot-centred
  fly from the same minute. Wings 10 and 20, both declared.
  - *Passes if* at q25 the paired difference (prior close − spot) has its interval's lower bound
    above zero in both halves, **and** the prior-close fly's mean net is positive in at least three
    of the four years.
  - Days the prior-close centre isn't quoted are counted, not filled.
- **12, GEX reads.** Signal only, from the store's profile through `core.gex`, by gamma and by open
  interest:
  - *(a) Pin*, at 10:00, 12:00 and 14:00. Measure whether the close moves from spot toward the
    largest-exposure strike. *Passes if* the interval's lower bound on the hit rate is above 50% in
    both halves, for the strike above spot and for the strike below spot taken separately. That
    rules out drift.
    - *Found 2026-10-25, after the look:* as written, this test cannot pass. The strike above spot
      is always above it, so "the close moves toward it" means "the close is above spot". The
      strike below is always below, so moving toward it means "the close is below spot". The two
      hit rates sum to at most 100%, so both can't be above 50%, and its fail says nothing about
      pinning. The declaration stays as written. A pin test that could fire would be a new
      hypothesis with its own declaration, and none is declared.
  - *(b) Barrier*, at 10:00. Count touches of the largest call wall above spot and the largest put
    wall below it, against the touches expected at the same distance in straddles, taken from the
    same half's days. *Passes if* observed ÷ expected is ≤ 0.85 with the interval's upper bound
    below 1, for both the call and the put wall of one level type, in both halves.
  - *(c) Regime*, at 10:00. Compare the range to the close, in straddles, on days of negative
    against positive net GEX. *Passes if* the interval of the difference (negative − positive) is
    above zero in both halves.
- **13, screener.** Dolt end of day. Universe: 40 fixed liquid names. Expiry: the shortest listed at
  10–17 DTE; Dolt lists nothing shorter, so the video's 7-DTE version needs single-stock vendor
  chains. Shorts ≥ 2% OTM; spreads one or two listed strikes wide; iron condors paired at equal
  width. Earnings spans are excluded, and so is any expiry past the design end. Held to expiry; the
  40% take-profit isn't modelled.
  - *(a) Passes if* the screened set's q25 mean net has its interval above zero in both halves,
    **and** so does its excess over same-type, same-delta-bin unscreened trades. The bins are 0.05
    of delta, weighted by screened counts.
  - *(b) Passes if*, for one ~0.20-delta spread of each type per name and day, sell-off days (SPY
    down ≥ 3% over 5 sessions) have their q25 interval above zero in both halves.

## Declared pass test for item 7 (2026-10-19, before any look)

Item 7 runs on the recorder's own quote history (SPX 0DTE, 20 strikes each side, from 2026-10-13),
not the vendor store. Every session in it is after 2026-10-12, so for the `pm-200` arms its result
counts as evidence, not a provisional look. Its figures can be published.

- **Condors:** every one `pm-200` would enter on a recorded session (16 delta, 10 wide, every 30
  minutes 12:00–14:30), rebuilt from the recorded chain. `pm-200-1400`'s entries, the live rule, are
  reported as a subset. A session whose recording has a gap while a condor is open is left out and
  counted.
- **Baseline:** `pm-200`'s stop. A side closes when its cost reaches 2× the whole credit; the other
  side is held to settlement.
- **Variant A, a tighter surviving side.** Once one side stops, the other side's trigger drops by
  10% and, separately, by 25% (1.8× and 1.5× the whole credit). Those are the ends of Talon's stated
  range.
- **Variant B, a stop on the short leg only.** The short is bought back when its own ask reaches the
  side's trigger plus the long's entry price. The long is then sold at the first bid after the fill;
  separately, it's held to settlement. Both are declared.
- **Fills:** every rule is priced on the same recorded quotes. A stop fills at the natural (ask to
  buy, bid to sell) on the first sample at or past its trigger.
- **Costs:** `core.fees`' close fee for each leg closed, plus $5 per ITM leg at settlement.
- **Sample:** no verdict before 30 condors have had a first stop, across at least 10 sessions.
  Until then, only counts are reported.
- **Passes if** the paired difference in net per condor (variant − baseline) has a positive mean
  and its 95% interval's lower bound above zero. The interval comes from a day-level bootstrap
  (2,000 resamples, fixed seed). Drawdown (Talon's claim: similar profit, half the drawdown) is
  reported beside it, but it can't pass the test alone. A drawdown-only gain is a sizing argument
  and is made as one.

## Results of the provisional looks (2026-10-19)

Every look ran against the tests above, unchanged. 9, 10 and 12 used licensed vendor data, so as for
4 and 8 only the verdicts are recorded here; the figures stay under `~/.cherrypick`.

- **9, sandwich: closed.** No filter setting passes. The VIX filter raises the mean in both halves;
  the credit filter doesn't.
- **10, flatfly: closed.** It fails both parts. Centring on the prior close does worse than centring
  on spot, most of all after large gaps, as the daily check above predicted.
- **12, GEX levels: closed again**, this time over years rather than weeks.
  - *(a) Pin:* fails for both gamma and open interest at every time. The above/below split shows
    the apparent pull toward a strike above spot is market drift.
  - *(b) Barrier:* fails for both level types.
  - *(c) Regime:* fails.

  Reopen only with a new mechanism and a new declared test, not a new threshold.

  **Reviewed 2026-10-25.** The committed script (`scripts/gex_levels_history.py`) reproduced this
  verdict that morning. A review of it then found three faults, which are now fixed, and one test
  that could never fire. What stands and what doesn't:
  - *(a) Pin: invalidated, for both level types.* As declared it cannot pass on any data (see the
    note under the declared tests), so its fail says nothing about pinning. It isn't redefined; a pin
    test that could fire is a new hypothesis, and none is declared.
  - *(b) Barrier, open interest: stands.* None of the fixes changes it. The put-wall fault was in
    the gamma read only. Under the corrected snapshot rule (below), the open-interest walls are the
    same strikes on every design-window day, and the same days are measured.
  - *(b) Barrier, gamma: was invalid, re-run, still fails.* Its put wall was the strike below spot
    with the *least* put exposure, not the most: `core.gex` stores put exposure as positive, and
    its put wall is the largest. The read was re-run on the design halves only (never the holdout),
    with core's rule and the corrected snapshot. Both walls are touched less often than expected in
    both halves, but in neither half does either wall reach the declared bar (≤ 0.85 with the
    interval's upper bound below 1). It fails in both halves.
  - *(c) Regime: stands, not re-run.* It was read from the first profile at or *after* 10:00 (up to
    15 minutes later), so its net-GEX sign could use prices after the decision. The script now
    reads the latest profile at or before the decision minute, at most 15 minutes stale. The fail
    is kept; the next re-test reads it with the fixed rule.
  - *The holdout guard* let a window with `--start` and no `--end` read the holdout. An open end now
    counts as reaching the store's last session. The 2026-10-25 run read the declared halves with
    no window, so it wasn't affected.

  So item 12 stays closed on (b) and (c). (a) was never a test of pinning.
- **13, screener: closed** (figures under item 13).
- **11** is still blocked on the next-day expiry fetch.
