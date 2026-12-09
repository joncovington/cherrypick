# Edge hypotheses: what the 2026-10 video review left worth testing

> **Status: ongoing. This holds each research item's declaration; its status, outcome and Result paragraph are kept on the machine that ran it (`data/research/` under the home). Many items concern the retired modules flies, bwb, pmcc and curve.**

*Drafted 2026-10-17. No module change is built from it; five of the eight tests have run (see
Status). It follows a review of twenty public options-trading interviews
(YouTube, 2024-09 to 2026-06; credited in [strategy-sources.md](../docs/strategy-sources.md)) and asks one question of each idea before anything else: **where does
the edge live?** Every item names its hypothesised edge, the claim that would falsify it, the data we
already hold, the smallest test that answers it, and the result that would justify building
anything.*

## The rule this plan follows

A strategy makes money only if something in it survives fair pricing at mid, costs and slippage. That
leaves four places an edge can live:

1. **A risk premium**: variance, skew, term structure. Implied volatility is priced above realised
   on average, and the seller is paid for carrying that risk.
2. **A selection or timing signal**: which names, which days, which minutes. A signal earns only if
   it separates outcomes beyond what the option prices already say.
3. **An execution advantage**: fills, fees, settlement.
4. **A structural or flow effect**: dealer hedging, post-earnings drift, index rebalancing.

Almost everything else in the material reviewed was one of three things that are not edges:

- **Payoff shaping.** Stops, rolls, scaling out, adding wings, "transforming" a position into a
  risk-free one. These move risk between the middle and the tails of the distribution. They change
  the win rate, not the expectancy, unless they exploit something in the list above.
- **Accounting.** Spending profit already booked as a floor. Flies' honesty rules call this an
  `outright` structure: it spends a floor rather than manufacturing one.
- **A sample that paid.** Three months, or one year, in a rising market.

The suite's own negative results all trace to an edge nobody could name. The bwb control
(−$9.1k over two modelled years, no arm profitable from 2011), the navigator spread (−4.3% return on
risk) and the expected-move fly (fair at mid, ~18% costs) all fit that pattern. So every test below is
built to test the **edge claim on its own**, before any management rule is layered on. Management is
treated as variance and tail shaping unless a test shows otherwise.

## Declaration template (from item 18 on, 2026-10-24)

Every declaration from here on carries these lines, written before any look. Declarations already
written are not re-judged. The arithmetic is `cherrypick.core.robustness`
(`docs/trading-book-review-plan.md (tag archive/docs-2026-11)` B12, B13, B9).

- **An observation** is declared like any study, from `tools/study_new.py itemN <name> --observation`:
  a study that sets a structure beside judged ones (a replay of their arms over sessions they did not
  run, or a structure no study judged) and is never judged itself. The section says what it replays
  and why; its script's `RULE` holds the reading bars it is read on (the studies' own, no split) and its
  `OBSERVATION` names each arm it replays and, in one line of words, the sessions another study already
  judged or replayed. The queue records it with the status `observation`, never a verdict, and Compare
  → `studies` reads every figure of it as a reading. One that replays any study past that study's design
  part, its holdout seen or not, is withheld from the comparison and from its own report.
- **A register row**, declared in the section itself as one fenced `register-row` block (a JSON object;
  `tools/study_new.py` prints one with the study's script and test filled in): the four parts, the
  mechanism, the rival explanations each with the check that rules it out, the tags, `scripts` and
  `tests`, and any `retest` recipe. The section's number is its `id`, `itemN` its `study`, its heading
  its `pointer`, and its status `declared`; a block never carries `status`, `outcome` or anything else
  the machine records. The register on the machine that runs the studies
  (`data/research/hypotheses.json` under the home, B7) imports the row the first time it is read, and
  never changes a row it already holds; `research/hypotheses.json` in the repo is refused by CI and the
  pre-commit hook. Run `cherrypick hypotheses --similar '{"setup": ..., "structure": ...}'` first; a
  rejected look-alike is named in the declaration, so a retest is said out loud. `cherrypick hypotheses`
  fails on a malformed row or block. Take the item number from its `next_id` (the register and this
  plan's headings here and on `origin/main` as last fetched), after a `git fetch`, and put `id` and
  `study` in the `--similar` proposal: it fails when either is taken. The row's `scripts` and `tests`
  (repo paths that exist), with the pointer, the queue rows keyed by `study` and `results`, make the
  study chain the console shows step by step. When the result lands, the research queue records it in
  the register: the row's status changes, `results` names the files as `{home}/...` paths, `outcome`
  says the decision in words, and the Result paragraph is written to `data/research/results/itemNN.md`.
- **Windows as split dates on one run:** the study replays the whole history once, and the
  declaration names the split dates its verdict reads (one design/holdout date, or several folds),
  each trade counted in the part holding its entry session. The holdout part counts only after a
  design pass. Cuts not named here are reported, never judged. Declarations already written keep
  their own windows.
  - **The suite's split (the user's rule, 2026-12-07):** design is 2000-01-01 through 2019-12-31,
    and the holdout is 2020-01-01 to the latest session, so the split date is `2020-01-01`. History
    that starts later than 2000 starts design where it starts.
  - **A study whose data starts in 2020 or later has no design part** (every intraday 0DTE store,
    from 2022-05-16, among them). It is judged on the holdout alone, in one read: `RULE` has
    `splits: []` and no `holdout_min_n`. With nothing seen before it, that read is the verdict, and
    a fail cannot be re-tuned against the same sessions.
- **The three bars** (`cherrypick.backtest.study.checks`), each with its declared t bar, sample
  floor, trades per year, resamples and seed: capital (net less the bill on the buying power held),
  tail (the 99th-percentile one-year drawdown under a year of mean net), and delta for a structure
  with net delta (net less the financed delta on the same capital). A pass needs every applicable
  bar. Holding the same delta in shares is not a rival; the same-capital rivals the user would pick
  are reported beside the verdict. Declarations already written keep their own rules, and one
  re-read under these bars is a new item, said out loud as a retest.
- **The rule and the chain as data, in the study's script** (from item 78): a `RULE` literal holding
  the bars' parameters and the split dates, evaluated by `cherrypick.backtest.study.rule` over one
  run (its verdict block is what the queue and the register read), and a `CHAIN` literal of the
  queue steps, queued with `run.py queue-chain`. Both land with the declaration, before any run;
  `cherrypick hypotheses` lists a row from item 78 whose script has no `RULE`.
- **A coverage floor** when the study reads a chain store: the two-sided share and strikes a chain it needs per symbol and year, checked against the store's quality report (`storequality.meets`) before any verdict; a year below the floor is no verdict, said so.
- **A pass declares its forward check** before its paper arm trades: a `forward` block in the register row (module, arm, measure, start, minimum observations, the reference in the local result, kill and drift bars; one block per judged arm), read by `run.py forward-checks`. A study with no reference in paper's units, or whose licensed reference is purged before paper reaches its minimum, declares `reference: null` and is judged on paper alone. A paper arm that runs beside its base arm, where closed trades alone would read only the survivors, may declare `paired_marked` with that `base`: the change in the two arms' marked values over their open books, counted where the books differ.
- **A result file the board can read:** a top-level `verdict` (one word, or one per arm, or per arm
  as `{"verdict": ...}`), its `window`, and the `run_id` when the study ran through the runner.
- **Declared limits** (B11): how a position open at a name's last bar is settled (the last close; no
  deal or recovery price), how many trades empty chains removed, and whether any input reflects
  only today's state (the tradable list is hindsight; report it apart).
- **Pass test**, as before: the statistic, the bar, and both time-halves.
- **Minimum detectable effect** (B12): the smallest edge the planned sample detects at the pass bar,
  from the spread of comparable past results (`planned_mde`). A no-verdict result then reads "no
  edge larger than X". **Paired by default**: a rule change is compared on the same trades, and an
  unpaired comparison says why.
- **Name split** (B9), where the sample is large enough: the universe is split by `name_half` (a
  fixed hash of the symbol), and a pass must hold in both name-halves as well as both time-halves.
  The declaration says whether the split applies; a small universe says why it does not.
- **Robustness report** (B13), reported beside a pass and never used to re-choose the setting:
  - the declared parameter's neighbours (for example ±10-25%), flagged a plateau or a lone peak
    (`neighbourhood`);
  - the result at 1.5× and 2× costs, with the declared stress the pass must survive, 1.5× by default
    (`cost_stress`);
  - the bootstrap of its own trades' drawdown and losing streak (`drawdown_range`), the frozen B1
    thresholds if it goes live;
  - the largest size whose 99th-percentile drawdown stays inside a declared share of the account
    (`max_size`).
- **The verdict fill for SPX and XSP studies** (from 2026-11-07, for declarations written after it).
  - The verdict fill is the suite's slippage model: `fees.slippage_dollars`, an eighth of each leg's
    bid-ask from mid, capped at its share of the mid.
  - Halfway from mid to the natural fill (the "working" price items 22 and 58-61 used) is reported
    beside it as the stress, and mid as context.
  - Why: MEIC's live fills land closer to mid than either. As of 2026-11-07, 9 priced live entries
    filled about 0.3% of the wing width from the mid credit at submit (`python -m cherrypick.cli
    execution`), about $2 to $3 a condor. An eighth of each leg's spread is several times that on SPX
    at midday.
  - Declarations already written keep their declared fill; re-scoring them at another fill would be
    choosing a fill after seeing results.
  - The modules' own default (`DEFAULT_COSTS["slippage_frac_of_spread"]`) is not changed here. That is
    measurement-affecting for every paper module, so it is proposed at a declared boundary once MEIC
    live has 30 priced fills, with the per-structure fill measured from those fills.
  - The boundary sets one symbol, not the suite: core looks a fraction up per symbol
    (`fees.slippage_frac`), most specific first. The order is the caller's per-symbol entry, the
    caller's flat fraction, then the suite's per-symbol entry
    (`DEFAULT_COSTS["slippage_frac_of_spread_by_symbol"]`, empty today), then the suite's flat 0.125.
    A caller's flat fraction outranks the suite's per-symbol entry, so a study's stress keeps its
    value. It also means a module config that pins the flat 0.125 (MEIC's and earnings' examples do)
    has to drop that pin at the same boundary, or it will never see the SPX entry.
- **Every arm writes a scorecard** (from 2026-11-07). Each arm's block in the result file carries
  `scorecard`: `cherrypick.backtest.scorecard.scorecard(series, trades)` over the arm's own sessions
  (`[{session, net, trades}]`, a session with no entry at zero) and, where the script keeps them, its
  trades. That is the stats table (total P/L, max drawdown, return on drawdown, high and low P/L,
  profit factor, Sharpe and Sortino) and the insights (costs, wide spreads, drawdown lengths). Run
  cards build the same block, and the study's Report tab prints it. It is for reading: the declared
  test still decides the verdict.

## Data we already hold

| Source | Coverage | Fit |
|---|---|---|
| SPX 0DTE quote history | ~15 s cadence from 2026-10-13 | Prices intraday structures exactly; ~5 sessions now, 10 by ~10-26. |
| GEX recorder and spot trail | SPX from 2026-07-29; per-strike profile from 10-05 | Intraday spot path, expected move, walls, flip. |
| ThetaData (`packages/backtest`) | Options Standard from 2026-10-17; 1-minute history before 2026 | Years of intraday option prices. **Licensed: results stay under `~/.cherrypick` and never enter this repo, a PR or an artifact.** |
| Dolt clones (`packages/technicals`) | Daily bars 2011→; option chains (sparse pre-2024); earnings events 2020→ | Swing and earnings studies; the navigator study's event set (3,587 priced events). |
| Module ledgers | MEIC `open` arm (no stop, full path); flies, bwb, pmcc, calendars paper books | Paired comparisons against what the modules actually did. |
| Existing replays | `scripts/bwb_history_backtest.py`, `scripts/pmcc_shield_replay.py`, `scripts/earnings_navigator_history.py`, `cherrypick.meic.stop_policies` | Each new rule here is a variant of one of these, not a new harness. |

## Status (2026-10-17)

Five of the eight have been tested against their declared pass tests
([history-studies-2026-10-c.md](history-studies-2026-10-c.md)):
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

### Provisional now, re-tested after the unlock (decided 2026-10-18)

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

### Declared pass tests for the provisional looks (2026-10-18, before any look ran)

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

### Declared pass test for item 7 (2026-10-19, before any look)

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

### Results of the provisional looks (2026-10-19)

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

## The hypotheses, in priority order

Priority weighs two things: how plausible the edge is, and how cheaply our existing data can answer
it.

### 1. Post-earnings drift through a put credit spread

*Source: video 20 (2025-07-20).*

- **Rule as stated:** after the report, on a liquid name in an uptrend that did not drop (a 10–15%
  drop means pass), sell a ~20-delta put spread below the pre-report price, 30–45 DTE, $0.80–1.20
  on 5 wide. Take profit at 50%, stop at 2× credit. Average hold 8 days.
- **Where the edge would live:** a **flow effect**. Post-earnings announcement drift (PEAD) is one of
  the best-documented anomalies in the literature. A name that gaps up tends to keep drifting the
  same way for weeks. The seller also collects a post-report IV that is still elevated.
- **What would falsify it:** across past events, gap-up names show no better 8–30 day returns than
  the post-report IV prices in. In other words, the put spread's win rate at entry is no better than
  its delta implies.
- **Data:** Dolt earnings events and chains 2020→, the same set the navigator study priced. Daily
  bars for the drift itself.
- **Smallest test:** in two steps.
  1. *Signal only:* for each event, the reaction-day gap and the return from the reaction close to
     +8, +14 and +30 sessions. Bucket by gap sign and size, and by whether the stock held past gaps
     (his 8-report screen). Does the drift exist in our sample, and does the screen sharpen it?
  2. *Structure:* only if step 1 shows drift. Price his exact spread at the reaction close from the
     chain, with real costs and his exits.
- **Build only if:** step 1 shows drift beyond noise in out-of-sample years (not one regime), **and**
  step 2 returns positive after costs over both halves of the sample.
- **Note:** the earnings module enters only before the report today. Its PEAD logic is an exit gate
  (`management.py`: a loser closes the first morning, a winner may carry). A post-report entry would
  be a new strategy, so it's measurement-affecting and waits for a boundary.

### 2. Afternoon entries for MEIC

*Sources: videos 1, 6, 12; our own 10-14 entry-time study.*

- **Rule as stated:** four sources independently prefer entries from about 12:00 ET. Talon uses
  12:00–14:30, the host's best hours are the last three, and MEtF uses 12:30–14:45. Our study found
  12:30 the best single slot.
- **Where the edge would live:** **timing**. The edge is the 0DTE variance premium either way, but
  mornings carry the session's tail risk (open blowups on 09-03, 09-21, 10-05 in our sample) while
  afternoons carry less time for it.
- **What would falsify it:** with a much larger sample, afternoon entries earn no more per unit of
  risk than morning ones after stops.
- **Data:** our study used 36 sessions, with no afternoon crash among them. ThetaData 1-minute
  history gives years.
- **Smallest test:** re-run the entry-time grid (09:45 to 14:45, half-hourly) over ThetaData history.
  Use MEIC's own strike rule and its 0.95× stop priced on the 1-minute path, plus the no-stop case.
  Report net by slot, by year, and the worst session per slot.
- **Build only if:** the afternoon advantage holds in most years, not just on average, and survives
  the worst-session comparison. A window change is measurement-affecting, so it waits for a boundary.
- **Held-out test declared 2026-10-28 as item 24**, after the B5 slice report on MEIC paper found
  entry hour the one dimension that separates. Live already trades 14:00; item 24 asks which
  afternoon slot, with two morning slots reported beside it for this hypothesis's own read.
- **Closed 2026-10-29 by item 24's fail:** no afternoon slot beats 14:00, and mornings trail it.

### 3. The mid-morning ATM iron fly

*Sources: video 16 (10:00, opening-range filter), video 18 (10:30, 25% target, 14:30 time exit).*

- **Where the edge would live:** the **intraday variance premium**, harvested early and briefly.
  Video 16 adds a **selection filter**: trade only if price is still inside the first 30 minutes'
  range.
- **What would falsify it:** an ATM fly's decay in the first hours does not beat realised movement
  once fills and four legs of fees are charged. Or the opening-range filter does not separate winning
  days from losing ones.
- **Data:** the quote history prices both exactly, but only from 10-13. ThetaData 1-minute history
  for years.
- **Smallest test:** two fixed rule sets, no discretion.
  - *(a)* Enter at 10:00 if spot sits inside the 09:30–10:00 range. Short at the first strike above
    spot, wings at ± the expected move. Take profit at $0.50 / $1.00, stop when spot reaches the
    wings' break-evens.
  - *(b)* Enter at 10:30, 20-wide wings. Take profit at 25% of credit, else close at 14:30.

  For (a), report the filter's split: days it allowed against days it refused.
- **Build only if:** positive after fills at a realistic fraction of the spread and real fees, in
  most years. For (a), the filter has to beat the unfiltered version. Fills decide this one: the
  targets are a few percent of the credit, so a 25%-to-natural fill assumption alone could flip the
  sign. Run the fill sensitivity first.

### 4. An intraday direction signal: trend (MEtF) against reversion (the expected-move fade)

*Sources: video 12 (MEtF: 1-minute 20/40 EMA picks the side), video 2 (fade a touch of the expected
move).*

- **Where the edge would live:** a **direction signal**. The two videos claim opposite things.
  Momentum says the trend continues for the rest of the day; reversion says the move snaps back once
  it reaches the expected move.
- **What would falsify it:** neither signal predicts the SPX move from entry to the close better than
  a coin flip.
- **Data:** for the signal alone, only SPX intraday prices: the spot trail from 07-29, plus ThetaData
  history if the backtest store carries the index. The spread pricing comes later and only matters if
  a signal exists.
- **Smallest test:** at each MEtF entry time (12:30 to 14:45), the EMA state against the sign of the
  move to the close. At each first touch of the expected move before 13:00, the touch direction
  against the move over the next 30, 60 and 120 minutes. Hit rates, with day-clustered confidence
  intervals.
- **Build only if:** a hit rate clears the break-even of the structure it would drive. That's about
  67% for the fade (risk 1× to make 0.5×); for MEtF's 1:1 stop, whatever its credit and fees imply.
  Our earnings-direction reads came out at 48–49%; this test should be held to the same standard.

### 5. The dynamic PMCC short delta

*Source: video 15, the author of the held-long design behind pmcc's `shield` arms already run.*

- **Rule as stated:** the weekly short's delta follows the daily 8/21 EMA. 20–30 delta in an
  uptrend, at the money when flat, 60–70 delta in the money in a downtrend.
- **Where the edge would live:** a **trend signal timing net delta**. Selling in the money in a
  downtrend is mostly being less long when the trend turns. The "extrinsic income" framing is
  accounting.
- **What would falsify it:** the 8/21 EMA state does not predict the next week's return on the pmcc
  symbols. If it doesn't, the dynamic short is just a noisier fixed short.
- **Data:** Dolt daily bars 2011→; `scripts/pmcc_shield_replay.py`, which already reproduces the
  shield against Cboe WPUT.
- **Smallest test:** first the signal: EMA state against the next-week return, by symbol, 2011→. Then,
  only if it predicts, his delta schedule as a variant in the shield replay against the fixed 0.70
  short.
- **Build only if:** the signal predicts out of sample on most symbols, and the variant beats the
  fixed short in most windows. That's the bar `shield_hold` had to clear: 11 of 15 windows. Remember
  our study's warning that the short's edge flips sign within ±10% IV. Run the variant across the
  same IV band.

### 6. A down-day entry filter for the put BWB

*Source: video 11 (21 DTE put BWB, 25×50, take profit at 2% of width, enters on down days, avoids
all-time highs).*

- **Where the edge would live:** the **put skew premium**, bought cheaper after a down day, when IV is
  richer and strikes sit further away. His 21 DTE structure and take-profit are payoff shaping on top.
- **What would falsify it:** in our history, BWBs entered after down days do no better than the rest.
  The base structure already has no edge from 2011, so the filter has to create one, not polish one.
- **Data:** `scripts/bwb_history_backtest.py` (VIX9D-scaled smile, daily bars, 2011→).
- **Smallest test:** split the existing backtest's entries by the prior day's SPX return (and by
  distance from the all-time high). Then his 21 DTE take-profit shape as one variant, with the same
  split.
- **Build only if:** the down-day subset is positive after costs in most years. Otherwise the
  structure stays where the 2011→ study left it.

### 7. MEIC stop mechanics: a tighter stop on the surviving side; stops on the short leg only

*Sources: video 1 (Talon: cut the surviving side's stop 10–25% once one side fires), videos 1 and 6
(stop on the short; close the long after).*

- **Where the edge would live:** **nowhere new**. Both reshape the payoff and change how stops fill.
  The underlying edge is the variance premium, and our 10-14 study found the 0.95× stop costs most of
  it at every slot. The only possible gain is in fills (an execution edge): a short-only stop rests at
  the exchange, and the long sometimes keeps gaining for a while after the stop fires.
- **What would falsify it:** the tighter surviving-side stop just trades a slightly higher
  double-stop rate for smaller losses, with no change in net. Short-only stops fill no better than
  our recorded spread stops (median 1.064× trigger, p90 1.23×).
- **Data:** `stop_policies` cannot price either: it keeps each side's running maximum, not the path
  after the first fire. The quote history can (from 10-13), and ThetaData 1-minute history can at
  coarser grain.
- **Smallest test:** re-score the `open` arm's recorded paths under both rules on quote-history
  sessions. Report the drawdown claim (Talon: similar profit, half the drawdown) separately from net.
- **Build only if:** net improves, not just drawdown. A drawdown-only improvement is a sizing choice,
  and should be argued as one.

### 8. A trader's daily SPX 0DTE routine

*Source: video 14. Reconstructed from five daily sessions (10-12 to 10-16) in
[box-edge-0dte-routine.md](box-edge-0dte-routine.md). The finding is that the condor is a
resting order far above the market, which fills only when price runs toward a box edge. So the edge
claim is reversion at the expected-move box edge, not the open-to-close variance premium assumed
below. The test plan there supersedes this section.*

- **Where the edge would live:** probably the **0DTE variance premium**, through a no-stop 10-delta
  condor. Our MEIC data agrees that loosening the stop helps, up to the tail. Plus **gap-adjusted
  strike placement**: an expected-move box from open + EM down to prior close − EM. His defense flies
  are payoff shaping. His flies at gamma levels depend on vendor levels, and our GEX tests have been
  negative.
- **What to log per session:**
  - the broker's expected move, the open and the prior close;
  - iron condor time, strikes, width, credit and delta;
  - defense strikes, price and time;
  - fly levels and debits, and what he calls the level;
  - every exit with time, price and reason;
  - the VIX, and any skip or size-down.
- **Then:** after 10–20 sessions, separate the rules from the judgment calls. Test the rule-like
  parts against our recorded quotes and GEX levels on the same days.

### 9. The 1:45 PM sandwich

*Sources: the second source's "triple threat" bot, running live since 2026-04-01, and the video where it
was chosen and set up (about 2026-03-31); both linked in [strategy-sources.md](../docs/strategy-sources.md).*

- **Rule as stated:** at 13:45 ET, a 0DTE SPX iron condor with its shorts at spot ±5 and 5-wide
  wings, 10 wide overall. Held to settlement, with no target and no stop. Two filters:
  - VIX below 24.
  - Reward to risk of 100% or more. On a 5-wide side that means a credit of at least $2.50, so at
    most $250 at risk.

  Orders work from 13:45 to 14:00, giving up to $0.10 from mid. Run at a broker that charges no
  exercise fee, because it settles in the money more often than not.
- **How it was found:** he picked it from a pool of 671,000 profitable community backtests, filtered
  to 3 years, 0DTE, at least 300 trades and an average loss of $200 or less. Then he added the
  reward-to-risk filter, which cut the drawdown from $2,085 to $1,638 for $300 less profit (≈$20k
  over 3 years, ~45% wins). A rule chosen from a pool that size carries a trial count nobody can
  know, so its backtest counts for nothing here. The live record from 04-01 is its only
  out-of-sample evidence, and our own test is scored as a new trial with DSR.
- **Where the edge would live:** the **0DTE variance premium** over the last two and a quarter hours,
  in nearly the narrowest structure there is: an ATM iron fly with a 10-point flat top. It's flies'
  edge in a different shape.
- **His live figures:** 41% wins, average win $281, average loss $153. That's about +$26 a trade
  before fees, and four SPX legs filled below mid cost about that much.
- **What would falsify it:** net after a realistic fill, four legs of fees and settlement is zero or
  less.
- **Data:** the quote history from 10-13; ThetaData's 0DTE minute history for years.
- **Smallest test:** the one fixed rule, with and without each filter. Run the fill sensitivity first
  (mid, $0.10 off mid as he trades it, 25% and 50% of the way to natural), then report net by year
  and the worst session. Historical VIX for the filter comes from `fetch-vix`.
- **Build only if:** positive at 25% to natural in most years, and the filters earn their place
  against the unfiltered rule out of sample.
- **Harness:** the runner replays flies and MEIC only, and this structure is neither module's rule.
  Before building a third harness, check whether MEIC's replay can express it (one entry, fixed strike
  offsets instead of a delta band).

### 10. The flatfly: an iron fly pinned to the prior close

*Source: as 9.*

- **Rule as stated:** at 10:00 ET, a 0DTE SPX iron fly with its shorts at the strike nearest the
  prior close and 10-wide wings, held to settlement.
- **Where the edge would live:** a claimed **structural pin**: SPX closes near the prior close more
  often than the option prices allow. His backtest put that at about 25% of days.
- **Already checked, on public daily data** (Dolt SPY 2023-09 to 2026-10, scaled to SPX points, with
  the open standing in for 10:00 spot): the prior close is a worse centre than the open at every
  width.
  - Within 10 points at the close: 20.1% of days from the prior close, against 25.3% from the open.
  - A 10-wide fly is worth 1.07 points at expiry on average centred on the prior close, against 1.30
    on the open.
  - On days that gap 10 points or more: 14.8% within 10 points of the prior close, against 23.8% of
    the open.

  His 25% matches the open, not the prior close. An off-centre fly is also cheaper to buy, so this
  doesn't settle its expectancy; only quotes can.
- **His live figures:** 12 wins and 62 losses, average win ~$2,063, average loss $391, so about +$7 a
  trade. Drawdown $10.4k over two and a half months. Scaled back to his backtest's size, that drawdown
  is already more than the whole three-bot backtest's in 3.5 years.
- **What would falsify it:** centred on the prior close, the fly nets no more than the same fly
  centred on 10:00 spot that day.
- **Smallest test:** paired, the same session and minute, prior-close centre against spot centre,
  with the fill sensitivity. Split by gap size.
- **Build only if:** it beats the spot-centred pair in most years **and** nets positive after costs.
  The daily check predicts a negative.

### 11. The overnight gamma scalper (1DTE)

*Source: as 9.*

- **Rule as stated:** at 13:30 ET, a 1DTE SPX iron fly with its shorts at the next day's
  highest-gamma strike and 30-wide wings. Take profit at 15% of credit or $300; otherwise hold to the
  next day's settlement.
- **Where the edge would live:** **dealer pinning** carried overnight, a structural effect. It is one
  case of 12, held overnight.
- **His live figures:** 53% wins, average win larger than average loss; no amounts given.
- **What would falsify it:** the next day's close lands no nearer the highest-gamma strike than the
  13:30 spot predicts.
- **Data gap:** the store fetches the 0DTE expiry only (`fetch.py` refuses anything else). This needs
  the next day's expiry from 13:30, with its quotes overnight and through the next session. That is a
  fetch extension (a second expiry on each session), and the signal test needs it too, because the
  highest-gamma strike is read from that expiry's own profile.
- **Smallest test:** the signal first. Measure the distance from the next close to the highest-gamma
  strike, against its distance from the 13:30 spot, as in 12(a). Price the fly only if the signal
  exists.
- **Build only if:** as 12, then positive after costs with his take-profit.
- **Retired, not run (2026-10-30, the user's call).** Despite its name it is no gamma scalp: nothing
  is long gamma and nothing is hedged. It is a short 1DTE iron fly, so its only possible edge is
  pinning carried overnight, which is 12(a) held for a night. That read was invalidated rather than
  answered, and no corrected pin test has been declared. The nearest evidence that exists is against
  it: the prior-close pin fly (10) failed, and the overnight 1DTE SPX premium is about fair at mid,
  with the spread and fees taking the rest (19 and 22, design and holdout). Running it would need
  tomorrow's expiry and its open interest from 13:30, which no store holds, and a full pass rule,
  to test a mechanism with no new reason to expect an edge. Reopen only with a new mechanism and a
  newly declared test, as 12 says.

### 12. GEX levels, revisited with history

*Sources: videos 5, 7 and 14 of the review; the second source's gamma scalper (11). Moved out of "not
worth revisiting" on 2026-10-18.*

- **Why reopen it:** the evidence that closed it was short. It came from the 10-15 sign-gate replay
  over recorded sessions and bwb's `wall` arm, and the recorder has held per-strike profiles only
  since 10-05. The backtest store writes the recorder's own `gex_profile_history` and
  `gex_regime_history` tables for every vendor session: per-strike open interest, volume, IV and
  gamma, plus walls and the flip. So the same readers can be run over years instead of weeks.
- **Where the edge would live:** a **flow effect**, dealer hedging. Long gamma at a strike fades
  price toward it; short gamma chases price away.
- **The reads to test, signal first, each against a same-distance baseline** (walls tend to sit on
  round strikes near spot, so the baseline is a strike at the same distance, not a random one):
  - *(a) Pin:* the close lands nearer the highest-gamma strike (or a long-gamma cluster) than a
    same-distance strike (video 5, 11).
  - *(b) Barrier:* price crosses the largest long-gamma strike above or below by the close less often
    than a same-distance strike (videos 7 and 14: sell beyond the node).
  - *(c) Regime:* net-positive gamma sessions realise a smaller range relative to the expected move
    than net-negative ones (video 7's fade versus chase). The sign gate already lost on this in our
    short sample; history decides whether that was the sample.

  Read each two ways: by gamma, and by **open interest alone**. Video 7 reads the vendor's chart as
  contract counts, so far out-of-the-money clusters still count.
- **What would falsify it:** no read separates outcomes from its baseline out of sample.
- **Caveats to declare before running:**
  - The store's gamma is computed from the vendor's IV (`greeks.bs_gamma`), not taken from a live
    feed.
  - The store's profile covers the 0DTE expiry only. An all-expiries level isn't reproduced, so the
    test states which one it uses.
  - Profile strike counts differ between the vendor and the recorder (the validation report carries
    both).
  - Until validation unlocks, a read is a provisional look on the design window only (see
    "Provisional now" above). Results are licensed and stay under `~/.cherrypick`; this doc records
    only that a read passed or closed, as for 4 and 8.
- **Build only if:** a read beats its baseline in most years. Then a structure priced at that level
  (a credit spread beyond a barrier, or a fly at a pin) nets positive after costs. A passing read
  becomes a proposal for flies' `call_wall` rule or a new arm, landing at a boundary.
- **Closed (2026-10-19), reviewed 2026-10-25:** the barrier and regime reads fail. The pin read, as
  declared, could never pass, so it tested nothing. The gamma barrier read was re-run after a
  put-wall fix and still fails. See "Results of the provisional looks" for what stands.

### 13. A screener for credit structures the model calls positive-expectancy

*Source: the second source's set-up video (see [strategy-sources.md](../docs/strategy-sources.md)), two discretionary trades placed live after a
sell-off.*

- **Rule as stated:** in the vendor's trade-ideas screener, look for iron condors and credit spreads
  on single stocks (index ETFs excluded) that meet all of these:
  - reward to risk ≥ 100%;
  - probability of max profit ≥ 50%;
  - 7 DTE or less;
  - at least 2% out of the money.

  Take profit at 40%; otherwise hold to expiry. His examples: an ORCL 2 DTE iron condor at $0.47
  (mid $0.49; 88% reward to risk once filled), and a 17 DTE VZ call spread at $1.26 (101%). Entered
  after a sell-off, to catch the contraction of a volatility spike.
- **Where the edge would live:** a **risk premium**, the variance premium sold when IV is high after
  a sell-off. The screen itself is a different matter. A credit structure with reward to risk of
  100% or more *and* at least a 50% chance of max profit has positive expectancy by the screener's
  own model. Under fair pricing that can't happen. So the screen selects the trades where the model's
  probabilities disagree most with the market: skew the model flattens, stale or wide mids (ORCL's
  quote was wide), or event risk the model leaves out. That makes it a **model-error selector**
  unless shown otherwise.
- **What would falsify it:**
  - *(a)* Trades passing both thresholds win max profit no more often than their prices imply, and
    net no better than same-delta structures that fail the screen.
  - *(b)* Selling after a sell-off earns no more of the variance premium than selling on other days.
- **Data:** Dolt option chains (end of day, dense from 2024; sparse before) and daily bars for single
  stocks. The ThetaData store is SPXW 0DTE only, so this doesn't use it.
- **Smallest test:**
  - *(a)* From the chains, build the candidates each day (ICs and verticals, ≤7 DTE, ≥2% OTM). Score
    probability of max profit from each leg's own IV, as a screener would. Then compare the
    both-threshold set with a same-delta control on realised max-profit rate and net at natural less
    25%. Exclude earnings spans, which the screen doesn't.
  - *(b)* Split the same candidates by a prior-week drawdown in the underlying, or IV rank.
- **Build only if:** (a) the screened set nets positive after costs and beats the control in both
  halves of the sample, or (b) the after-sell-off split is positive where the rest isn't. Expect (a)
  to fail. A pass would more likely point at a premium already measured: the vendor income
  screeners' short puts and credit spreads, and `curve`'s VXX regime gate.
- **Provisional look, 2026-10-18: fails both tests; closed.** Dolt end of day, design window, 10–17
  DTE, 40 names. All figures are q25 net per trade.
  - **(a)** 132 of 561,324 candidates passed the screen: 7 in H1, 125 in H2. Model P(max profit)
    0.61, realised 0.58. Mean +$52, but the interval spans zero in both halves (H1 −$10 to +$152;
    H2 −$75 to +$187). Their excess over same-type, same-delta trades spans zero too (H1 −$0 to
    +$191; H2 −$18 to +$80).
  - **(b)** The ~0.20-delta spreads on sell-off days: H1 −$4 (−$17 to +$8); H2 +$0.5 (−$24 to
    +$24).
  - *Seen, not tested:* on all other days the same spreads lost: −$14 in H1, −$21 in H2, both
    intervals below zero. A sell-off-versus-other difference wasn't a declared test, so acting on it
    would need its own.
  - Not tested: the 7-DTE version (no Dolt expiry that short) and the 40% take-profit.

### 14. Selecting credit spreads: which names, which side

*Source: a hand-placed credit-spread habit (2026-10-19). Credit spreads on the monthly 30-45 days out, sold for
premium, at a credit of 35-40% of the width, on both sides. The Screeners page's credit-spread tab
still shows the vendor's lists, which stop on 2026-10-24, because which names make them was never
reproduced (the best rule found picked 10-15% of its slots right).*

- **Rule as traded:**
  - the standard monthly 30-45 days out;
  - a put spread (bullish) or a call spread (bearish);
  - the working credit 35-40% of the width;
  - no earnings report inside the trade.
- **Where the edge would live:** a **selection signal**.
  - At 35-40% of the width the short strike sits near 35-40 delta, so the payoff is mostly
    direction.
  - The premium alone has measured fair to slightly negative after costs: the short-put and
    covered-call delta studies (2026-10-19) and the delta-hedged put tests.
  - A spread earns here only if something picks the name and the side better than chance.
- **Selectors, each a side:**
  - **A: `mr-300m` → put spread.** The one setup that passed the historical study's confirmation:
    mean reversion, long, on names trading $300M a day ([setups.md](../packages/technicals/docs/setups.md),
    round 2). It was tested on stock fills only; this asks whether it survives as an option trade.
  - **B: the signal board → either side.** A put spread where 3 or more of the board's methods agree
    bullish, a call spread where 3 or more agree bearish. The methods are stage, sector rotation,
    fundamentals against industry peers, fundamentals against price, the trend scan and analyst
    revisions. This is the "fundamentals against the industry, mixed with technical signals"
    hypothesis for how the vendor picked its names. Its fit to the vendor's lists is not the test;
    whether it makes money is.
  - **C: the short setups → call spread.** The short pullback and fading strength (mean reversion,
    short). As stock shorts they lost money through 2011-2026, and fading strength did worse than
    random. A call spread is not a stock short, though: it wins if the stock merely fails to rally
    past the short strike, and gives up nothing below it. This asks whether that difference is
    enough.
  - **D: SPY, QQQ, IWM with no selector → both sides.** The reference: the place premium selling
    has looked least bad. A stock selector has to clear it to be worth a list.
- **Structure, the same for every selector:**
  - the latest standard monthly 30-45 days out at entry (no trade when there is none);
  - the short is the out-of-the-money strike nearest 0.40 delta;
  - the long is the widest listed strike beyond it whose working credit is 35-40% of the width;
  - no trade when no width lands in that range.
- **Entry and fills:**
  - Entry is at the end of the session after the signal, on that session's quotes.
  - Fills are at the working price (the mid less a quarter of the width) both ways.
  - Costs are `core.fees`' schedule plus $5 for each leg settled in the money.
- **Excluded:**
  - an earnings report between entry and expiry;
  - a call spread across an ex-dividend date (early assignment is not modelled, so a spread that
    risks it is left out and counted);
  - trades across a suspected unadjusted split (`history.suspected_actions`).
- **Exits:**
  - **(i) hold to expiry**, the primary exit;
  - (ii) close at half the credit, on end-of-day marks;
  - (iii) close on the selector's own exit, for A and C;
  - (ii) and (iii) are reported but cannot pass on their own.
- **Universe:** every name that, on the session before entry, has listed options and a 50-session
  median dollar volume of at least $300M on raw bars, the study's own universe rule. Weekly-option
  listings have no history here, so the options-tradable label is not used.
- **Baseline, per selector and side:** five matched random entries for each selector trade. Each is
  the same name, a random session in the same calendar year on which the name was in the universe,
  and the same structure, exits, costs and exclusions. The test is what the selector adds, not
  whether spreads paid in a rising market.
- **Data:**
  - End-of-day option quotes from the ThetaData subscription, fetched for the universe into
    `packages/backtest`'s store. A new fetch: the store holds SPX intraday only.
  - Bars, the board's inputs and the study's setups from `history.db`, rebuilt as of each session.
  - **Window:** from the later of 2017-11 (Dolt's first estimate snapshot, 2017-10-26, which B's
    fundamentals need) and ThetaData's first end-of-day chain. It ends at the holdout boundary
    (`cherrypick.backtest.settings`). *Amended 2026-10-20 by the probe result below: the deciding
    window starts 2020-01.*
  - A, C and D may start earlier if ThetaData reaches back further; B never does.
  - The halves are split by date at the window's midpoint.
  - Results stay under `~/.cherrypick`, per the licence.
- **Probe first, before any fetch:**
  - which years the subscription serves end-of-day chains for single stocks;
  - whether a whole chain comes in one request;
  - the fetch's size and time for the universe;
  - the result decides the window, and is recorded here.
- **Probe result (2026-10-20), and the window it sets.** Declared before any option data was fetched.
  - **Depth:** the Standard subscription serves end-of-day single-stock chains from 2016. 2012 and
    2014 need the Professional tier and were refused. Expirations are listed from 2012, but listings
    are not quotes.
  - **No whole-market file:** the per-day file (`option_flat_file_eod`) is Professional-only.
  - **Speed:** one name's chain for one session takes about a second. A 45-session range of one
    expiry took about 30 seconds.
  - **So the fetch is event-driven:** with hold-to-expiry the primary exit, a trade needs only its
    entry session's chain, because the expiry value comes from the stock's close. The half-credit
    exit's daily marks are fetched only for a selector that passes on the primary exit.
  - **Earnings (amendment):** Dolt's earnings calendar starts 2020-01-22, and `eps_history` holds
    quarter-ends, not report dates. So the **deciding window is 2020-01 to the holdout boundary**,
    where the earnings exclusion is exact, and its halves are split at its midpoint.
  - **2016-2019** are reported beside it, with reports approximated as 14-60 days after each quarter
    end. Those years can't pass or fail a selector.
  - B's own start (2017-11) is unchanged and falls inside the reported years.
  - The report (counts and timings only) is kept at
    `~/.cherrypick/data/backtest/results/research/item14-probe-20261020.txt`.
- **Trade counts (2026-10-20, local bars only; no option data yet).** Over 2016-01 to 2026-09, on the
  4,970 names that ever traded $300M a day. A signal is a trade only if a standard monthly falls 30-45
  days after entry, which about 55% do.
  - **A** (`reversion`): 2,828 trades, 2,207 of them from 2020.
  - **C** (`pullback-short`): 1,873 trades, 1,309 from 2020.
  - **C** (`reversion-short`): 5,167 trades, 4,131 from 2020.
  - **D:** 297 entry sessions across 3 funds and both sides, 1,782 trades.
  - **B** is counted once its historical board is built.
  - **Fetch size:** with five matched baselines a trade, about 60,000 one-session chain requests,
    about 46,000 of them in the deciding window. That is before the earnings exclusion, and
    overnight work for a few workers at about a second a request.
- **The plan itself** (2026-10-20, local data only): `packages/backtest/scripts/credit_spread_plan.py`.
  - **What it does:** applies every exclusion above and draws the five baselines per trade with a fixed
    seed. It writes `trades.json` and the fetch's `requests.json` under
    `~/.cherrypick/data/backtest/results/research/item14/`.
  - **Window:** trades end on the design window's last day (2025-06-30). A trade whose expiry falls in
    the holdout is dropped.
  - **Deciding-era trades:**
    - A: 1,150;
    - C `pullback-short`: 614;
    - C `reversion-short`: 1,338;
    - D: 683.
  - **Reported years are thin:** 2016-19 hold 300, 101, 238 and 543. The 14-60-day report
    approximation covers most 30-45-day trades.
  - **Fetch:** 21,707 distinct chain requests, since trades and baselines share chains.
- **Passes if,** for a selector and side, with the hold-to-expiry exit:
  - the mean of (selector trade's net − the mean of its five matched baselines' net) is positive;
  - its one-sided t is above 2 in **both** halves;
  - the selector's own mean net per trade is positive in both halves;
  - it survives Holm across the five selector-sides tested (A, B-put, B-call, C, and D's two sides
    reported as reference, not tested).
  - Fewer than 100 trades in a half is no verdict, only counts.
- **What would falsify it:** no selector beats its matched baseline; or one does but loses money
  outright (a better loser is not a list).
- **Known limits, declared:**
  - B's sector map holds today's names only, which biases the older years towards survivors.
  - The board's three flow tags are not counted, as on the live board.
  - Revisions cover the names their fetch has read.
  - Early assignment is not modelled, so call-spread results are an upper bound beside the ex-date
    exclusion.
  - Fills at the working price assume a liquid chain, which the $300M universe makes likelier but
    does not ensure; trades whose legs fail the leg bars on the entry quote are reported separately.
- **Build only if:** a selector passes. A pass becomes a proposal for the credit-spread tab, and for
  manage's spread candidates, which today build the vendor's structure with no side rule. It is
  never an arm by itself.
- **Selector B, as declared above (2026-10-23).** Its historical board is `scripts/board_history.py`:
  the live board's six methods (`technicals/board.py`) replayed on every session from 2017-10-26, each
  input cut at the session, with a look-ahead guard that re-reads a sample through the live
  `board.tags_on` and refuses the build on any difference. B's trades are built exactly as written
  above (the short nearest 0.40 delta, the widest long at 35-40%, else no trade), but its test is
  not: the amendment below pools its put and call sides into one member of the Holm family (see
  **Holm** there). Two details the text left open, fixed here before any B trade was priced:
  - **A signal** is a session on which a name's count on one side reaches 3 or more having been
    below 3 on that side the session before (a fresh reading, as a setup's entry is), on a name in
    item 14's universe that session. A name with a B trade open on that side (entry to expiry) takes
    no second one.
  - **The universe** is single-name stocks only, as on the live board (it reads no fund).
- **Amendment (2026-10-23): A' and C', a new hypothesis, fixed before any B trade was priced.**
  *Source: the user, 2026-10-23, after the declared run starved A and C of trades.* The same
  selectors (A: `mr-300m` put spreads; C: the short pullback and fading strength as call spreads),
  the same trades and five matched baselines from `trades.json`, the same expiry, fills, costs,
  exclusions, window, halves and pass rule. **Only the structure changes:**
  - **Short:** among the two-sided out-of-the-money strikes whose delta is between **0.30 and 0.50**
    in absolute value, taken in order of their distance from 0.40 (the nearer first; a tie goes to the
    strike further out of the money), the first for which some listed long beyond it gives a working
    credit of 35-40% of the width.
  - **Long:** for that short, the widest such strike.
  - **No trade** when no short in the band admits one; counted, as before.
  - **Baselines** are priced under the same rule, so a trade and its baselines share one structure.
  - **Holm:** A', B and C' are corrected together as one family of three (B's put and call sides
    pooled into one selector, each side also reported). D stays the reference, not tested. This
    replaces the family in the pass rule above (A, B-put, B-call and C), and it changes B's test:
    its two sides were two members of that family and are now one, which changes both its
    multiple-testing correction and its power (one test on the pooled trades, in which an edge on
    one side can be diluted by the other). They are pooled to keep the family at three members; no
    other reason was recorded when this was written.
  - **The original A and C** stay on the record as the 2026-10-21 run's result (no verdict: too few
    paired trades in each half). They are not members of this family, and A' and C' do not replace
    that result.
  - **Not a clean test:** a post-hoc version of this structure (the same search with no delta band)
    was already looked at in the 2026-10-21 sensitivity run, and it failed. Whatever A' and C' show
    is read with that in mind, and the result says so.

### 15. Which strike and exit for a bullish put spread on `mr-300m`

*Source: the income review (2026-10-21). After item 14 gave no verdict, the user asked which strikes a
bullish put spread should use when a directional signal stands behind it, and whether closing at 50%
of the credit helps. Declared here before any of it is run.*

- **Question:** does `mr-300m`, the one directional signal that passed its historical confirmation,
  make a put credit spread worth its risk after costs, and if so with which short strike and which
  exit? The answer decides manage's put-spread candidates (`packages/manage/README.md`).
- **Where the edge would live:** the **selection signal**. Item 14's delta comparison found no edge in
  the premium alone; a spread earns here only if the signal moves the odds of finishing above the
  short strike by more than the costs.
- **Entries:**
  - **Signal:** every `mr-300m` long entry in item 14's plan (`trades.json`, selector A), entering at
    the end of the session after the signal on that session's quotes.
  - **Baseline:** two matched random entries per trade, drawn from item 14's five (same name, a random
    session in the same calendar year on which the name was in the universe), first two by its fixed
    seed. Two, not five, to bound the daily-mark fetch below.
  - **Excluded,** as item 14: an earnings report between entry and expiry, a suspected unadjusted
    split. No ex-dividend exclusion for puts.
  - **Universe (amended 2026-10-21, before any of it was run):** **single-name stocks only** -- every
    signal on a name `history.db` does not list as a fund (`listings.is_etf`). That is 285 names and
    736 signal trades in the deciding window before the structure's own drops, against 1,101 with the
    funds. Funds are left out because single names and a few chosen funds are asked about separately
    (item 16), and because a mean-reversion long on an inverse fund is a short.
    GLD, SLV, GDX and GDXJ, which do clear the signal's liquidity rule, are reported as one row of
    their own (12 signals in the window: never a verdict).
- **Structure (one rule for every cell):**
  - **Expiry:** the latest standard monthly 45 to 60 days after entry; no trade when there is none.
  - **Short:** the out-of-the-money put nearest **0.20, 0.30 or 0.40** delta (three cells).
  - **Long:** the listed put nearest **half the short's delta** (0.10, 0.15, 0.20), so each cell keeps
    its shape on every name, a high-IV name getting a wider spread in dollars. No trade when that is
    the short's own strike.
  - **No credit-share floor.** The credit is an output.
  - Delta: Black-76 on a forward from put-call parity at the three strikes nearest the close, IV from
    each strike's mid, r = 0, calendar days, as item 14's run.
- **Exits (two cells each):**
  - **(i) hold to expiry**, settled at intrinsic from the expiry close, capped at the width;
  - **(ii) close at 50% of the credit** on an end-of-day mark, **else at 21 days to expiry**, else
    hold.
  - No stop-loss arm: the strangle management test (2026-10-20) found stops lose in both halves.
- **Costs:** fills at the working price (`legbars.structure_prices`: the mid credit less a quarter of
  the legs' bid-ask widths) on entry and on any early close; `core.fees` per leg; $5 for each leg
  settled in the money. Early assignment of a deep in-the-money put is not modelled: an upper bound.
- **Marks for exit (ii):**
  - **Modelled, for every trade:** each leg repriced each session from the stock's close and the
    name's daily IV in `history.db`, scaled by the leg's entry IV over the name's entry-day IV (the
    entry skew held fixed), at the leg's own remaining time.
  - **Real, for a sample:** 200 trades drawn at random (fixed seed) across signal and baseline, their
    expiry's end-of-day chain fetched for every session from entry to exit.
  - **The model is used only if** on the sample its 50%-hit rate is within 5 points of the real one,
    and its mean net per trade as a share of max loss is within 2 points. If it is not, exit (ii) is
    reported as not decidable from the model, and decided only on a fuller real-mark fetch.
- **Reported per cell (short delta × exit), signal and baseline:**
  - trades; mean net per trade as a share of max loss (the comparable figure across accounts) and in
    dollars per unit; credit as a share of max loss; win rate;
  - for exit (ii): the share reaching 50%, the median sessions to it, and the share closed at 50% that
    would have finished worthless anyway (what the early close gave up);
  - worst trade, cost drag (round-trip costs ÷ credit);
  - **fit by budget:** the share of signals whose one unit's max loss fits a per-trade budget of
    $250, $361, $500, $1,000 and $2,500, and the signals a month that leaves at each.
- **Window:** item 14's deciding window, 2020-01-22 to 2025-06-30, halves split at its midpoint;
  2016-19 reported only.
- **Passes if,** for a cell:
  - the mean of (signal trade's net − the mean of its two baselines' net), as a share of max loss, is
    positive with a one-sided t above 2 in **both** halves, t clustered by expiry date;
  - the signal's own mean net per trade is positive in both halves;
  - it survives Holm across the six cells.
  - Fewer than 100 trades in a half is no verdict.
- **Decides:** manage's put-spread candidates use the best passing cell (its short and long rule and
  its exit), on names with a live `mr-300m` signal. If none passes, put spreads stay offered with "no
  tested edge" at the least-bad unconditioned short from item 14's comparison.
- **Data:** item 14's store holds 30-45-day expiries only. The 45-60-day entry chains for the signal
  and its two baselines, and the 200 sampled trades' daily chains, are a new fetch into the same store
  (`fetch-chains`), run only while no other session holds the ThetaData login. Results under
  `~/.cherrypick`, never in this repo.

### 16. Put credit spreads on liquid metals and bitcoin funds

*Source: the income review (2026-10-21). Beyond single names, a liquid metals-fund set
(GLD, GDX, SLV, GDXJ, SIL and SILJ) and a bitcoin fund are the natural credit-spread candidates. `mr-300m` fires on them 12 times in five
years and never on SIL or SILJ (about $15M a day, against its $300M rule), and precious metals trend
rather than revert. So this asks the premium question directly, with no signal. Declared before any
of it is run.*

- **Question:** on each of these funds, is a put credit spread worth its risk after costs, and with
  which short strike and which exit? The expectation, from the short-put delta studies, is "least bad,
  not edge"; this measures it on these funds.
- **Funds and what decides each:**
  - **Precious metals:** GLD, SLV, GDX, GDXJ, SIL, SILJ, each decided on its own.
  - **Bitcoin:** **BITO** (options from 2021-10) decides; its futures-roll drag makes it a
    conservative stand-in for a short put. **IBIT** (options from 2024-11, about seven monthly cycles
    before the window ends) is reported, never decided. The holdout after 2025-06-30 may be opened
    for IBIT alone later, under these same rules, once it has enough cycles.
- **Entries:** every Monday (or the next session when Monday is a holiday) on which a standard monthly
  expires 45 to 60 days later, entering at that session's close on its quotes. No signal and no
  baseline: overlapping trades on one expiry are handled by clustering t by expiry date.
- **Structure, exits and costs:** exactly item 15's -- shorts at 0.20, 0.30 and 0.40 delta, the long
  at half the short's delta, no credit-share floor; hold to expiry against close at 50% of the credit
  else at 21 days; working-price fills, `core.fees`, $5 per leg settled in the money; early
  assignment not modelled.
- **Marks:** **real** end-of-day chains for every session of every trade. The universe is small
  enough to fetch them all, so no model is needed here.
- **Window:** 2020-01-22 to 2025-06-30 (BITO from its first listed monthly), halves split at its
  midpoint.
- **Reported per fund and cell:** item 15's figures (net and credit as a share of max loss, win rate,
  50%-hit rate and sessions to it, what the early close gave up, worst trade, cost drag, fit by
  budget), plus the leg bars' pass rate on entry quotes, which says whether SIL's and SILJ's chains can
  be filled near the mid at all.
- **Passes if,** for a fund and cell: the mean net per trade as a share of max loss is positive with a
  one-sided t above 2 (clustered by expiry) in **both** halves, surviving Holm across that fund's six
  cells. Fewer than 40 trades in a half is no verdict.
- **Decides:** a passing cell becomes the rule manage and the Screeners lists use for that fund's put
  spreads. A fund with no passing cell keeps "no tested edge" at its least-bad cell, which the report
  names.
- **Data:** a new fetch into item 14's store (`fetch-chains`): every entry session's chain and every
  later session's chain for each trade's expiry, about 70 monthly expiries a fund. Run only while no
  other session holds the ThetaData login. Results under `~/.cherrypick`, never in this repo.

### 17. Our own credit-spread list: setup, side and width, per symbol

*Source: the user (2026-10-24), when the vendor subscription ended and its credit-spread tab froze at
the 2026-10-23 lists. The list is to come from the short-put screener's universe and the chart
setups, on both sides, with the width analysed per symbol. Item 14 fixed the structure (a 0.40-delta
short, the widest strike giving 35-40% of the width) and never crossed setup, side and width; this
does. Declared here before any of it is run.*

- **Question:** for which setup and side, short strike and width, does a credit spread pay after
  costs, and does a width picked per symbol beat one width for every name? The answer is the
  credit-spread tab's rule.
- **Where the edge would live:** the **selection signal**, with width as payoff shaping. Items 14-16
  found no edge in the premium alone, so a cell earns only if its setup moves the odds past the short
  strike by more than the costs. A per-symbol width can only help if a name's own strike spacing,
  skew or move size makes one width repeatably better there.
- **Setups, each mapped to a side** (the rules exactly as [setups.md](../packages/technicals/docs/setups.md)
  states them, parameters unchanged):
  - **Trend following:** long → put spread; the short mirror → call spread.
  - **Pullback in a trend:** long → put spread; the short mirror → call spread.
  - **Mean reversion:** long → put spread; the short mirror → call spread.
  - **Breakout:** long → put spread; the breakdown → call spread.
  - Eight setup-sides. Entry is at the end of the session after the signal, on that session's quotes.
- **Universe:** the short-put screener's rule, as of the session before entry: listed options and a
  50-session median dollar volume of at least $100M on raw bars. Weekly listings have no history
  here, so the weeklies half of the live rule is not applied. Funds and single names together, with
  inverse and leveraged funds left out.
- **Baseline:** five matched random entries per trade, as item 14 (the same name, a random session in
  the same calendar year on which it was in the universe, the same structure, costs and exclusions).
- **Structure:**
  - **Expiry:** the latest standard monthly 30-45 days after entry; no trade when there is none.
    45-60 days reported only.
  - **Short:** the out-of-the-money strike nearest **0.20, 0.30 or 0.40** delta.
  - **Width, in two units, each its own family:**
    - **strike steps:** the long 1, 2, 3 or 5 listed strikes beyond the short;
    - **expected move:** the long at the listed strike nearest the short plus (or minus) 0.25, 0.5 or
      0.75 of the 1-SD move to expiry (the at-the-money IV × √(days/365) × the close).
    - No trade when the long would be the short's own strike.
  - **No credit-share floor.** Credit received is an output: credit ÷ width and credit ÷ max loss are
    reported on every trade.
  - Delta and IV as item 15 (Black-76 on a parity forward, r = 0, calendar days).
- **Scoring exit:** **hold to expiry**, settled at intrinsic from the expiry close, capped at the
  width. This is the scoring convention only: the live position decides the real exit, so the list
  states no exit rule. Close-early variants are not run.
- **Costs and exclusions:** item 14's. Fills at the working price (`legbars.structure_prices`),
  `core.fees` per leg, $5 for each leg settled in the money. Excluded: an earnings report between
  entry and expiry, a call spread across an ex-dividend date, a suspected unadjusted split. Early
  assignment is not modelled, so call spreads are an upper bound.
- **Window:** item 14's deciding window, 2020-01-22 to 2025-06-30, split at its midpoint into H1 and
  H2. 2016-19 reported only.
- **Two rules under test, per setup-side and width family:**
  - **Pooled pick:** the (short, width) cell with the best mean net per trade as a share of max loss
    in one half, scored in the other.
  - **Per-symbol pick:** for each symbol, the cell that was best in one half on that symbol's own
    trades (needs at least 8 of them; fewer falls back to the pooled pick), scored in the other.
  - Each rule runs both ways (pick in H1, score in H2; pick in H2, score in H1), so every score is
    out of sample.
- **Passes if,** for a setup-side, width family and rule, **in both directions:**
  - the mean of (trade's net − the mean of its five baselines' net), as a share of max loss, is
    positive with a one-sided t above 2, clustered by expiry date;
  - the rule's own mean net per trade is positive;
  - it survives Holm across the 32 tests (8 setup-sides × 2 width families × 2 rules).
  - Fewer than 100 scored trades in a direction is no verdict.
  - **The per-symbol pick earns its place** only if it also beats the pooled pick on the same trades
    (paired t above 2 in both directions). Otherwise the list uses the pooled width for every name.
- **Reported, per setup-side and cell, pooled and by symbol:** trades; mean net as a share of max loss
  and in dollars per unit; credit ÷ width and credit ÷ max loss; win rate; worst trade; cost drag
  (round-trip costs ÷ credit); the share of entries whose legs clear the leg bars on the entry quote.
  The per-symbol tables are descriptive and never a verdict on their own.
- **Decides:** the credit-spread tab on the Screeners page (replacing the vendor's frozen one) and
  manage's spread candidates.
  - **A pass:** the tab lists names with a live passing setup, on its side, at the passing short and
    width (per symbol where that rule earned it), with the credit received.
  - **No pass:** the tab lists the least-bad setup-side and cell the report names, under a standing
    "no tested edge" note, like the short-put list.
- **Data:** the setups and bars from `history.db`, as of each session. Entry chains already in item
  14's store (`eod_chains.db`) are reused; the rest are a new `fetch-chains` run, only while no other
  session holds the ThetaData login and stopping before 18:45 ET on trading days (`backtest-fetch`).
  Results under `~/.cherrypick`, never in this repo.
- **Known limits, declared:** the setups lost as stock trades in their historical rounds (only
  `mr-300m` passed, on $300M names, and failed as a put spread in item 15), so the prior is low; the
  $100M universe takes in thinner chains than item 14's, which the leg-bar share reports;
  breakouts are rare, so their setup-sides may end as no verdict.
- **The plan** (2026-10-24, local data only, before any option data was read):
  `packages/backtest/scripts/credit_spread_plan.py --item 17`, item 14's planner with item 17's spec. Its exclusions,
  baselines and request file are item 14's; re-run for item 14, it reproduces item 14's plan byte for
  byte. Seed 20261024. The universe is every name that ever traded $100M a day, less the declared
  leveraged, inverse and volatility funds.
  - **Deciding-era trades** (2020-01-22 to the design window's end), before the five baselines each:

    | Setup | Put spread (long) | Call spread (short mirror) |
    |---|---|---|
    | Trend following | 2,088 | 1,175 |
    | Pullback | 2,934 | 1,604 |
    | Mean reversion | 3,192 | 3,452 |
    | Breakout | 233 | 172 |

  - **Fetch:** 97,402 distinct chain requests, 12,500 of them already in the store from items 14-16
    and B. That leaves 84,902 to fetch, 67,345 of them deciding-era; the request file puts those
    first. At item 14's pace (about 3 a second with 3 workers) that is 7-9 hours.
  - 50 trades are short of five baselines (thin years).
- **A deviation, recorded after the run (2026-10-25):** the pass test above declares the excess as
  (the trade's net − the mean of its baselines' net) as a share of max loss, but the one run scored
  each trade's net over its own max loss less the mean of each baseline's net over that baseline's
  own max loss. The two differ only where a baseline's max loss differs from its trade's. The run and
  its verdict stand as run, and the script keeps that measure for item 17 so the run reproduces.

### 18. Mean-reversion put spreads, tested once on the holdout

*Source: item 17's one run (2026-10-25). It ran on licensed vendor history, so, as for items 4, 8, 9,
10 and 12, only the verdict is recorded here; every figure is in the local result
(`~/.cherrypick/data/backtest/results/research/item17/study.json`). Item 17 found no pass. One cell
came closest: mean-reversion put spreads, short nearest 0.20 delta, long 0.75 of the expected move
beyond. It met item 17's bars in both directions except Holm across its 32 tests, and it was chosen
by looking at those 32. So this tests that ONE cell, declared before anything is fetched, on data no
look has touched. The user approved the test on 2026-10-25. Declared here before any of it is run.*

- **Question:** does that cell earn after costs over random entries, on sessions item 17 never saw,
  **when only liquid strikes are traded**?
- **Where the edge would live:** the **selection signal**, with the structure fixed. A mean-reversion
  entry comes after a short-term drop in an uptrend. Put skew is then richer, and the name has
  bounced more often than chance, so a far out-of-the-money short with a wide wing may collect more
  than the move it is exposed to.
- **What item 17's readout says about the rule (read before declaring; figures local only):** most
  of the cell's excess over random came from the random entries losing, while the cell itself was
  near breakeven per unit of risk. Its credit was a small share of the width. Its slippage, averaged
  over every entry (most of them illiquid), was large next to its mean net. And only a minority of
  its entries had legs that clear the bars. So the third bar below, the trade paying on its own
  risk, is the one that matters, and the test is held to liquid strikes.
- **Rival explanations, each with its check:**
  - *Drift:* a rising market makes every short put look good. **Check:** the score is excess over
    five matched random entries (same name, same calendar year, same structure and costs), which
    take the same drift.
  - *Winner's curse:* the best of 32 cells is lucky by construction. **Check:** one declared cell,
    on the untouched holdout, with no re-choosing of short or width.
  - *A few names carry it:* **Check:** the result in each name-half (B9) and the share of the excess
    from the five largest names, both reported.
  - *A calm year:* **Check:** results by B8 environment and by B4 ATR band, reported. A pass that
    lives in one cell is noted as such.
- **The four parts:**
  - **The trades:** **liquid entries only**, those whose two legs clear the spread/two-sided bars
    (`legbars`) on the entry quote. That is how the spread would actually be placed (the user,
    2026-10-25: "the practical application would only use liquid strikes"). Each trade's baselines
    are held to the same bar. The store holds no open interest, so the bar is spread and
    two-sidedness only.
  - **Measured:** each trade's net minus the mean net of its matched baselines priced in the same
    cell, as a share of max loss. Also the cell's own mean net, in dollars and as a share of max loss.
    The script computes this as declared, (trade net − mean baseline net) ÷ the trade's max loss,
    and not with item 17's per-trade returns (the deviation noted under item 17), from 2026-10-25,
    before the run.
  - **Expected:** a positive excess of the size item 17 measured for this cell (in its local result).
  - **Window and sample:** the holdout, **2025-07-01 to 2026-10-12** ("the re-test, on the most
    recent window", above), read **once**, about 15 monthly expiries. Liquid entries are a minority
    of the cell's entries, so the scored sample is expected to sit near the 100-trade floor, and a no
    verdict is a likely outcome, accepted as one.
  - **Pass-or-fail rule:** all three must hold:
    - the excess has a one-sided t above 2, clustered by expiry date, p from Student's t with
      clusters − 1 degrees of freedom;
    - the cell's own mean net is positive in dollars;
    - **and** its own mean net as a share of max loss is positive. This is stricter than item 17,
      where a positive dollar mean could hide a negative mean per unit of risk.
    - Fewer than 100 scored trades is no verdict. There is no Holm: it is one declared test.
- **Minimum detectable effect (B12):** computed from item 18's own scored liquid trades, clustered
  by expiry, and recorded in the local result beside the verdict. (Amended 2026-10-25, before the
  run: item 17's result kept no per-trade rows, so its spread could not be rebuilt; the user accepted
  the change. Descriptive only.) With about 15 clusters and a liquid-only sample, it is expected to
  sit well above the effect item 17 measured. So this test passes only an edge much stronger than
  item 17's. A fail rules out an edge that large, and says nothing about one of item 17's size. The
  low power is the accepted price of testing the trade as it would be placed.
- **Account for B13's size line:** an account net liquidation value, chosen
  before the run and passed at run time (`--account`, in the local queue row), so the account's
  size stays out of this repo.
- **Structure, unchanged from item 17:**
  - setup `reversion` long → put spread;
  - the latest standard monthly 30-45 days after entry;
  - the short nearest 0.20 delta;
  - the long at the listed strike nearest the short minus 0.75 × the 1-SD move to expiry;
  - hold to expiry at intrinsic capped at the width;
  - item 14's costs and exclusions.
  - Entries whose only monthly is 45-60 days out (the list's fallback) are **not** in the test. They
    are reported apart.
- **Fills:** the pass is judged at the working price (halfway between the mid and the natural fill),
  item 17's convention and the conservative one. Beside it, as description, the same trades and their
  baselines priced at **mid** and at **mid − $0.05** a spread, with slippage and cost drag for each.
  These show how much of any result rests on filling near mid. The only fill evidence the suite holds
  is its own SPX live fills (flies' entries filled at mid − $0.05 most of the time, and the misses
  were the trades moving their way). So mid is optimistic, and no fill assumption here is measured
  for these names.
- **Every entry, liquid or not:** reported beside the test as description, never as the test. This
  was decided on 2026-10-25, before anything in the holdout was fetched or read.
- **Name split (B9):** reported, not a bar. The holdout is too short to require both name-halves.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - the neighbours (shorts 0.20/0.30, longs 0.5/0.75 of the move);
  - costs at 1.5× and 2×, with **1.5× declared as the stress the pass must survive**;
  - the bootstrapped drawdown;
  - the largest size inside a declared 10% of the account.
- **Declared limits (B11):**
  - delisted names settle at the last close;
  - the empty chains are counted;
  - no input reflects only today's state.
- **Data:**
  - the planner gains item 18 (item 17's rules, reversion only, the holdout window);
  - a `fetch-chains` run for its requests;
  - the item 17 study script restricted to this one cell and to liquid entries (a `--cells` option
    and a liquid filter, so the pricing and statistics are the same code);
  - all three queued, each `--after` the one before;
  - the result written under the backtest data dir only.
  - Its figures stay there; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal for the credit-spread tab to promote this selection from "least bad" to
    "tested", with the robustness report.
  - **A fail or no verdict:** closes the cell.
  - Either way the holdout is spent for this cell.
- **Not tested here:** the call-side twin (mean reversion short → call spread). Its item 17 picks did
  not agree on a short, so there is no one cell to declare.

### 19. The Time Warp: two out-of-the-money SPX flies bought at the close, sold the next morning

*Source: a public channel's live final-hour shows (reviewed 2026-10-26; transcripts kept in session
scratch only). The host trades it every session and reports a winning run, with no ledger and no
backtest. He expects a long-run win rate near half and says winners average a few times the debit.
The user approved the test on 2026-10-26. Declared here before any of it is fetched or run; the
two-session fetch smoke test read row counts only.*

- **Question:** does buying the host's fly pair in the last minutes of a session, and selling it the
  next session, earn after costs?
- **Where the edge would live:** the **premium**, in one specific place. The claim is that in a calm
  market the next day's wings are priced for a quiet session, while much of the move happens
  overnight, so a pair of cheap out-of-the-money flies bought at the close is under-priced for the
  gap. That is a claim that the overnight move is under-priced in far wings, not a signal.
- **Look-alikes:** `cherrypick hypotheses --similar` finds no rejected row with this setup and
  structure. The nearest evidence is flies' 0DTE record (retired 2026-10-19: lost on intraday
  strands) and the 0DTE long-fly payoff studies, all intraday. None held overnight.
- **Rival explanations, each with its check:**
  - *Drift:* a rising market pays a call fly more often. **Check:** the pair is two-sided; the call
    and put sides are reported apart, by B8 environment.
  - *A calm span:* **Check:** both time-halves of the design window must pass, and results are
    reported by VIX band.
  - *The exit carries it:* a trail can look good on a lucky path. **Check:** a second arm sells at a
    fixed 10:30 with no judgement, and both arms are Holm-adjusted.
  - *Fills:* far wings are wide. **Check:** the verdict is at the working price; mid and
    mid ± $0.05 a fly are reported beside it.
- **The structure (all of it from the host's stated rules, nothing chosen by us):**
  - SPX weekly options (SPXW), expiring the next trading day E; a Friday's E is the Monday.
  - Two long butterflies, one of calls above spot and one of puts below, each long 1 / short 2 /
    long 1 with wings `w` from the body. `w` by the prior session's VIX close: **20** below 17,
    **30** from 17 to 32, **50** above 32 (his table; 30 is inside his 25-30 band).
  - Entry at **15:50 ET** on session D, from D's 15:50 one-minute quote.
  - Each fly's body is the strike **nearest spot whose fly costs at most 5% of `w`** at the working
    price, walking out from spot one listed strike at a time. All four of its strikes must be quoted
    two-sided. A side with no such body is not entered; a session with neither is skipped and counted.
  - No stop, no adjustment. A fly not sold settles at E's official close (intrinsic).
- **Two exit arms** (the second added by us as the rival check, declared now):
  - **A, the trail (his).** On E's five-minute marks from 09:35, per fly: once its value is above its
    debit, record the high-water mark `h`. Sell when value falls below
    `debit + (1 - g) × (h - debit)`, with `g` = 0.75 before 12:00, 0.50 from 12:00 to 14:00, and
    0.20 after 14:00. Otherwise it settles.
  - **B, a fixed time.** Sell each fly at E's 10:30 mark, whatever it is worth.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`): $1.00 a contract to open,
  clearing, ORF, the SPX exchange fee and TAF on every leg, no commission to close, and $5 per
  in-the-money settlement symbol. About $10 a fly round trip.
- **Measured:** the pair's net per session, in dollars, at one contract each side. Also as a share of
  the pair's debit.
- **Window and sample:**
  - **Design:** 2022-05-16 to 2024-12-31, about 660 sessions. Read for the verdict.
  - **Holdout:** 2025-01-02 to 2026-10-23, about 450 sessions, read **once**, and only if the design
    passes, with the same rules unchanged.
  - Fewer than 100 entered sessions in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean pair net per session above zero with a one-sided t above 2, one session one observation;
  - Holm across the two arms;
  - each time-half of the design window positive;
  - still positive at **1.5× costs**;
  - then the holdout, with mean net above zero and a one-sided t above 2.
- **Minimum detectable effect (B12):** from the design window's own spread of session nets,
  recorded in the local result before the holdout is read. No comparable result exists to plan it
  from: no suite study held a fly overnight.
- **Declared limits (B11):**
  - a fly still open at E's close settles at the SPX close in `SPX-60s.db`'s `daily_closes`, with
    no recovery price. That close is the vendor's official index close from 2024-05-13 and its last
    underlying print before then; the two are reported apart;
  - sessions skipped for missing quotes or no affordable body are counted, by reason;
  - the VIX band uses D−1's close from Cboe's published VIX history (the local market-files copy),
    known at entry; nothing reflects only today's state.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - neighbours: 4% and 6% of `w`; entry at 15:45 and 15:55; widths one band narrower and wider;
  - costs at 1.5× and 2×;
  - the bootstrapped drawdown and losing streak;
  - the largest size inside a declared 10% of the account, with the account passed at run time.
- **Data:** `packages/backtest/scripts/fetch_spx_time_warp.py` writes `SPX-time-warp.db`, declared in
  `stores.STORES`. It holds each session's 15:45-15:55 chain for the next expiry at one minute,
  and that expiry's next session at five minutes. The study script reads only it and `SPX-60s.db`. Results go under the
  backtest data directory only. Its figures stay there; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal for a paper arm of the trade beside the suite's loops, with the
    robustness report.
  - **A fail or no verdict:** closes this structure as specified.
- **Holdout read anyway (2026-10-27), at the user's request; exploratory, not a verdict.** The
  declared rule reads the holdout only after a design pass, so this run cannot overturn the fail.
  Run with the rules unchanged: both arms fail every check there too, the trail no better than the
  10:30 sale. The holdout is now spent for this specification; a revised Time Warp needs a new one.
  Local result: `.../item19/study-2025-01-01-2026-10-23.json`.
- **Not tested here:**
  - his "Convex Stack" (one with-trend 4-5DTE fly, twice a week), declared as item 20;
  - his late-day 0DTE broken-wing scalp, which depends on his chart levels. Its volume-profile rule
    is not yet known well enough to code.

### 20. The Convex Stack: one with-trend SPX fly bought twice a week at about 5 DTE

*Source: the same public channel as item 19, its live final-hour shows of 2026-10-15 to 10-22 and
earlier teaching videos (transcripts kept in session scratch only). The host shows about five live
trades and a "100% hit rate", with no ledger and no backtest. The user approved the test, and a read
of the holdout whatever the design shows, on 2026-10-27. Declared here before any of it is fetched or
run.*

- **Question:** does buying the host's one out-of-the-money fly on the side his moving average
  points to, twice a week at about 5 DTE, earn after costs?
- **Where the edge would live:** a **signal** carried by **premium**. The claim is that a fly a
  little out of the money on the trend side, a few days out, is cheap for how often a trending
  market reaches it. If the trend rule carries nothing, the same fly on the other side does as well.
- **Look-alikes:** `cherrypick hypotheses --similar` finds no rejected row with this setup, side,
  structure and window. The nearest closed evidence: item 5 (an EMA trend gate on PMCC, failed),
  item 4 (trend against reversion on 0DTE spreads, failed), item 19 (this host's overnight fly
  pair, failed in design and holdout) and flies' 0DTE record (retired 2026-10-19). None held one
  fly for several days.
- **Rival explanations, each with its check:**
  - *Drift:* in a rising market a call fly pays more often, trend rule or not. **Check:** the same
    rule's fly on the other side is priced and scored at every entry and reported beside it, by
    side. A trend rule that only matches its opposite has no signal.
  - *A calm span:* **Check:** both time-halves of the design window must pass; results by width
    band.
  - *The exit carries it:* **Check:** three exit arms, Holm-adjusted together, one of them simply
    held to expiry.
  - *Overlap:* a Monday trade and the Thursday trade overlap by a day and share a move. **Check:**
    entries are reported by weekday, and each week (Monday plus the Thursday after it) is also
    tested as one observation beside the per-entry test.
  - *Fills:* **Check:** the verdict is at the working price; mid and mid + $0.05 a fly beside it.
- **The structure (his stated rules, with each gap filled by a declared mechanical stand-in):**
  - SPX weekly options (SPXW). Entries on **Mondays**, expiring that **Friday**, and on
    **Thursdays**, expiring the next **Tuesday**. A holiday expiry moves to the listed trading day
    before it; an entry day that is a holiday is skipped. His replacement entry after an early close
    is not in the test: it adds trades only after a winner, which mixes the exit into the count.
  - Entry at **15:45 ET** on D, from D's 15:45 one-minute quote (his entries are in his 3 PM show;
    he states no minute).
  - **Direction:** a sine-weighted moving average, length 14, of SPX on four-hour bars of the
    regular session (09:30-13:30 and 13:30-16:00, each closing at its last spot print in
    `SPX-60s.db`'s spot history). At entry the second bar is still open and closes at the 15:45
    spot, as a live chart shows it. The average above its value one bar earlier means a **call
    fly**; otherwise a **put fly**. The weight of the i-th of the 14 bars is `sin(i·π/15)`.
  - **Width** `w` by D−1's VIX close, his table at our declared point in each band: **25** below
    17, **30** from 17 to 24.5, **40** from 24.5 to 32, **50** above 32.
  - One symmetric fly, long 1 / short 2 / long 1, wings `w` from the body. The body is the strike
    **nearest spot, on the trend side, whose fly costs at most 10% of `w`** at the working price,
    walking out one listed strike at a time (his cap is 10%; his heat-map choice inside 5-10% cannot
    be replayed). All four strikes two-sided. No such body: the entry is skipped and counted.
  - No stop, no roll, no adjustment. A fly not sold settles at X's official close (intrinsic).
- **Three exit arms**, Holm-adjusted together:
  - **A, hold:** settle at X's close.
  - **B, take profit at 3× the debit:** on the five-minute marks from 09:35 on each session after D,
    sell at the first mark worth at least three times the fly's debit. Otherwise it settles. (His
    "300-400%" is loose; 3× the debit is the declared point.)
  - **C, two sessions in:** sell at the 15:45 mark of the second trading session after D (Wednesday
    for a Monday entry, Monday for a Thursday's), his "usually two or three days in". A missing 15:45
    mark uses that session's last mark before it; none at all settles, counted.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`), as item 19: $1.00 a contract
  to open, exchange and regulatory fees on every leg, no commission to close, $5 per in-the-money
  settlement symbol.
- **Measured:** each entry's net in dollars at one contract, and as a share of its debit.
- **Window and sample:**
  - **Design:** 2022-05-16 to 2024-12-31, about 270 entries (the first once 14 four-hour bars
    exist). Read for the verdict.
  - **Holdout:** 2025-01-01 to 2026-10-23, about 180 entries, with the same rules unchanged. At the
    user's request it is **run straight after the design whatever the design shows**. It counts
    toward a pass only after a design pass; after a design fail it is reported as exploratory and
    cannot overturn the fail.
  - Fewer than 100 entries in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean net per entry above zero with a one-sided t above 2, one entry one observation;
  - Holm across the three arms;
  - each time-half of the design window positive;
  - still positive at **1.5× costs**;
  - the week-as-one-observation t above 2 as well;
  - then the holdout, with mean net above zero and a one-sided t above 2.
- **Minimum detectable effect (B12):** from the design window's own spread of entry nets, recorded in
  the local result. No comparable result exists to plan it from.
- **Declared limits (B11):**
  - a fly open at X's close settles at the SPX close in `SPX-60s.db`'s `daily_closes`, the vendor's
    official close from 2024-05-13 and its last underlying print before; the two are reported apart;
  - the path is fetched about 400 points either side of each session's spot; a leg outside it has no
    mark that session, so arm B cannot sell then, and arm C falls back as above;
  - entries skipped for missing quotes, bars or an unaffordable body are counted, by reason;
  - the VIX band uses D−1's close, and the moving average only spot printed by 15:45 on D.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - neighbours: the body at 5% and 7.5% of `w`; entry at 15:40 and 15:50; widths one band narrower
    and wider; arm B at 2× and 4×;
  - costs at 1.5× and 2×; the bootstrapped drawdown and losing streak; the largest size inside a
    declared 10% of the account, passed at run time.
- **Data:** `packages/backtest/scripts/fetch_spx_convex_stack.py` writes `SPX-convex-stack.db`, declared in
  `stores.STORES`: each entry's 15:40-15:50 chain at one minute, and that expiry on every session to
  expiry at five minutes. The study reads only it, `SPX-60s.db`'s spot history and daily closes, and
  Cboe's VIX history. Results go under the backtest data directory only; this plan records the
  verdict.
- **Decides:**
  - **A pass:** a proposal for a paper arm beside the suite's loops, with the robustness report.
  - **A fail or no verdict:** closes this structure as specified.
- **Holdout, run straight after as declared; exploratory, not a verdict.** After a design fail it
  cannot overturn the fail. With the rules unchanged, all three arms fail every check there too,
  and the trend side again does no better than the opposite side. The holdout is now spent for this
  specification. Local result: `.../item20/study-2025-01-01-2026-10-23.json`.
- **Not tested here:** his 2025 "convexity stack" (both sides at 25-50 cents, 2-5 DTE, around
  events) and his "Sigma Drift" (5-10 DTE), which have no mechanical rules in the transcripts.

### 21. Legged SPX flies with a resting entry limit, with and without the range-high refusal

*Source: the user, 2026-10-27, after a screenshot of a trader legging XSP 0DTE flies: "Fills and
staying away from the edges of the range." Flies were retired on 2026-10-19 on stranded verticals;
the four-year design replay found completion rate a symptom and the price paid the lever, and tried
entry-credit filters but never a better entry price with fill realism. Declared here before any of
it is run.*

- **Question:** do flies' legged 0DTE SPX flies earn after costs if each entry rests above mid and
  fills only when the market comes to it, alone or with the `range-high` refusal?
- **Where the edge would live:** **execution**. A credit vertical sold richer than control's
  modelled fill starts each position with more credit to fund completion and to cushion a strand.
  Against it, a resting credit order fills when spot moves against completion: live's entries at mid
  − 0.05 filled 43 of 50, and the misses were the ones already working. The rule carries that
  adverse selection instead of assuming it away.
- **Look-alikes:** `cherrypick hypotheses --similar` finds no rejected row with this setup, side,
  structure and window. The nearest closed evidence is flies' own: the 2026-10-17 provisional design
  run (control lost every year, no entry feature or range position separated strands), the
  entry-credit filters and completion-limit sweeps the same day (none positive in either half), and
  the 10-09 and 10-14 range gate reviews (both-ends gates hurt; only the narrow-range high was a
  lead, the `range-high` arm, never read).
- **Rival explanations, each with its check:**
  - *Fewer trades, not better ones:* a limit that rarely fills only trades less. **Check:** the
    verdict is the arm's own net, not its gap to control; trades per session are reported beside it.
  - *Optimistic touch:* a mid that reaches the limit is not a fill. **Check:** the offsets run up to
    0.10 above mid, and the arm's paired difference against its base (control, or `range-high` for a
    twin) is reported.
  - *A calm span:* **Check:** both time-halves of each window must pass.
  - *The range gate alone:* **Check:** `range-high` runs as a reference beside the `-rh` twins.
  - *Fees:* **Check:** still positive at 1.5× fees.
- **The structure:** flies' `control` arm exactly (ATM centre, 5-wide, legged, 10:00-14:30 entries,
  completion at its own rule, held to settlement), changed only in how the entry fills
  (`engine.entry_limit_settings`):
  - the entry rests at the planned spread's **mid credit plus the offset**, floored to the tick;
  - it fills at that limit on the first **later** tick whose mid credit reaches it, within **120 s**
    (two vendor ticks), never on the tick it is placed;
  - unfilled, it lapses, the entry is re-planned, and no cadence slot was spent; while it rests the
    arm plans no other legged entry.
- **Six arms**, Holm-adjusted together: offsets **0.00, 0.05 and 0.10** on `control` (`limit-000`,
  `limit-005`, `limit-010`), and the same three on `range-high` (`limit-000-rh` and so on).
  `control` and `range-high` run beside them as references, never judged.
- **Costs:** flies' own model. Fees are the suite's tastytrade schedule and the settlement fee $5 per
  in-the-money strike. A limit fill concedes no slippage; completion keeps control's modelled fill.
- **Measured:** each session's summed net per arm, in dollars at one contract.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Design:** 2022-05-16 to 2025-06-30, about 780 sessions.
  - **Holdout:** 2025-07-01 to 2026-10-12, about 320 sessions. At the user's request it is **run
    straight after the design whatever the design shows**. It counts toward a pass only after a
    design pass; after a design fail it is exploratory and cannot overturn the fail.
  - **Both runs are provisional.** Flies validation needs 10 sessions of paper's book beside the
    recorder, and paper stopped at five, so flies history cannot unlock. The user chose to run it
    anyway (2026-10-27). The holdout spends once per arm through the runner's
    `unvalidated_holdout`, added for this. Results from these runs carry the vendor data's own
    unchecked error.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean net per session above zero with a one-sided t above 2, one session one observation;
  - Holm across the six limit arms;
  - each time-half of the window positive;
  - still positive at **1.5× fees**;
  - then the holdout, with mean net above zero and a one-sided t above 2.
- **Declared limits (B11):** 60 s ticks see one sample where paper saw four (the cadence cost is
  measured in `validate`, not here); a fill is judged on mid, never on a print; a resting order
  left at the session's end opens nothing.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/flies_entry_limit_item21.py` builds a scratch flies config from the
  machine's (the six arms added) and runs `cherrypick.backtest.runner` over each window. Results go
  under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal to revive flies in paper with the passing arm, with the robustness report.
  - **A fail or no verdict:** legged 0DTE flies stay retired; entry price and the range gate are
    closed as levers.
- **Holdout, run straight after as declared; exploratory, not a verdict.** After a design fail it
  cannot overturn the fail. With the rules unchanged, all six arms fail every check there too, in
  the same order: mid worst, 0.10 level with its base. The holdout is now spent for this
  specification. Local result: `.../item21/study-holdout-2025-07-01-2026-10-12.json`.

### 22. The overnight condor: a 1DTE SPX iron condor sold at the close, bought back the next morning

*Source: the suite's own evidence and a published anomaly. Item 19 bought far 1DTE wings across the
night from the same store and lost in both windows and both arms: the long side of the overnight
premium failed after costs. Jones and Shemesh ("Option Mispricing around Nontrading Periods",
Journal of Finance, 2018) report that options are priced on calendar time while variance over a
market closure is lower than over the same hours of trading, so writing options across nights, and
weekends above all, earns excess returns. The user approved the test, and a read of the holdout
whatever the design shows, on 2026-10-27. Declared here before any of it is run. No new fetch.*

- **Question:** does selling a 1DTE SPX iron condor in the last minutes of a session and buying it
  back at the next open earn after costs?
- **Where the edge would live:** the **premium**, in one specific place: the overnight share of a
  1DTE option's time value, priced as if the closure traded. Not a signal.
- **Look-alikes:** `cherrypick hypotheses --similar` finds no rejected row with this setup, side,
  structure and window. The nearest closed evidence is item 19 (the same night, the same store, the
  other side of the trade), item 9 (a 0DTE afternoon condor held to settlement, failed), item 2 (0DTE
  entry times) and MEIC's condors, all intraday. None sold across the closure.
- **Rival explanations, each with its check:**
  - *Drift:* the put side wins because the market rose overnight. **Check:** the call and put
    verticals are priced and reported apart; a result the call side cannot share is drift.
  - *A calm span:* **Check:** both time-halves of the design window must pass; results by VIX band
    (D−1's close) are reported.
  - *The tail:* a few gaps decide it. **Check:** the five worst sessions are reported with the
    verdict, and the bootstrapped drawdown beside a pass; the holdout holds 2025's April gaps.
  - *Fills:* 1DTE out-of-the-money SPX quotes are several ticks wide at the close. **Check:** the
    verdict is at the working price; mid and mid − $0.05 a structure are reported beside it.
  - *Fees:* four legs opened for an eighteen-hour hold. **Check:** still positive at 1.5× costs.
  - *The mechanism's own prediction:* if the closure is the premium's source, the weekend should pay
    at least the weeknight. **Check:** nets by closure kind (one night; a weekend or holiday) are
    reported. This is a description beside the verdict, never a filter.
- **The structure (declared by us, nothing tuned):**
  - SPX weekly options (SPXW) expiring the next trading day E; a Friday's E is the Monday.
  - Entry at **15:50 ET** on session D, from D's 15:50 one-minute quote.
  - Short call: the call above spot whose delta is nearest **+0.10**; short put: the put below spot
    whose delta is nearest **−0.10**, each by the vendor's delta at that quote. Each wing **25**
    points further out. One contract a side. All four legs must be quoted two-sided; a session
    missing a side is skipped and counted.
  - No stop, no adjustment.
- **Two exit arms**, Holm-adjusted together:
  - **A, buy back at the open:** the whole condor at E's **09:35** five-minute mark, the first mark
    to 09:50 when 09:35 has no quote for a leg; none by 09:50 settles. The mechanism's own arm.
  - **B, settle:** hold to E's official close. Whether the day adds to the night or takes from it.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`), as item 19: $1.00 a contract
  to open, exchange and regulatory fees on every leg, no commission to close, $5 per in-the-money
  settlement symbol.
- **Measured:** the condor's net per session in dollars at one contract a side, and as a share of
  its credit.
- **Window and sample:**
  - **Design:** 2022-05-16 to 2024-12-31, about 660 sessions. Read for the verdict.
  - **Holdout:** 2025-01-01 to 2026-10-23, about 450 sessions, the same rules unchanged. At the
    user's request it is **run straight after the design whatever the design shows**. It counts
    toward a pass only after a design pass; after a design fail it is exploratory and cannot
    overturn the fail.
  - Fewer than 100 entered sessions in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean net per session above zero with a one-sided t above 2, one session one observation;
  - Holm across the two arms;
  - each time-half of the design window positive;
  - still positive at **1.5× costs**;
  - then the holdout, with mean net above zero and a one-sided t above 2.
- **Minimum detectable effect (B12):** from the design window's own spread of session nets, recorded
  in the local result before the holdout is read. Item 19's session nets are the nearest comparable
  spread but are a long structure's; they are not used to plan this one.
- **Declared limits (B11):**
  - a condor settling at E's close uses the SPX close in `SPX-60s.db`'s `daily_closes`, the vendor's
    official close from 2024-05-13 and its last underlying print before; the two are reported apart;
  - the store's deltas are the vendor's; a strike without one is not a short candidate;
  - sessions skipped for missing quotes or a missing side are counted, by reason;
  - the VIX band uses D−1's close, known at entry; nothing reflects only today's state.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - neighbours: shorts at 0.05 and 0.15 delta; wings 15 and 50; entry at 15:45 and 15:55; the
    buy-back at 09:45 and 10:30;
  - costs at 1.5× and 2×; the bootstrapped drawdown and losing streak; the largest size inside a
    declared 10% of the account, passed at run time.
- **Data:** no new store. `packages/backtest/scripts/overnight_condor_item22.py` reads `SPX-time-warp.db` (item 19's
  store, which holds every session's 15:45-15:55 next-expiry chain and that expiry's next session at
  five minutes), `SPX-60s.db`'s daily closes and Cboe's VIX history. Results go under the backtest
  data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal for a paper arm beside the suite's loops, with the robustness report. On
    an IRA or cash account only defined risk is allowed, so the defined-risk condor is the only
    version worth proposing.
  - **A fail or no verdict:** closes the overnight 1DTE short as specified; with item 19 that closes
    both sides of the 1DTE overnight premium.
- **Holdout, run straight after as declared; exploratory, not a verdict.** After a design fail it
  cannot overturn the fail. With the rules unchanged the buy-back arm fails every check there too.
  The settled arm's mean is positive in the holdout but far from the t bar, and its closure split is
  the design window's reversed. The holdout is now spent for this specification. Local result:
  `.../item22/study-2025-01-01-2026-10-23.json`.
- **What this closes:** with item 19, both sides of the 1DTE overnight premium on SPX as specified.
  Idea B of the 2026-10-27 review (the same condor on RUT and NDX) is not fetched.

### 23. The short delta of MEIC's live rule: 12, 20, 25 and 30 against 16

*Source: the user, 2026-10-28: "what does allowing pm-200 to enter at 20 delta do to the expected
value?", then "does it make sense to test a range of deltas?" and "test with no floor, ceilings?".
No run has varied the delta of the
rule live trades: every MEIC backtest keeps `pm-200` at 16, and the 2026-10-18 condor study tried
only 12 and 16, at every half hour. Item 22 is taken by the overnight condor (PR #625). Declared
here before any of it is run.*

- **Question:** does a different short delta raise the expected value per session of the rule live
  trades, `pm-200` entering once a day 14:00–14:30?
- **Where the edge would live:** **premium**. A nearer short collects more credit, so fees take a
  smaller share and the 2× stop sits further away in dollars. Against it, a nearer short is tested
  more often in the last two hours, and stopped losses already run larger than the average win.
  Which wins is the question; nothing here assumes it.
- **Look-alikes:** the 10-18 condor study (16 delta held at net-2.0 in both halves, 12 did not, at
  every half hour 12:00–14:30, outside MEIC's own code); the income studies, where selling nearer the
  money found no edge after costs. Neither tested MEIC's own engine at 14:00 above 16.
- **Rival explanations, each with its check:**
  - *A gate, not the delta:* the credit floor (15% of width) would refuse far shorts and the call
    ceiling near ones. **Check:** the judged arms carry neither; a session with no entry still counts
    at zero in the pairing, and trades per arm are reported.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5× fees.
  - *Searching a grid:* **Check:** Holm across the four arms; the grid is fixed here and not
    extended after a look.
- **The structure:**
  - `live-1400` is the registry's `pm-200` (SPX, 10 wide, per-side stop at 2× the whole credit,
    30-minute spacing) with entries 14:00–14:30, so one condor a session: the rule live trades
    through its live block, its credit floor and call-delta ceiling included.
  - `d16` is `live-1400` with **no credit floor** (`min_credit_pct_of_width` and the low-IV relief
    floor both 0) and **no call-delta entry ceiling** (all three set to 1). A condor whose credit is
    not positive, or does not cover its opening fee, is still refused: that is structure, not a gate.
  - `d12`, `d20`, `d25` and `d30` are `d16` with `short_delta_target` changed. Nothing else differs.
  - `live-1400` and `control` are references, never judged. `d16` against `live-1400` is reported:
    it is what the two gates do at 16.
- **Costs:** MEIC paper's own model: fees from `core.fees`, stops filled under the replay's fill
  model, cash settlement at the store's close.
- **Measured:** each session's summed net per arm, in dollars at one condor.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after
    the design whatever it shows (the user's choice, 2026-10-28). It counts toward a pass only after
    a design pass; after a design fail it is exploratory and cannot overturn the fail.
  - `pm-200-1400` was chosen with the holdout dates seen, so `live-1400`'s result there is not out
    of sample. The ungated arms have never run, so their paired differences there are.
  - **Both runs are provisional.** MEIC validation has not unlocked (row #16 is its verdict), and
    the user chose to run anyway. The holdout spends once per arm through the runner's
    `unvalidated_holdout`. Results carry the vendor data's own unchecked error.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per grid arm, all must hold:
  - the paired difference against `d16` (one session one observation) has a mean above zero and a
    one-sided t above 2;
  - Holm across the four arms;
  - the paired difference positive in each time-half of the window;
  - the arm's own mean net above zero, and still positive at **1.5× fees**;
  - then the holdout: the paired difference with a mean above zero and a one-sided t above 2.
- **Declared limits (B11):** 60 s ticks; strikes by the replay's delta source; a stop fills under
  the fill model, not a recorded fill. VIX bands do not move the delta: every arm sets its own.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/meic_delta_grid_item23.py` builds a scratch MEIC arm registry from
  the machine's (the six arms added) and runs `cherrypick.backtest.runner` over each window. Results
  go under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal to move `live.arm` to the passing delta at a declared boundary, after MEIC
    validation unlocks, with the kill criteria re-derived from that arm's replay. The passing arm is
    ungated, so whether the floor and ceiling come with it is part of that proposal, read from
    `d16` against `live-1400`; it is not decided by this test.
  - **A fail or no verdict:** live stays at 16 delta, and the short delta is closed as a lever for
    the 14:00 rule.

### 24. The entry slot of MEIC's live rule: 12:00 to 13:30 against 14:00

*Source: the user, 2026-10-28, after the B5 slice report on MEIC paper `control` found entry hour the
one dimension that separates (12:00 and 13:00 entries ahead of 14:00, mornings well behind; paper
figures, in-sample, a single market regime). Hypothesis 2's held-out test. Declared here before any
of it is run, and run after item 23's verdict.*

- **Question:** does one condor a session entered earlier in the afternoon earn more than the same
  condor entered at 14:00, the slot live trades?
- **Where the edge would live:** **timing**. An earlier entry collects more premium and has more
  hours to decay, and also more hours for a move to reach a short and fire a stop. Mornings carry
  the open's tail; the slot report suggests the trade-off turns around midday.
- **Look-alikes:** the 10-14 entry-time study (36 sessions: 12:30 the best single slot); the
  pm-200 provisional replay's per-slot read, which chose 14:00 (13:30 the one slot positive in every
  span); the B5 slice report. They disagree on the best afternoon slot, which is this question.
- **Rival explanations, each with its check:**
  - *A gate, not the slot:* the credit floor binds harder as credit decays through the afternoon,
    and the call ceiling differs by session period. **Check:** every arm is ungated, as item 23's.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves; each
    arm's net by year and its worst session are reported.
  - *Fees:* **Check:** the slot's own net still positive at 1.5× fees.
  - *Searching a grid:* **Check:** Holm across the four slots; the grid is fixed here.
- **The structure:**
  - Every arm is the registry's `pm-200` (SPX, 10 wide, per-side stop at 2× the whole credit,
    30-minute spacing) with no credit floor (`min_credit_pct_of_width` and the low-IV relief floor
    both 0) and no call-delta entry ceiling (all three 1), entering in one 30-minute slot, so one
    condor a session.
  - `s1400` (14:00–14:30) is the base: item 23's `d16`, or its passing arm.
  - **Judged:** `s1200`, `s1230`, `s1300`, `s1330`, each slot 30 minutes from its name.
  - **References, never judged:** `s1000` and `s1100`, for hypothesis 2's afternoon-against-morning
    read, and `control`, which the runner requires.
  - **The delta is item 23's verdict:** 16 if item 23 fails or has no verdict; the passing arm's
    delta if one passes (the strongest by paired t if several do). The run is queued only once that
    verdict is recorded, and the delta it ran at is in its result file's name.
- **Costs:** MEIC paper's own model, as item 23.
- **Measured:** each session's summed net per arm, in dollars at one condor.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Design:** 2022-05-16 to 2025-06-30. It decides.
  - **Holdout:** 2025-07-01 to 2026-10-12, **already seen for these slots.** `pm-200` entered at
    every one of them over the holdout dates, and its per-slot read there chose live's 14:00 (see
    "Provisional now" above). So the holdout run is a consistency check only: it is reported,
    and a passing slot whose paired mean there is not positive is reported as such, but it cannot
    make or overturn a verdict. Out-of-sample evidence for any slot comes from sessions after
    2026-10-12.
  - **Provisional**, as item 23: MEIC history has not unlocked.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per judged slot, all must hold in the design window:
  - the paired difference against `s1400` (one session one observation) has a mean above zero and a
    one-sided t above 2;
  - Holm across the four slots;
  - the paired difference positive in each time-half;
  - the slot's own mean net above zero, and still positive at **1.5× fees**.
- **Declared limits (B11):** 60 s ticks; one entry per slot, at the first tick that clears; strikes
  by the replay's delta source; stops under the fill model.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/meic_entry_slot_item24.py --delta D` builds a scratch MEIC arm
  registry from the machine's (seven arms added) and runs `cherrypick.backtest.runner` over each
  window. Results go under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal to move live's entry window to the passing slot at a declared boundary,
    after MEIC validation unlocks and with the kill criteria re-derived, with fresh sessions after
    2026-10-12 read before the change.
  - **A fail or no verdict:** live stays at 14:00; the afternoon slot is closed as a lever.
    Hypothesis 2's morning read is recorded either way.
- **Holdout refused on its first run (2026-10-29), re-queued.** The runner refused the window
  because `control`, which runs beside every arm and is never judged, was spent there by item 23.
  The runner now exempts `control` from the spent check; the consistency check is reported here
  when it runs, and cannot change the verdict.
- **Holdout, reported (run 2026-10-29, recorded 2026-10-30):** a consistency check only. Two
  slots lean ahead of 14:00 there and two behind, and none is far from it: no slot's paired
  difference has a t near 1. Nothing in it argues against the design's fail. The figures are in
  `~/.cherrypick/data/backtest/results/research/item24/study-holdout-2025-07-01-2026-10-12-d16.json`.

### 25. The skate put's expiry and management: 14 days against the monthly, held, halved or rolled

*Source: the user, 2026-10-28: "for skate trades, would shorter dated CSP be better to use,
assuming no earnings cross the expiry?", then "shorter dated, letting them run to expiry or
assignment vs rolling?". The skate study (packages/technicals/docs/reference.md) measured how often a band strike
skates, not what a breach costs; the screen leaves that to the licensed data. This is
that test. Declared here before any of it is fetched or run.*

- **Question:** does a cash-secured put sold at the skate band earn more on a 14-day weekly than on
  the 45-60 day monthly, and does holding it, closing it at half the credit, or rolling it when
  tested change the answer?
- **Where the edge would live:** **premium**, harvested faster. The band holds the per-cycle skate
  rate near 89% at every expiry (the 2026-10-18 study), and a shorter option earns more model theta
  a day. Against it: more cycles pay more spread and fees and meet more gaps, and a weekly's strikes
  are thinner. Earnings favour the short expiry: a 14-day cycle crosses a report far less often than
  a 45-60 day one, so it spends less time idle. Rolling would live in **management**: payoff
  shaping, not a source of edge on its own.
- **Look-alikes:** the 10-19 short-put sweep and the 10-23 confirmation (16 delta 45-60 DTE closed
  at half credit: no tested edge; 28-35 DTE worse at every delta); the 10-20 strangle management
  test (rolling the untested side failed both halves; this rolls the tested side); the skate
  study's expiry read (7-14 days best on the model price, the monthly on a tradable bid).
- **7 days was screened out before declaring.** The skate quote runs of 2026-10-20 to 10-27 (broker
  quotes in regular hours, the fixed band's put pick, entry cost alone at a quarter of the bid-ask
  plus the opening fee, a lower bound) put the median annual cost at 3.2% of capital at 7 days
  with open interest of 100 or more (two thirds of picks above 2%), 1.0% at 14 days and 0.4% on the
  monthly. No put rule measured so far has shown more than about 2% a year of edge, so a 7-day arm
  starts behind; it is not run. The 14-day arm clears that bar.
- **Rival explanations, each with its check:**
  - *Drift, not premium:* a short put is long the stock. **Check:** every arm is measured as edge,
    net minus the delta-equivalent stock position over the same days, as the 10-19 sweep.
  - *A bull year:* the 10-23 confirmation's put edge was a 2025-26 effect. **Check:** 2022 must
    agree before a pass.
  - *Costs on more cycles:* **Check:** the arm's own edge still positive with a 3/8 spread
    concession.
  - *A few names:* **Check:** the paired difference is per name, and a sign count across names is
    reported beside the mean.
  - *Searching a grid:* **Check:** Holm across the five judged arms; the grid is fixed here.
- **The structure:** six arms, one put at a time per name.
  - **Strike:** the first listed put at or below the fixed band (close − 0.75 × the 10-session
    average of the high-low range over N sessions, N the trading days to the expiry; `technicals
    skate`'s band), on the entry day's close. The by-expiry band is not run.
  - **Expiry:** `w14`, the weekly 12-16 calendar days out; `m45`, the standard monthly 45-60 days
    out. An arm with no expiry in its range that day waits.
  - **Earnings:** a stock whose report falls on or before the expiry is not entered; a report date
    that is unknown is not "clear". Funds are exempt. Dates from Dolt's `earnings_calendar`.
  - **Management**, crossed with both expiries:
    - `hold`: the educator's buy-to-close at $0.03 resting from the fill, filled on the first close
      whose ask is at or under it; otherwise held to expiry or assignment.
    - `tp50`: bought back at half the credit, as the 10-19 sweep's `tp50`.
    - `roll`: when a close is at or below the strike, the educator's net-zero roll: buy it back and
      sell the same arm's next expiry, at the highest strike at or below the old one whose bid
      covers the buyback. No such strike, a report inside the new expiry, or two rolls already made:
      no roll, and the put runs to expiry. A rolled position is one trade, its cash summed.
  - **Assignment:** settled at the expiry close's intrinsic value with the $5 settlement fee; the
    shares are not kept. The wheel's calls are not part of this test.
  - **Base:** `m45-tp50`, the short-put list's rule at the band strike. **Judged:** `w14-hold`,
    `w14-tp50`, `w14-roll`, `m45-hold`, `m45-roll`.
- **Costs:** fills at mid conceding a quarter of the bid-ask, the broker's fees from `core.fees`,
  $5 per in-the-money settlement. Early assignment is not modelled (an upper bound).
- **Measured:** per name and arm, edge as a percentage of the strike's capital a year, over the
  whole window, idle days included, so an arm that sits out earnings pays for it.
- **Names:** the 56 names of the 10-23 confirmation, all from the universe. A name is in a
  window's run only if its weeklies are listed on at least 90% of that window's weeks; a name that
  fails is dropped from every arm, so the pairing holds. **Judged:** the stocks. **References, never
  judged:** the funds (SPY, QQQ, IWM, GLD, XLE, SLV), reported per name, SPY first: if the skate
  stocks cannot beat the index put, the band adds nothing.
- **Window and sample:** the vendor's end-of-day daily paths (`eod_chains.db`), the confirmation's
  two windows.
  - **Design:** entries 2025-10-01 to 2026-10-16. It decides.
  - **Holdout:** entries in 2022, run straight after the design. It counts toward a pass only after a
    design pass, and cannot overturn a design fail.
  - The monthly arms are near the confirmation's 16-delta rule (band strikes sit near 0.15 delta),
    so `m45` is partly seen in both windows. The weekly arms are not.
  - Fewer than 30 judged names or 300 trades in an arm in a window is no verdict.
- **Pass-or-fail rule**, per judged arm, all must hold in the design window:
  - the per-name paired difference against `m45-tp50` has a mean above zero and a one-sided t above
    2, with Holm across the five arms;
  - the paired difference positive on more than half the names;
  - the arm's own median edge above zero, and still positive at a 3/8 spread concession;
  - then the holdout: the paired mean above zero and the arm's own median edge above zero.
- **Declared limits (B11):** daily closes only, so the $0.03 buy-back, half credit and the tested
  test are read once a day, and a gap through the strike inside a day is seen at the close; the
  store has no volume, so open interest of 100 cannot be checked, and a leg whose quote fails
  `core.legbars`' spread bar on the entry day is skipped; early assignment not modelled; the band is
  our reconstruction of the educator's unpublished one.
- **Name split (B9):** design and holdout cover the same names; the funds are reported apart.
- **Data:** a weekly fetch on top of the confirmation's monthly paths. A request file (each name,
  each weekly expiry in both windows, its path from 18 days before) goes through `python -m
  cherrypick.backtest fetch-chain-paths` as a research-queue row (`item25/fetch-chain-paths`), and
  the replay as a committed script after it (`item25/study`). Results go under the backtest data
  directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** the Skate tab's best-expiry pick and the wheel view's `ROLL_OR_CLOSE` suggestion
    follow the passing arm, a read-surface change, and the short-put list's rule is re-read against
    it.
  - **A fail or no verdict:** the monthly stays the skate default, the tab's per-day ranking gets a
    note that it is not a tested edge, and rolling a tested put is recorded as payoff shaping that
    did not pay.
- **Clarified 2026-10-28, while building the replay, before any fetch or run**
  (`packages/backtest/scripts/skate_expiry_item25.py`). Where the declaration was silent:
  - **The roll arm keeps the $0.03 buy-back.** The educator places it at the fill and rolls only
    when tested, so `roll` is `hold` plus the roll. A roll's new leg must pass the same spread bar.
  - **Unknown report dates.** A stock is clear only when no report falls in the span and Dolt shows
    the quarter around it: the reports either side no more than 120 days apart, or, when the next
    is not listed yet, the last one under 80 days before the expiry. Anything else is unknown, and
    not entered.
  - **Where report dates come from.** Dolt's `earnings_calendar`, under a name's old ticker too
    (META's reports before 2022-07 are under FB). Dolt lists nothing at all on 37 trading days since
    2021-06, among them 2022-01-24 to 01-28, the week big tech reported, so those days alone come
    from Nasdaq's public calendar (`fetch_earnings_times.fetch_day`). The dates are cached once by
    the script's `reports` step, and the study reads only that file. What stays unknown: COST's
    March reports, which neither lists by date, and one gap each for PEP, GS and MS.
  - **Splits.** An entry or roll whose span holds a split is not taken. The band is figured on
    split-adjusted bars as a ratio to the close and applied to the day's own close, so the strike is
    on the chain's share basis.
  - **Run ends.** Entries stop at each window's end, and positions run on to the last session the
    monthly paths reach: 2026-10-22 for the design, 2023-02-17 for the holdout. A position still
    open then is marked at its working buy-back.
  - **What is fetched.** Only the weeklies the store does not hold, each from 18 days before its
    expiry, plus the March 2023 monthly a late 2022 roll can reach. Fridays only, so `w14` enters
    Wednesday to Friday: a Monday or Tuesday is 11 or 18 days from a Friday.
  - **Weekly coverage** is the share of a window's non-monthly Fridays whose path came back
    complete.

### 26. A dip-buying share ladder on leveraged funds: buy 7% under the previous close, sell each lot 4% up

*Source: the user, 2026-10-29: members of a trading group buy SOXL shares after a 7% drop and sell
after a 4% gain, sometimes holding several tranches, by hand. Then: "I think it
is from the previous day's close. I think they hold until the 4%", "let's not limit this to just
one symbol", "could probably add TECL". **The user builds the module whatever this shows**
(2026-10-29); the verdict sets how it is sized and armed, not whether it exists. Declared here
before any of it is fetched or run.*

- **Question:** does buying a leveraged fund's shares 7% under the latest 4:00 pm close, and
  selling each lot on its own at 4% over its cost, earn more than the same exposure taken at random
  times?
- **Where the edge would live:** **signal**: short-term mean reversion after a large down move in a
  daily-reset fund. Against it: a 3x fund's own path decay, and a hold-until-up rule with no stop
  that keeps every loss open. A win rate near 100% on closed lots says nothing; the open lots carry
  the result.
- **Look-alikes:** none in this plan trades shares. The contango module (SVXY/SHV) is the nearest:
  a fund held on a rule, where the replay found the gate bought drawdown, not return.
- **Rival explanations, each with its check:**
  - *Long a bull market, not a signal:* any long rule in SOXL wins since 2023. **Check:** every arm
    is judged as edge over a random-entry control: the same number of entries a year on sessions
    drawn at random, filled at that session's open, with the same exit, cap and budget, averaged over
    200 draws.
  - *Leverage, not the trigger:* **Check:** the same rules on each fund's 1x counterpart (SOXL →
    SOXX, TECL → XLK, TQQQ → QQQ, and so on where one exists), reported beside the fund, never
    judged.
  - *A few names:* **Check:** a sign count across names beside the mean.
  - *One era:* **Check:** both time-halves of the design must agree, and the holdout holds 2020 and
    2022.
  - *Costs:* **Check:** still positive at three times the declared cost.
  - *Searching a grid:* **Check:** Holm across the ten judged arms; the grid is fixed here.
- **The structure:** one budget per name, `cap × tranche`; whole shares; no stop, no time limit.
  - **Entry trigger:** a price at or under 93% of the latest 4:00 pm close: the previous session's
    before 4:00 pm, the same session's after it (a 16:06 buy 12% under that
    day's own close is possible). The second-tranche rule is not settled (buys 11%
    apart occur), so it is an arm:
    - `once`: at most one new lot a session;
    - `chain`: a further lot at each 7% under the last lot bought, in the same session or later;
    - `steps`: lots at 7%, 14%, 21% … under the reference close, one per step reached.
  - **Exit:** each lot sells at 104% of its own cost.
  - **Cap:** at most 1, 3 or 5 lots open per name. An entry with the cap full is skipped, not
    queued.
  - **Arms:** the nine `once/chain/steps × 1/3/5`, plus `scaled`: `once`, cap 3, with the drop at
    1.5 and the gain at 0.9 times the fund's 20-session standard deviation of daily returns (about
    7% and 4% for SOXL at its long-run volatility), so a calmer fund is asked for a move of its own
    size. All ten are judged. No limit on lots is reported, not judged: its budget is not defined.
- **Fills on daily bars:** a resting buy at the trigger fills at the open if the session opens
  under it, otherwise at the trigger if the low reaches it. A resting sell fills at the open if the
  session opens over it, otherwise at the target if the high reaches it. A lot bought in a session
  is never sold in that session (the worse order where daily bars cannot tell). Lots open at a
  window's end are marked at the last close.
- **Costs:** 0.05% of the price a side, for spread, slippage and the regulatory fees on sales; the
  broker charges no commission on these shares. Checked at 0.15%.
- **Measured:** per name and arm, net as a percentage of the name's budget a year, idle days
  included; edge is that less the random-entry control's mean. Reported beside it, never judged:
  the drawdown with open lots marked to market, the longest a lot stayed open, the most capital
  tied up, buy-and-hold, and the 1x counterpart.
- **Names:** every `leveraged` (long, not inverse or volatility) fund in `technicals`'
  `leveraged_funds.json` with daily bars from 2011-01-03 and a median daily dollar volume of $20M or
  more in the broker-sourced dollar-volume file of 2026-10-29 (`scripts/fetch_dollar_volume.py`,
  the 50-session median the liquidity verdict reads). **Judged:** all of them. SOXL, TECL and TQQQ, the
  names the request named, are reported first. Single-stock funds start after 2022, so
  they fall out by rule. A fund closed before 2026 is not in the list, so the sample is survivors
  only, an upper bound.
- **Window and sample:** daily bars, the broker's first (a standing rule), Yahoo's where the broker
  has none.
  - **Which bar a session takes:** the broker's regular-hours daily candle, unless it is missing or
    its close is more than 1% from Yahoo's, then Yahoo's. Both are split-adjusted, but the broker's
    close on the session before a split is not (SOXX 2024-03-06, TQQQ 2025-11-19, XLK 2025-12-04),
    and its feed lacked 2026-10-28 when first fetched. The broker's candles start 2022-12-29, so the
    design window is Yahoo's alone and the holdout mostly the broker's.
  - **Design:** sessions 2011-01-03 to 2019-12-31. It decides.
  - **Holdout:** sessions 2020-01-02 to 2026-10-28, run straight after the design. It counts toward
    a pass only after a design pass, and cannot overturn a design fail.
  - Fewer than 8 judged names, or 300 closed lots in an arm in a window, is no verdict.
- **Pass-or-fail rule**, per judged arm, all must hold in the design window:
  - the per-name edge has a mean above zero and a one-sided t above 2, with Holm across the ten
    arms;
  - edge positive on more than half the names;
  - mean edge positive in both time-halves (2011-2015, 2016-2019);
  - mean edge still positive at the 0.15% cost;
  - then the holdout: mean edge above zero and positive on more than half the names.
- **Declared limits (B11):** daily bars are the regular session, so a drop or a rise seen only
  before 9:30 or after 4:00 is missed, and the open stands in for the pre-market. **Checked
  separately, reported, never judged:** hourly bars with extended hours for SOXL, TECL and TQQQ,
  the broker's from 2026-01 and Yahoo's from 2023-12 before that, cut to 8:00-20:00 ET
  (tastytrade's equity day is 8:15-20:00; SOXL may not trade overnight there,
  `overnight-trading-permitted` false on 2026-10-29), replayed with the same rules against the
  daily replay over the same span. Yahoo's extended-hours bars carry bad prints (SOXL's 10-29 16:00
  bar: a high of 123 and a low of 68.5 inside a 102-to-89 move), so outside 9:30-16:00 a Yahoo
  bar's high and low are clipped to 3% beyond its open and close. Also: a handful of hand-placed fills
  on a leveraged fund must come out of a replay on the broker's 5-minute bars as trades, at or inside
  each bar's range. Survivors only, as above.
- **Name split (B9):** design and holdout cover the same names.
- **Data:** fetched by a committed script (`scripts/fetch_ladder_bars.py`) into
  `~/.cherrypick/data/research/item26/`, never the repo: the broker's DXLink candles (daily,
  regular hours, for every candidate and 1x counterpart; hourly and 5-minute with extended hours
  for the three names) and Yahoo's public bars for what the broker does not reach (daily from each
  fund's start with split events; hourly from 2023-12). The replay is
  `scripts/share_ladder_item26.py`, a pure function of those files, run as research-queue rows
  (`item26/fetch-bars`, `item26/study`). Results stay under that directory; this plan records the
  verdict.
- **Decides** (the module is built either way, by the user's choice):
  - **A pass:** the paper module's default arm follows the passing arm, and the live pilot's sizing
    is proposed from its drawdown and longest open lot.
  - **A fail or no verdict:** the module is still built, paper first. Its console tab says the rule
    is not a tested edge. The live pilot's sizing is proposed from the measured drawdown alone, and
    the user decides whether to arm it.
- **Clarified 2026-10-29, while building the replay, before the full run**
  (`scripts/share_ladder_item26.py`; one trial on SOXL alone, from a scratch store, to time it).
  Where the declaration was silent:
  - **A lot is $10,000** in whole shares, so a name's budget is $10,000 times its cap.
  - **`chain` with lots open** steps only from the last lot bought; a new session's 7% under the
    previous close does not open a lot while one is held. With none held, it starts from the
    previous close again.
  - **A slot sold in a session frees the next session**, and a cap that is full skips the entry.
    Daily bars cannot tell which came first, so the replay takes the worse order.
  - **The halves are their own runs**, each starting with no lots; so is the cost check, on the
    design window.
  - **The control's draws** are sessions with a previous close in the window (for `scaled`, with
    20 returns behind them), one lot at most a session, as many as the arm opened. A draw whose cap
    is full is skipped, as the arm's would be.
  - **The 1x counterpart** runs every arm's rules and is reported as its own % a year, without a
    control.
  - **Run** as a research-queue row (`item26/study`) after the fetch; about 5 minutes a name.
- **Clarified 2026-10-29, before the full run: one fund per bet.** Two funds on the same index at
  the same leverage move as one (UPRO and SPXL, 3x the S&P 500; TNA and URTY, 3x the Russell
  2000; MIDU and UMDD, 3x mid-caps), so counting both would inflate the name count behind the t
  and the sign count. The judged names keep one fund per 1x counterpart and leverage
  (`fetch_ladder_bars.LEVERAGE`), the one with the larger median dollar volume; the dropped funds
  are listed in the result. A different leverage on the same index (SSO beside SPXL, QLD beside
  TQQQ) stays a separate name. The user asked about UPRO and SPXL, which raised it; nothing had
  run. This applies to item 27 too, which reads item 26's names.

### 27. Getting the share ladder out of multi-year holds: averaging down, a decaying target, a time stop, a trend check, a confirmation

*Source: the user, 2026-10-29: "I would like you to speculate on ways to avoid having to hold for
such a long period", then "yes" to declaring the likeliest. Declared before item 26's verdict.
**Seen before declaring:** item 26's timing trial on SOXL alone (scratch store) and its per-lot
slices. Every lot held over a year was bought early in a long semis fall (2011, 2022, 2024), and
lots bought on a 15%+ drop or a gap-down open made the least, with intervals spanning zero. Those
cells motivated `confirm`; they are in-sample and one name.*

- **Question:** does a change to how the ladder adds or exits lots shorten its longest holds
  without costing more than 2 points a year of return?
- **Where the edge would live:** **management**, payoff shaping, not a new source of edge. Long
  holds come from lots bought early in a long fall, and a 3x fund needs a larger rebound than its
  index to get back to cost. Each arm attacks one of those: buying less early in a fall, or needing
  less of a rebound to exit.
- **Look-alikes:** the 10-20 strangle management test (stops failed both halves); the pmcc roll
  policy (lost to holding); the 10-19 covered-call study.
- **Base, fixed now:** item 26's `once-3`, the arm nearest hand-placed practice. It is the base
  whatever item 26 finds, so its verdict cannot steer the comparison.
- **The arms**, each `once-3` with one change, unless stated:
  - `avg-5`: averaging down. The first lot as `once`; while a position is open, a further lot at
    each 7% under the last lot bought, up to 5 lots; all of the position sells together at 104% of
    its average cost. Its budget is 5 lots.
  - `decay`: each lot's target is 104% of cost for its first 30 calendar days, its cost plus the
    round-trip cost (breakeven) from day 31, and 95% of cost from day 121.
  - `avg-5-decay`: `avg-5`, with the blended target decaying on the same schedule from the
    position's first lot.
  - `time-120`: a lot still open 120 calendar days after its purchase sells at the next session's
    open. A bound on `decay`, not a proposal.
  - `trend`: no new lot while the 1x counterpart's previous close is under its 200-session
    average. Run only on names with a counterpart.
  - `confirm`: a session reaching the 7% trigger arms a signal; the lot is bought at the open of
    the session after the first one that closes up, within 5 sessions, or the signal lapses.
- **Measured**, per name and arm, in each window: the longest hold in days and the 90th
  percentile; capital-days tied up per budget; the share of sessions with the cap full; the
  drawdown with open lots marked to market; % of budget a year; lots opened and closed. Each
  against `once-3` on the same name, as paired differences.
- **Rival explanations, each with its check:**
  - *Shorter holds by selling losers:* that is how `decay` and `time-120` work. **Check:** the
    return condition below; realised losses are reported.
  - *Fewer lots, not better ones* (`trend`, `confirm`): **Check:** lots opened reported beside
    every figure.
  - *More capital at risk* (`avg-5`): **Check:** drawdown as % of its own larger budget, and peak
    capital committed, reported.
  - *One era:* **Check:** both design halves must agree.
  - *Searching a grid:* **Check:** Holm across the six arms; the schedule (30/120 days, 95%,
    5 lots) is fixed here.
- **Pass-or-fail rule**, per arm, all must hold in the design window:
  - the per-name log ratio of the longest hold to `once-3`'s has a mean below zero with a one-sided
    t under −2, Holm across the six arms, and is below zero on more than half the names;
  - it is below zero in both halves (2011-2015, 2016-2019);
  - the per-name paired difference in % a year has a mean no lower than −2 points, at 0.05% and at
    0.15% a side;
  - the mean paired difference in drawdown is no worse than zero;
  - then the holdout: the mean log ratio of the longest hold below zero and the return condition
    holding.
- **Names, windows, costs, fills:** item 26's judged names, windows, costs and daily-bar fill
  rules. An exit at the open (`time-120`, a `decay` step reached by a gap) fills at the open.
  Fewer than 8 names, or 300 closed lots in the arm or the base, in a window is no verdict.
- **Declared limits (B11):** daily bars only; `avg-5` takes on more exposure at the bottom of a
  fall, and a fund that never recovers takes all of it; the decay schedule is one guess, not a
  search.
- **Data:** item 26's `bars.db`; nothing new is fetched. A script importing item 26's replay
  (`scripts/share_ladder_item27.py`), run as `item27/study` after `item26/study`.
- **Not in this test, with why** (kept for a later item if this one does not solve it):
  - *Exit when the 1x fund is up X% since the lot's entry,* sidestepping the 3x fund's decay. Not
    yet: it changes what the ladder sells for. It is a different rule, not a management of this
    one, and needs its own declaration.
  - *Spread across funds that do not fall together* (semis, gold miners, energy, bonds). Not yet:
    it does not shorten a hold, only how much of the budget one stuck group freezes, and the
    planned correlated-group cap already covers part of it. Best tested as a portfolio item once
    the module's caps are set.
  - *Selling calls against stuck lots* to lower their break-even. Not yet: a contract needs 100
    shares, beyond a small lot size (about $1,000), and the 10-19 covered-call study
    found the overlay lost against holding on most names.
- **Decides:**
  - **A pass:** the passing arm with the shortest longest hold becomes the `ladder` module's
    default, paper first, and the live pilot's caps are proposed from its drawdown and longest
    hold.
  - **A fail or no verdict:** the module keeps item 26's rule. Its console tab shows each open
    lot's age and the capital it holds. A management rule chosen by hand is labelled untested.
- **Clarified 2026-10-29, while building the replay, before the full run**
  (`scripts/share_ladder_item27.py`; one trial on SOXL, TECL and TQQQ from a scratch store).
  Where the declaration was silent:
  - **The base is item 26's own `once-3`.** A test holds this script's base to item 26's replay,
    lot for lot.
  - **`confirm`'s five sessions start with the trigger session.** A signal is not re-armed while
    one is open or a buy is scheduled.
  - **`trend` takes no lot until the counterpart has 200 sessions** of closes behind the session.
  - **`avg-5`'s exit** is read on the position held at the session's start, and a session that
    sells the position opens no new one. Its "losses realised" count lots sold under their own
    cost inside a position sold whole at a gain, so they are reported, not read as losing trades.
  - **No random-entry control:** every arm is paired against the base, as declared.

### 28. The share ladder before 2011 and on single stocks: daily-reset funds rebuilt from their 1x history

*Source: the user, 2026-10-29, asking which other symbols fit the ladder, then "yes" to rebuilding
the funds' history. Item 26 starts in 2011, so it never sees 2000-02 or 2008, the falls that test
"hold until +4%" hardest, and its history rule leaves out every single-stock fund (all listed
2022 or later). Declared before item 26's or 27's verdict; only their trials (SOXL, TECL, TQQQ,
2011 on) have been seen.*

- **Question:** do item 26's arms keep their edge over random entries, and what do their holds and
  drawdowns look like, on leveraged funds rebuilt from their 1x history back to 1999, through
  2000-02 and 2008? And on single-stock 2x funds rebuilt from their stocks?
- **Where the edge would live:** item 26's: **signal**, mean reversion after a large fall. This
  item adds no new arm. It is a further holdout, with the two worst falls in the data, and a risk
  read for setting caps.
- **The rebuilt fund.** Each session, the fund's return is the leverage times the 1x fund's
  close-to-close total return (Yahoo's adjusted close, so dividends are in), less the fund's
  expense ratio and the leverage less one times the 3-month Treasury bill rate, each a year over
  252 sessions. The open, high and low are the previous rebuilt close moved by the leverage times
  the 1x fund's own move from its previous close, which is exact for a fund that resets daily and
  trades with its index. The 3-month rate is Treasury's daily par yield curve (the source
  `scripts/fetch_market_files.py` already reads), back to 1999. Expense ratio: 0.95% a year,
  every rebuilt fund.
- **Validation first, per name.** Over the years the real fund and the rebuilt one overlap, daily
  returns must correlate at 0.99 or more and the annual returns must differ by 3 points or less
  on average. A name that fails is reported and not used.
- **Names.**
  - **Funds:** item 26's judged names with a 1x counterpart in `fetch_ladder_bars.COUNTERPART`,
    each rebuilt from its counterpart's first bar at the fund's leverage today
    (`fetch_ladder_bars.LEVERAGE`). Item 26 already keeps one fund per counterpart and leverage, so
    no two rebuilt series are the same (UPRO and SPXL would both be 3x SPY). A fund whose leverage
    changed (ERX and NUGT went from 3x to 2x in 2020) is validated only on sessions since the
    change.
  - **Single stocks, reported apart and never pooled with the funds:** every single-stock long 2x
    fund in `leveraged_funds.json` at $20M or more of median dollar volume on the broker file of
    2026-10-29, rebuilt from its stock. One stock counts once, however many funds track it (the
    most traded fund is the one validated).
    Validated over the fund's own short life.
- **Windows:**
  - **Pre-2011 holdout:** sessions from the rebuilt series' first (1999 at the earliest, once 20
    sessions of history stand behind it) to 2010-12-31.
  - **Stress reads, reported:** 2000-03-01 to 2002-12-31 and 2007-10-01 to 2009-12-31.
  - **Single stocks:** from 2000-01-03, or the stock's listing, to 2026-10-28.
- **Measured:** item 26's measures per name and arm (edge over the random-entry control, % a year,
  longest hold, drawdown with open lots marked, lots never closed by the window's end), plus item
  27's longest hold and capital share for its arms, on the same rebuilt bars.
- **Rival explanations, each with its check:**
  - *The rebuild flatters the fund:* the validation above, and a rebuilt series that closes a
    window richer than the real fund is reported as such.
  - *Survivors only:* rebuilding from the 1x fund removes the closure problem for the index funds;
    the single stocks are today's survivors, said so in the report.
  - *One era:* the two stress windows are read apart.
- **Pass-or-fail rule**, only for an item 26 arm that passed item 26: in the pre-2011 holdout, the
  mean edge across the funds is above zero and positive on more than half of them. An arm that
  failed item 26 is only reported here. Fewer than 8 funds or 300 closed lots is no verdict.
- **Declared limits (B11):** the rebuild has no tracking error beyond fees and financing, no swap
  spread and no intraday rebalancing effects; daily bars only; 0.95% is one fee for every fund.
- **Data:** daily bars and adjusted closes for the 1x funds and stocks (the broker's where it
  reaches, Yahoo's before), and Treasury's yearly yield-curve files, fetched by script into
  `~/.cherrypick/data/research/item28/`. A replay importing item 26's and 27's
  (`scripts/share_ladder_item28.py`), run as `item28/fetch` and `item28/study`.
- **Decides:**
  - **A pass:** the arm stays the module's default, and the module's caps and default names are
    proposed from the worst pre-2011 drawdown and longest hold.
  - **A fail:** item 26's pass is recorded as a post-2011 effect. The module's console tab says so,
    and the live pilot is sized from the pre-2011 drawdown.
  - **Either way:** a name whose rebuilt history holds a lot open over 5 years, or a drawdown over
    90% of its budget, is left off the module's default list, kept only by the user's choice.
    Single stocks join the default list only if they meet that and their edge is above zero across
    the whole span.

### 29. The share ladder in options: a call debit spread, a put credit spread or a ZEBRA in place of the share lot

*Source: the user, 2026-10-29 and 30. They asked "Is there a way to create a trade like this with
options?", then added the ZEBRA and asked for its expiry to be tested as a grid. Declared after items
26 to 28 reported (item 26 failed). The only options data seen is the broker quote probe of
2026-10-30, one snapshot on a day SOXL fell 22%. Strikes were $5 apart near the money, and a round
trip at the natural cost a sixth to a half of a spread's best case.*

- **Question:** on the ladder's trigger days, does an option structure in place of the share lot
  make more per trade than a share lot of the same delta, after the options' wider costs?
- **Where the edge would live:** not in a signal; item 26 found none. In **execution and
  structure**: whether the options' defined loss and convexity, or the put spread's premium, pay
  for their costs over the lot's life. The quote probe says costs are the hurdle.
- **Names:** SOXL and TQQQ, the ladder's names with weekly options that trade. TECL's options are
  thin.
- **The entry:** a session whose low reaches 93% of the previous close (item 26's `once` trigger).
  Daily chains cannot see the intraday trigger price, so the structure enters at that session's
  close, from the vendor's end-of-day quotes, and the share lot it is paired with enters at the same
  close. One open position per name and arm; a trigger while one is open is skipped and counted.
- **The target:** the first later close at or above 104% of the entry close, as the share lot's.
- **Tenors** (the expiry chosen at entry):
  - **7-day:** the first expiry 5 or more calendar days out.
  - **21-day:** the first expiry 18 or more days out.
  - **60-90-day:** the expiry in 60 to 90 days nearest 75.
- **Structures,** one set each, strikes from the entry close S:
  - **Call debit spread:** long the call nearest S; short the first strike at or above 1.04 x S.
  - **Put credit spread:** short the put nearest S; long the first strike at or below 0.96 x S.
  - **ZEBRA:** long 2 calls at the strike whose delta is nearest 0.70; short 1 call nearest S.
    Delta is Black-Scholes from the leg's mid, the 3-month bill rate and no dividend.
- **When the target is not reached by expiry** (for the 60-90-day tenor, by 21 days left):
  - **close:** the structure is closed at that session's quotes;
  - **roll:** closed and opened again at the same tenor from that session's close, the target
    staying 104% of the first entry close, until it is reached or the window ends;
  - **exercise** (ZEBRA only, reported): the long calls become 200 shares at their strike, the
    short is closed, and the shares are held to the target as a share lot.
- **Judged arms:** 3 structures x 3 tenors x {close, roll}, 18 in all, Holm across them.
- **Measured,** per trade: the structure's net in dollars less the net of a share lot of the same
  entry delta (whole shares), entered and exited at the same closes, per share of that delta.
  Reported beside it: the structure's net as a share of its capital at risk (the debit, or the width
  less the credit), the share lot's on its cost, the hold, and the worst trade.
- **Costs:** fills at the natural, buying at the ask and selling at the bid, as the working price;
  mid reported. The suite's tastytrade schedule (`cherrypick.core.fees`): $1.00 a contract to
  open, exchange and regulatory fees on every leg, no commission to close. An exercise is charged
  as the broker's. The share lot pays item 26's 0.05% a side.
- **Windows:**
  - **Design:** the 7- and 21-day tenors 2022-01-03 to 2024-12-31 (SOXL lists an expiry every week
    from 2022; TQQQ's weeklies reach 2015 but are not used, so both names share one window); the
    60-90-day tenor 2016-05-02 to 2024-12-31 (the subscription serves both names' chains from 2016;
    2013 needs a higher tier).
  - **Holdout:** 2025-01-02 to 2026-10-28, every tenor, counting only after a design pass.
  - Fewer than 30 closed trades in an arm in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - in the design window, the mean paired difference above zero with a one-sided t above 2, one
    trade one observation, and Holm across the 18;
  - positive in each time-half of the design window, and on each name;
  - still positive with fees at 1.5x and fills at the natural plus $0.05 a leg;
  - then the holdout's mean paired difference above zero.
- **Rival explanations, each with its check:**
  - *Leverage, not the structure:* every trade is paired against shares of the same entry delta.
  - *A bull market:* the structure and its share lot buy on the same days, so the market's drift is
    in both.
  - *Costs read too kindly:* the verdict is at the natural; mid is reported only.
  - *One volatility regime:* the design holds 2022's fall, and both time-halves must agree.
  - *One name:* positive on each of the two.
- **Minimum detectable effect (B12):** from the design window's own spread of paired differences,
  recorded in the local result before the holdout is read.
- **Declared limits (B11):** end-of-day quotes only, so the entry is at the close, not at the
  trigger level, and an intraday target is read on closes. Black-Scholes deltas, not the vendor's.
  Early assignment of a short leg is not modelled. The 7- and 21-day tenors have no history before
  2022.
- **Settled with the replay, before the history was fetched (2026-10-30):**
  - Strikes are read against the day's raw close (the technicals history's bars). The trigger and
    the target read split-adjusted ratios.
  - A split ex-date inside a trade ends it at the session before, at that session's quotes, because
    an adjusted contract's strikes and deliverable change. TQQQ split five times in the windows.
  - A leg with no two-sided quote on an exit session is marked at its last earlier quote in the
    trade. On its expiry session, it is marked at intrinsic value with the settlement fee. Both are
    counted.
  - A roll that cannot be opened ends the trade where the last set closed.
  - The reported ZEBRA exercise applies only when the long calls are in the money.
  - The stress takes the options' fees and fills only. The share lot keeps its 0.05% a side.
- **Data:** ThetaData Options Standard end-of-day chains for SOXL and TQQQ, fetched by a research-queue
  `fetch-chains` row into the backtest store, beside item 26's `bars.db` and item 28's Treasury files.
  The replay is `packages/backtest/scripts/share_ladder_item29.py`, run as `item29/plan`, `item29/fetch-chains` and
  `item29/study`. The results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item29/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the passing structure becomes an option in the `ladder` module beside the share lot,
    paper first, its legs placed in regular hours only.
  - **A fail or no verdict:** the module trades shares only, and the option versions are closed as
    specified.

### 30. GEX walls on the monthly expiry: does price stop short of them over the next two weeks?

*Source: the user, 2026-10-30. The console review dropped a view of the user's short strikes against
the GEX walls (#703), because the module's walls are the 0DTE SPX/XSP expiry's and the user's shorts
are 20-60 day single names and ETFs. The user asked how the walls could be tested for those trades,
and for a non-index name without daily expiries beside the index. **A retest, said out loud:** item
12 closed the 0DTE barrier read (failed, 2026-10-19, re-run 10-25). This is a different expiry and
horizon: walls from the monthly a 20-60 day trade sells, read over 5 to 20 sessions.*

- **Question:** does price reach a wall built from the monthly expiry less often over the next 10
  sessions than it reaches any level the same distance away?
- **Where the edge would live:** a **flow effect**, dealer hedging of the monthly's open interest. If
  it exists, a short strike beyond a wall is breached less often than its delta says, which is premium
  the delta does not price. Test A asks only whether the barrier exists. Test B, whether a short
  strike behind a wall earns more after costs than one at the same delta, is declared after Test A
  passes and before any of its outcomes are read. A Test A fail closes both.
- **Names:** SPY, the index, whose daily chains are already on disk (SPX's are not); and AAPL, the
  single stock with some of the deepest single-name open interest, listed weekly and monthly. The study
  reports, from the fetched open interest, every week in which a name lists more than one expiry
  (expected for SPY's dailies, and zero for AAPL). Two names, so no name split (B9).
- **The walls,** per name and session D, at D's close:
  - **Target expiry:** the standard monthly (third Friday, or the trading day before when it is a
    holiday) 20 to 60 calendar days out, nearest 45.
  - **Each strike's vol:** Black-Scholes from its own side's mid, the 3-month bill rate before D, no
    dividend. Its gamma is from that vol.
  - **Open interest:** the vendor's report on D's morning, the previous close's, so nothing published
    after D's close is used.
  - **The walls:** `core.gex.compute_gex_profile` (one gamma per strike) and `core.gex.net_walls`, the
    GEX module's own: the call wall is the most positive net strike, the put wall the most negative.
    The single-side peaks (largest call gamma, largest put gamma) are reported, not judged.
  - **No wall that side that day:** a wall on the wrong side of the close, or nearer than 0.25 or
    further than 2 sigma_h.
- **Measured:**
  - sigma_h = the at-the-money strike's vol x the close x sqrt(h / 252), h = 10 sessions.
  - The excursion M: the highest high (call side) or lowest low (put side) over the h sessions after
    D, from D's close, in sigma_h.
  - F(x): the share of all of a name's and side's sessions in the window whose M reaches x, the rate at
    which any level that far away is reached. (On one day every level on a side is reached or not by
    the same path, so the baseline is across days at the same distance.)
  - Each wall-day's **d** = 1 if M reaches the wall, else 0, less F(the wall's distance). With no
    effect, d averages zero; a wall that holds makes it negative.
  - Pooled: each session's mean d over its name-side cells (four).
- **Windows:**
  - **Design:** 2022-01-03 to 2024-12-31 (2022's fall and 2023-24's rise).
  - **Holdout:** 2025-01-02 to 2026-09-30. It is computed and reported whatever the design result
    (changed 2026-10-30, before any data was fetched), but a design fail is still a fail.
  - Fewer than 200 wall-days for a name in a window is no verdict.
- **Pass-or-fail rule**, all must hold in the design window:
  - the pooled mean d at or below -0.05 (5 points fewer crossings than distance alone predicts);
  - the 95% one-sided upper bound of the pooled mean, by stationary bootstrap (mean block h, 2,000
    resamples, seeded), below zero;
  - d negative on each of the four name-side cells, and in each half of the window;
  - the pooled mean d below the placebo's;
  - then the holdout's pooled mean d below zero.
- **Rival explanations, each with its check:**
  - *Walls sit where the regime makes crossing unlikely* (a wall's distance follows volatility): the
    **placebo**, the same name's and side's wall distance from 21 sessions earlier, read against this
    session's path. The walls must beat it.
  - *Implied vol overstates the move,* so every level looks hard to reach: F is measured from the
    realised excursions at the same sigma distance, so that bias is in the baseline too.
  - *One name or one side:* each of the four cells must agree.
  - *One era:* both halves of the design window must agree, then the holdout.
  - *Round strikes:* walls and baseline are both read at their own distances, and a round strike is
    no nearer to being reached than another at the same distance.
- **Reported, not judged:** h = 5 and 20, and the single-side peak walls, beside the judged reading
  (B13's neighbours). There are no costs in Test A, so there is no cost stress.
- **Minimum detectable effect (B12):** d is a crossing (0 or 1) less a rate, so a cell's spread is
  near 0.5, and overlapping 10-session paths leave about 75 independent readings a cell in the design
  window. Pooled over four correlated cells, the bootstrap bound clears zero only for an effect near
  -0.07 or larger. A no-verdict or fail reads "no barrier stronger than about 7 points".
- **Declared limits (B11):**
  - End-of-day chains, so the walls are read at the close, and the excursion uses daily highs and
    lows (the technicals bar store, raw, the chain's own strike basis; neither name split in the
    windows).
  - The wall comes from one expiry, the monthly a trade would sell, not all expiries summed.
  - Open interest does not say who holds it. `net_walls` assumes dealers are short puts and long
    calls; the peak walls, reported beside, assume nothing about the side.
  - Black-Scholes vols with no dividend; the out-of-the-money side keeps the dividend's effect small.
  - A session whose target chain or open interest is missing is skipped and counted (`missing` in the
    result).
- **Data:** the stored ThetaData end-of-day chains for the monthly expiries, with the 2023-25 monthlies
  fetched by a `fetch-chain-paths` row; open interest by the new `fetch-oi` (`oifetch.py`, its own
  store `open_interest.db`). The study is `packages/backtest/scripts/gex_walls_item30.py`, run as `item30/fetch-chain-paths`,
  `item30/fetch-oi` and `item30/study`. The results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item30/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** Test B is declared (short strikes behind a wall against the same delta without one,
    after costs), and the console's dropped view is reconsidered only if Test B passes.
  - **A fail or no verdict:** the walls stay a 0DTE read, the view stays dropped, and the barrier read
    is closed for monthly expiries too.

### 31. The earnings module's paper rule: does any strategy it opens earn after costs?

*Source: the user, 2026-10-30. They are not going live on earnings and asked whether the module's paper
rule has an edge at all, before live is ever considered. They approved this design on 2026-10-30, with the
pilot run first and reported before the full fetch. **Look-alikes, said out loud.** Item 1 (the put spread on post-earnings drift)
failed; it traded the drift after the report, not the premium into it. The 2026-10-13 expected-move fly
study found a debit fly fair at mid and its costs too large; that is a different structure and the
module's `expected_move_butterfly` stays outside this item for that reason. The 2026-10-17 navigator
history priced a credit or debit spread off a direction read and found nothing after costs; here the
side of the one-sided arm comes from skew, and the two other arms take no side. The time-spread plan's
step 0 scored the retired calendars and found nothing made money. None of these ran the module's
whole rule: its screens, its strike and wing choice from the credit received, and its management (a
loser closed the first morning, a winner carried up to three sessions). That whole rule is what the
paper ledger has been running since 2026-07-15, and it is the thing asked about.*

- **Question:** does the iron fly, the iron condor or the directional credit spread, entered at 15:40 ET
  the session before a report and managed as the module manages it, earn more than zero after the
  suite's costs, and more than the same structure opened on the same name on an ordinary session?
- **Where the edge would live:** a **risk premium**: the options' implied move into a report exceeds
  the move that follows, and the seller of the event is paid for carrying it. The module's screens
  (an inverted term structure, an expected move above a floor) are a **selection signal** aimed at the
  same premium. Its management (the first-morning loser close, the three-session cap, the targets and
  stops) is **payoff shaping**, expected to move the win rate and not the expectancy, so it is
  measured last and reported beside the unmanaged readings. **What would falsify it:** the mean net on
  capital at risk is zero or negative after costs, or it is positive and the control earns as much
  (the premium would then be ordinary overnight theta, not the report).
- **What is judged.** The three strategies that still open and can be ranked in `strat_test`:
  `iron_fly`, `iron_condor` and `directional_credit_spread`, one arm each. Not judged, with the
  reason: `expected_move_butterfly` (paper only, never ranked, already studied above); `atm_calendar`
  and `double_calendar` (retired from the harness 2026-10-15; the time-spread plan covers them);
  `broken_wing_butterfly` (retired 2026-10-26, costs about half its premium). Their paper rows run
  off as they are.
- **The structures, built by the module's own code.** Thresholds are the deployed file's at the
  declaration date, copied here so a later edit cannot move the test: profit target 50% of the credit
  and stop at 1.5x the credit for all three (the example config and the strategy guide say 25% for the
  fly and a 2.0x stop for the spread; the deployed file is what the ledger ran, so it is what is
  tested); wing width the credit times 2.5, 3.0 or 3.5 by the name's IV/RV band (1.25 and 1.75), the
  ratio read from Dolt's `volatility_history` as of the entry date, as the module's own pre-gate does.
  - **iron_fly:** short the at-the-money call and put; longs at the strikes nearest the short strike
    plus and minus the wing width.
  - **iron_condor:** shorts at the strikes nearest the spot plus and minus the expected move (0.85 x
    the front straddle's mid); longs one wing width beyond each.
  - **directional_credit_spread:** the side with the richer 25-delta implied volatility (calls or
    puts), skew at least 0.02; the short strike is the candidate whose break-even lands nearest the
    expected-move boundary; the long a wing width (the short's mid times the multiple) beyond it.
  - **Expiry:** the nearest on or after the reaction date (the report date for a pre-market report,
    the next session for an after-close one). **Size:** one contract a leg; a structure whose one
    contract risks more than the deployed paper budget (5% of the paper capital) is skipped and
    counted.
  - The replay calls the module's pure functions (`_select_short_strike`, `select_side`'s arithmetic,
    `compute_expected_move_and_term_structure`, `management.evaluate`, `evaluate_credit_spread_exit`,
    `compute_generic_exit_debit`, `exit_debit_bounds`, `sizing.per_contract_max_loss`) over chain rows
    read from the store in the broker-chain shape, so a changed gate changes the replay too. The chain
    readers, which do I/O, are the only things replaced.
- **The entry.** The 15:40 ET bar of the entry session (the scan starts at 15:35 and orders land
  through 15:55; 15:35 and 15:50 are read from the same fetch and reported). One entry per name and
  event per arm, an after-close report entered that day and a pre-market report entered the session
  before it, as the module's calendar admits both. **Events:** Dolt `earnings_calendar` rows whose
  timing is stated ('After market close' or 'Before market open'); a blank timing is not read as
  after-close here, as the module does live, because history can be exact (it is 94 rows of the
  universe, counted below, and all are dropped).
- **The admission,** applied point in time to each event:
  - *Universe.* The names the suite's liquidity verdict calls `tradable` today (158 on 2026-10-30), the
    list the module has been restricted to since 2026-10-28. That list is **hindsight**: it says
    which names are liquid now. It is reported apart. The point-in-time versions of its tests are also
    applied: the stock's 50-session median dollar volume at or above the verdict's bar (Dolt bars),
    a listed weekly (a chain for a weekly expiry within 9 days exists in the store), and the at-the-money
    spread at the entry bar at most 7.5% of mid.
  - *Hard filters,* as `screening-criteria.md` Layer 1, read from the entry-bar quotes: price at least
    $10; front expiry at most 9 days out; front-month open interest at least 2,000 (the options
    history's open interest of the entry morning); term structure at most -0.004; at-the-money delta
    at most 0.57; expected move at least $0.90 for the fly and 4% of spot for the other two; the
    front at-the-money spread at most 15% of mid.
  - *Soft criteria.* Of the five, the deployed file has winrate, IV/RV and market cap **off**, so they
    are not applied; the 30-day average volume (at least 1.5 million shares, Dolt) is applied; the
    combined option volume floor (500 contracts) is **not reproduced** (the entry bar's volume is not in
    the store; the open interest floor stands in) and is a declared limit.
- **The management,** on a 5-minute grid from 09:45 to 15:55 of each session after entry, through
  `management.evaluate` exactly (the live loop marks each minute and acts from 09:40; the grid is the
  declared simplification):
  - nothing acts on the entry session except the expiry close and the pin guard;
  - the strategy's target and stop on the mid mark; the PEAD gate on the first bar of each morning (a
    position at or below breakeven closes); the three-trading-session cap; the pin guard (a short
    strike within $1.00 of spot in the last 60 minutes of its expiry day); the expiry close at 15:30 of
    any leg's expiry day;
  - the spread gate: a close decided on a leg wider than 35% of mid and $0.05 waits for the next bar,
    except the expiry close;
  - a position still open after a leg's expiry settles at intrinsic against the stock's close.
- **The fills and costs.** Entry and exit at each leg's mid on the bar, the exit clamped to the
  structure's payoff range, then `cherrypick.core.fees`: the commission to open ($1.00 a contract, none to
  close, $10 a leg cap), the clearing and regulatory pass-throughs, the slippage haircut of 12.5% of each
  leg's spread (capped at 15% of its mid) on **both** sides, and the settlement fee on legs that
  expire. This is the paper ledger's own basis for positions entered from 2026-10-26, so the replay and
  the paper check read the same fills. **Verdict basis: the module's working price** (above).
  **Reported beside it:** the natural side both ways (shorts bought at the ask, longs sold at the bid),
  the mid with fees only, and the stress below. (The user's choice, 2026-10-30, over the house habit
  of judging at the natural: the replay then reads the same fills as the paper ledger.)
- **The control.** The same structure on the same name at an ordinary session, paired with the event
  trade:
  - **Which session:** the session on the same weekday four weeks earlier (so the same days to
    expiry at the same weekly cadence), kept only if Dolt lists no report for the name from that
    session to the control's expiry and none within three sessions before it; else the same weekday
    four weeks later under the same test; else five weeks earlier; else the event is dropped from the
    paired readings (the unpaired reading keeps it) and counted.
  - **What is built:** the same code, from the control bar's quotes, with the screens not applied (an
    ordinary session fails the term-structure and expected-move floors by design). Same expiry rule
    (the nearest at the event's days-to-expiry), same management, same fills and costs.
  - **What the pair isolates:** the report, together with the screen's pick of a name whose front
    month is rich. A control's own IV is read, so the wing sizing and strikes follow its quotes.
- **Measured,** per trade: net dollars for the whole position, in columns that add up (gross, entry
  fees and slippage, exit fees and slippage, settlement), and net as a share of capital at risk (the
  widest wing less the credit, times 100). Per arm: the mean and its date-clustered bootstrap, the
  win rate, the hold, the exit reasons, and the paired difference (event net share minus its
  control's). Reported, not judged, from the same data: the exit read three ways (closed at the first
  morning's first bar regardless; held to the expiry close with no target, stop or gate; the managed
  rule without the PEAD gate), which separates the overnight premium from the management.
- **Windows** (the paper ledger began 2026-07-15, so nothing here reads its era):
  - **Design:** 2020-01-22 (the calendar's first row) to 2023-12-31. Halves: 2020-01-22 to 2021-12-31
    and 2022-01-03 to 2023-12-31.
  - **Holdout:** 2024-01-02 to 2026-07-14, run after the design whatever it shows, counting only after a
    design pass.
  - **The later check, untouched:** the paper ledger's entries from 2026-10-28 (after both the exit
    basis of 10-26 and the liquidity verdict of 10-28 bind). Nothing here reads a paper trade's
    outcome. The replay is validated on paper entries from 2026-07-15 to 2026-10-23 for the
    *entries* only: the same structures, strikes and credits to within a tick on at least 20 events
    (the share agreeing is reported, and below 90% the study stops and the replay is fixed first). The
    outcomes of those rows are not read.
  - **Minimum trades:** fewer than 150 closed, paired trades in an arm in the design window, or 100 in the
    holdout, is no verdict for that arm.
- **Gates, added 2026-10-30, before anything was fetched or read** (the user asked whether trades
  could be narrowed to perform better; only gates with a stated mechanism are taken, and each is
  counted as its own arm). Each gate is applied to each of the three strategies, so there are nine
  judged arms: three ungated, three under G1, three under G2.
  - **G1, a rich premium.** The entry bar's expected move (the module's own, 0.85 x the front
    straddle's mid) is at least 1.2 times the name's mean absolute reaction move over its previous
    eight stated-timing reports (the reaction session's close against the last close before the
    report, from Dolt's `stocks.ohlcv`). A name with fewer than four earlier reports in the calendar
    carries no G1 trade, so G1's design sample starts later than the others'. **Mechanism:** the seller
    is paid only when the implied move overstates the realised one, and the name's own history is the
    plainest estimate of whether it does.
  - **G2, a credit that can pay its costs.** The entry's round-trip crossing cost (each leg's full
    quoted spread, summed, times 100) is at most 25% of the credit received (times 100). **Mechanism:**
    in the paper ledger, costs were about the whole loss; a credit that small against its own spreads
    cannot pay them whatever the report does.
  - **Reported, not judged:** each arm split by whether the report falls in a week with a scheduled
    FOMC decision or CPI release, from the public calendars.
  - Each gated arm has its own minimum trades (as below) and its own paired control (the control is
    gated on its own bar's quotes for G2; G1 is a property of the name and report, so the control keeps
    the event's G1 status). A gated arm passes on the full rule below; one that passes while its
    ungated arm fails is recorded as such, never as the strategy passing.
- **Pass-or-fail rule,** per arm, all must hold in the design window:
  - the mean net share of capital at risk above zero, with a one-sided date-clustered bootstrap t above
    2 (resampling entry sessions, 2,000 resamples, seeded), Holm across the nine arms;
  - the mean paired difference above zero on the same test;
  - the mean net positive in each time-half and in each name-half (`name_half`, B9), and the paired
    difference positive in each time-half;
  - still positive with fees at 1.5x and the slippage haircut at 25% of spread (double);
  - still positive with the best 5 trades removed (a win rate this structure earns on small credits
    and an occasional full wing makes the tail the whole story);
  - then, in the holdout, both the mean net and the mean paired difference above zero.
  - **Reading a partial pass.** Net positive and the pair not: the premium is ordinary overnight
    theta, not the report; recorded as "pays, not for the report" and not a pass. Net negative and the pair
    positive: the report is worth something but the costs eat it; a fail.
- **Rival explanations, each with its check:**
  - *One era:* both time-halves, then the holdout (which holds 2024's and 2025's calm and 2026's moves
    that 2020-23 did not). The 2020 spring is in the first half, flagged, and the result is reported
    with 2020-02 to 2020-06 removed.
  - *One name or a few:* both name-halves; no name above 8% of an arm's trades, the top five names'
    share and the result without them reported.
  - *Costs read too kindly:* the stress above; the natural side reported; the entry-bar quote ages and
    spreads reported by year.
  - *The report itself against ordinary overnight theta:* the paired control; the three exit readings.
  - *A selection effect of the screen:* the result by term-structure tercile and by the at-the-money
    spread, reported (the module's own 2026-10 test of term structure as a covariate stays its own
    declaration and is not scored here).
  - *Survivorship:* the universe is today's liquid list. The point-in-time tests are applied and the
    result is also split by the measured spread tercile, so a result that lives only in names that
    were illiquid then and liquid since shows up there. It cannot be removed, and a pass says so.
  - *Missing quotes drop the big losers:* a leg with no two-sided quote at entry drops the event; the
    drops are counted by year and arm and a drop rate that differs by more than 5 points between the
    paired halves, or that is largest in the years with the worst results, is reported with the
    result. At an exit bar a leg with no two-sided quote is marked at its last earlier quote in the
    trade, counted.
  - *Many events on one night:* the bootstrap resamples entry sessions, and the event counts per
    session are reported. The module's correlation block list is not applied (the harness does not
    apply it either).
- **Minimum detectable effect (B12):** (the figures below are for an ungated arm; a gated arm keeps
  fewer trades and detects only a larger effect, recorded with the design result.) a credit structure's net on capital at risk spreads widely, a
  small win most nights and a loss near the full wing on a few. The per-trade standard deviation is
  taken as about 0.8 of capital at risk, **an assumption** until the design window's own spread
  replaces it in the local result before the holdout is read. At the Holm-adjusted bar (t about 2.4)
  and an effective sample of 0.7 of the trades (sessions cluster), 600 trades detect about 9 points of
  capital at risk per trade, 1,000 about 7, and 300 about 13; the paired difference, with a wider
  spread, needs about a third more. A no-verdict or fail then reads "no edge larger than about X
  points of capital at risk".
- **Name split (B9):** applies; 158 names split by `name_half`.
- **Declared limits (B11):**
  - The universe is today's liquid list, hindsight, reported apart.
  - The deployed screens are applied as the file stands now; the thresholds before it were not journalled.
  - The combined option volume floor is not reproduced.
  - The management is on a 5-minute grid, not each minute, so a target or stop touched between bars is
    seen at the next bar, which understates stops and targets alike.
  - The wing multiple's IV/RV band uses Dolt's `volatility_history` (the module's fallback source), not
    the broker's 30-day figures.
  - Early assignment is not modelled; the module closes before an expiry anyway.
  - A position open at a name's last bar settles at that session's mid mark; a position past a leg's
    expiry settles at intrinsic on the stock's close. A split between entry and exit ends the trade
    at the session before and is counted.
  - A trade with no usable chain (an empty request, a refusal, no weekly) is dropped and counted by
    reason, year and arm.
  - Dolt's calendar is the only source of dates and timings. A report that was moved, or listed on the
    wrong day, is an error the study cannot see. The paired control would show it as an event with no
    event premium, so the share of events whose front straddle is not richer than its control's is
    reported.
- **Data:**
  - *Events (counted, nothing priced):* of Dolt's explicit-timing reports for the 158 names, 923 after
    the close and 919 before the open in the design window, 685 and 664 in the holdout, 3,191 in all,
    and 94 with no stated timing (dropped). Dolt's calendar starts 2020-01-22.
  - *What is fetched from the options history:* for every event, the entry bar's front chain (a
    15:35-15:50 window, quotes, delta and implied volatility, the underlying price in the rows), the
    back month's (term structure), and the open interest of the front expiry; then, for the events
    that pass the admission, the front chain on each later session through the expiry or the third
    session (09:40 to 15:55 at 5 minutes), and the same for the control session. A request is a name,
    a session and an expiry, resumable in the store beside `eod_chains.db` (a new intraday store,
    registered in `stores.STORES`), by a `fetch-chains`-style queue row with `--stop-by`.
  - *Count:* about 3 requests for each of the 3,191 events before admission (about 9,600), and about
    5.4 for each that passes (2.2 exit sessions, one control entry bar and 2.2 control exit sessions).
    If 40% pass (to be counted from the entry bars, not assumed), another 6,900, in all about 16,500
    requests.
  - *Pace:* not measured for a single name's intraday history. The only basis is the store's
    end-of-day chain fetch, which `packages/backtest/CLAUDE.md` puts at about a second a request;
    an intraday window returns more rows, so 1 to 4 seconds is the range assumed: **about 4.5 to 18
    hours**, in the supervisor's research queue, holding the account's one vendor session throughout
    (nothing else may use the options history meanwhile). A first step of 20 requests measures the real
    pace and replaces this estimate.
  - *The pilot, a coverage test, run before anything else:* 30 events a year for 2020-2025 drawn by a
    seeded hash of name and date (never by outcome), the entry bar and one later session each. It
    reads row counts and whether both bars and the delta and implied volatility came back, never a
    price into a result. **The basis is chosen by a rule declared now:** if at least 90% of the
    pilot's requests are complete in every year, the intraday basis above is used for the whole study;
    if not, the **end-of-day fallback** below is used for the whole study (one basis for all years,
    never mixed), and the intraday reading is run on the years it covers as a reported sensitivity.
  - *The end-of-day fallback:* entry at the entry session's end-of-day quotes (about 16:00, against the
    15:40 bar), marks at each later session's end-of-day quotes only, so the PEAD gate is the first
    mark after the report (the reaction session's close, not its first minutes), a target or stop is
    seen only at a close, and an expiry day closes at its end-of-day mark (not 15:30). The direction of
    the bias is not known in advance. The requests are the store's existing `fetch-chains`, about a
    second each, 16,500 requests.
  - *Other inputs:* Dolt `earnings_calendar`, `stocks.ohlcv` (price, 30-day average volume, dollar
    volume, expiry settlement) and `options.volatility_history`, all local. `cherrypick.core.fees`
    for costs. The suite's liquidity verdict file for the pool.
  - *Licence.* Everything fetched and everything derived from it stays under
    `~/.cherrypick/data/backtest/results/research/item31/`, and this plan records the verdict without
    figures. The replay is `packages/backtest/scripts/earnings_item31.py`, run as `item31/plan`, `item31/pilot`,
    `item31/fetch-chains` and `item31/study`.
- **Decides** (the user is not going live; paper continues whatever this shows):
  - **An arm passes:** it is marked *eligible to be considered for live later*: that is all. The paper
    ledger's entries from 2026-10-28 are then its untouched later check, with a pass requiring the
    mean net above zero once it has 100 closed trades since that date. Live stays off; the module's
    gate, per-day arm and the rest are untouched.
  - **An arm fails:** it stops opening in `strat_test` from the next declared boundary (a dated entry in
    `STRAT_TEST_RETIRED` with its own `strat_test_strategies` break, batched, never mid-measurement);
    its open rows run off; its paper rows stay in the ledger and the reports. If the module is left with
    no tested edge in any arm, that is reported as the finding, and what to do with the module is the
    user's call, not this item's.
  - **A no-verdict arm:** it keeps opening unchanged, with "no edge larger than X" written beside it,
    and the question is asked again when the paper trades since 2026-10-28 add enough to change the
    answer.
  - **"Pays, not for the report"** is reported as it is, not as a pass, and the premium is then looked for
    in the overnight alone (item 22's condor and item 19's flies are the nearest done).
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/earnings_item31.py`).** The pilot
  chose the end-of-day basis, so the study is "The end-of-day fallback" for the whole window. Nothing
  below has read an outcome.
  - **The module's own code runs**: `fetch_price_and_term_structure`, `apply_tiering`, the three order
    builders, `sizing`, `management.evaluate` and `execution_gate`, `compute_generic_exit_debit` and the
    cost stack. Only the readers that do I/O are replaced (the broker's chain and quote, the IV/RV
    reader, the winrate reader, the exit-basis clock, the strategies' "today"), so a changed gate changes
    the replay.
  - **Inputs the end-of-day store lacks**: the underlying is Dolt's close; the forward (put-call parity),
    implied volatility and delta are computed from each chain's own mids at the close. The front expiry is
    the weekly Friday (the Thursday when it is a holiday) and the back expiry the module's own rule over
    that list; Monday and Wednesday listings are not seen.
  - **Floors not reproduced**: the 2,000-contract open interest floor (the store holds none; set to 0 in
    the study's copy of the file) and the option volume floor, as declared. The realised-move dispersion
    ceiling is in the deployed rule but not in this declaration, so it is not applied; each trade carries
    its dispersion and the result reports the arm split by it.
  - **Marks**: one a later session at 16:00 ET, so the first-morning loser close is the first mark of each
    later session, a refused close waits for the next mark (the 30-minute patience is within a session
    and does not apply), an expiry day closes at its mark, a leg without a quote is carried at its last
    earlier quote (counted) or, on its expiry day, taken at intrinsic, and an expiry day with no rows at
    all settles at intrinsic with the $5 settlement fee. A split (a close factor under 0.52 or over 1.9)
    ends the trade at the session before, or drops it if it falls on the first later session.
  - **Requests**: for each event the front expiry's daily path from the entry session through the expiry
    (`fetch-chain-paths`) and the back expiry's entry chain (`fetch-chains`); for each event's control the
    front path. The control session is chosen from the calendar alone (all report rows, blank timings
    included) before any chain is read.
  - **Tests**: the net is tested on every closed event trade (the unpaired reading keeps an event whose
    control is missing) and the paired difference on the pairs; the minimum trades are paired. Holm runs
    over the nine arms for each of the two tests, an arm under its minimum counting p = 1. A gated arm
    that passes while its ungated arm does not is recorded as the gate's pass. FOMC and CPI weeks come
    from `macro_calendar.json` beside the other inputs (the curated FOMC years are used when it is
    absent, and the CPI split is then omitted).
  - **The replay check on paper entries** (`replay-check`) reads entry columns only; a test fails if an
    outcome column is added. It is implemented and has not been run.
  - **The check reads paper's own bar (2026-11-01, the user's decision, before any arm was read).**
    Built from the close's chains, the first run agreed on 4 of 104 entries.
    - **Every miss had paper's expiry and structure.** 64 had a strike a step or two out on some legs
      (median 1.0% of spot, at most 4.3%), 2 of them a directional spread on the other side. 36 had
      paper's legs with a credit a few cents past the tick.
    - **That is the basis, not the rule.** Paper builds at about 15:40 from live quotes, and the study
      builds at the close in every year (the pilot's end-of-day basis). Paper records no spot or
      expected move, so its own inputs cannot be fed through the rule.

    Now:
    - **The gate** builds each entry from the intraday chain at the stored bar nearest paper's entry
      time, 15:35 to 15:50, with that bar's underlying as the spot. The rule is unchanged: 20 events
      and 90% agreeing.
    - **The close's build is reported beside it** (`at_close`, `basis_gap`): how often its legs differ
      from the bar's, and its credit less the bar's. This is what the end-of-day basis does to an
      entry. It is shown with the verdict, not gated.
  - **The check reads paper's own minute and agrees within a step (2026-11-03, the user's decision,
    before any arm was read).** The bar check stopped the study (`item31/replay-check`, 2026-11-02).
    - **The misses were the snapshot, not the rule.** Read entry by entry, every miss again had paper's
      expiry and structure, with a strike a step out or the credit a few cents off. Agreement fell with
      each minute between paper's entry and the 5-minute bar read for it, and even at paper's own
      minute a second vendor's quote some seconds away moves a strike or a few cents. The same
      strikes and the credit within a tick cannot be met from history at any bar.
    - **Correction:** paper does record its inputs in part. `entry_context` carries the expected move
      on most entries and the side on the directional spread's. They are not fed through the rule.

    Now:
    - **Paper's own minute.** Each entry is read at its own entry minute, one bar at one minute
      (`check_requests` writes one request per entry), with that bar's underlying as the spot. Two
      entries on one name and session read their own minutes.
    - **The gate's agreement** (`match_entry`): the same expiry, the same legs by right and action,
      each strike within one listed strike of paper's (a strike the chain does not list is no
      agreement), and the credit within 5% of paper's. 20 events and 90% agreeing, as before.
    - **The exact agreement is reported beside it** (`exact`: the same strikes, the credit within a
      tick), with the close's build, not gated.

### 32. Large options orders as a signal: the flow plan's declared test, registered

*Source: [flow-signal-plan.md](flow-signal-plan.md), declared 2026-10-24 with its fetch, and never run.
Registered here on 2026-10-30, when the user asked for it to run. The method, the three tags, the
three cuts, the matched baseline, the trials and the pass rule are that plan's, unchanged. This entry
records only what had to be settled before the first read, and nothing here has read an outcome.*

- **Question:** does a large, opened options order (a call bought, a put sold, a put bought) predict
  the stock's next five sessions against stocks in the same relative-strength stage without one?
- **Where the edge would live:** **flow**: a buyer who pays the spread to open a large position may
  carry information, or hedging demand, the share price absorbs over the following sessions.
- **The test:** as declared in [the flow plan](flow-signal-plan.md#the-declared-test): nine trials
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

### 33. MEIC on Fed decision days: does entering at the 14:00 statement cost more than other days?

*Source: the user, 2026-10-30, asking whether gates could make the studies perform better, then for
outside sources. The published pre-FOMC drift (Lucca and Moench, 2015) largely disappeared after 2015,
so it is not used as a direction signal. This item takes a different mechanism: the Fed's statement
is released at 14:00 ET, the minute MEIC's live rule starts entering, and the press conference
follows at 14:30. **Look-alikes, said out loud.** Item 24 tested the entry slot and closed it; the
MEIC VIX-expiry gate (2026-10-21) found no edge; items 23 and 24 found no lever larger than the
sample could see. **Seen before declaring:** `pm-200`'s replay over both windows, in aggregate only.
Its sessions have never been split by Fed day.*

- **Question:** on scheduled FOMC decision days, does `pm-200` (the live rule: SPX, 10 wide, 16 delta,
  entering from 14:00) net less than on other days, enough that skipping those days raises its net?
- **Where the edge would live:** **avoiding a scheduled volatility release** at the moment of entry. A
  short condor opened as the statement lands takes the jump at once and the press conference's moves
  after. The premium may already price it (implied volatility rises into the release), which is what
  the test asks. **What would falsify it:** Fed-day nets no lower than other days', after costs.
- **The days:** the Fed's published calendar of scheduled FOMC decisions (unscheduled meetings are
  not counted), fetched by a script into `~/.cherrypick` as public data. **Reported, not judged:**
  CPI release days (08:30, before entry) and the days with an unscheduled Fed action.
- **Measured,** per session: `pm-200`'s net (its replay, the live rule's own engine and fills). The
  gate's effect is the mean net of Fed days against the mean of the other sessions, and the gated
  rule's whole-window net (Fed days removed) against the ungated rule's.
- **Windows:** the backtest's own over the 60-second store: **design** 2022-05-16 to 2025-06-30 (about
  25 decision days), **holdout** 2025-07-01 to 2026-10-12 (about 10). **The untouched check:** every
  scheduled decision day from 2026-11-01 on, in the paper and live ledgers.
- **Pass-or-fail rule,** in the design window:
  - the mean Fed-day net below zero, and below the other sessions' mean, with a one-sided
    permutation p under 0.05 (the Fed-day label redrawn at random over the window's sessions,
    10,000 draws, seeded);
  - below the other sessions' mean in each half of the window;
  - then, in the holdout, the Fed-day mean below the other sessions' mean.
  - Fewer than 20 Fed days in the design window is no verdict.
- **Minimum detectable effect (B12):** with about 25 Fed days against a session spread of several
  hundred dollars, only a Fed-day loss of roughly the size of a typical losing session is
  detectable. A fail reads "no Fed-day cost that large", not "Fed days are safe".
- **Rival explanations, each with its check:**
  - *Fed days fall in volatile months anyway:* the permutation draws from the same window; the result
    is also reported against the five sessions either side of each Fed day.
  - *One meeting or one year:* both halves; the result without the worst Fed day reported.
  - *Replay not yet trusted:* MEIC's replay is provisional until validation unlocks (row 46, not
    before 2026-11-09). This item runs after that unlock, or is recorded as provisional.
- **Declared limits (B11):** 60-second ticks; entries and stops by the replay's fill model; about 35 Fed
  days in all, so the holdout alone cannot confirm a small effect.
- **Data:** the 60-second store, MEIC's replay, the Fed's calendar (public). Results stay under
  `~/.cherrypick/data/backtest/results/research/item33/`; this plan records the verdict without
  figures. The study is `packages/backtest/scripts/meic_fomc_item33.py`, run as `item33/study`.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/meic_fomc_item33.py`):**
  - **The arm is the live rule's single 14:00 entry,** item 23's `live-1400`, read from its stored
    design and holdout runs; the registry's `pm-200` enters every 30 minutes from 12:00 and is not
    the live rule. No replay is run and no holdout is spent by this item.
  - The Fed's scheduled decision day is the second day of each meeting, from the Fed's published
    calendar (25 in the design window, 10 in the holdout). Unscheduled actions are reported only.
    CPI dates are read from a saved list of the BLS schedule (the page refuses scripted requests);
    without it, CPI days are reported as not read.
  - The permutation redraws as many sessions as there are Fed days; the observed labelling counts as
    a draw. The halves split at the window's date midpoint; a half with no Fed day cannot pass. The
    holdout is read whatever the design shows, and a design fail stays a fail.
  - The study refuses while MEIC's history is locked unless run as provisional, which the result then
    states.
- **Decides:**
  - **A pass:** a Fed-day skip is proposed for MEIC paper at a declared boundary; live follows only on
    the user's word.
  - **A fail or no verdict:** no gate. A hand-set Fed-day skip remains the user's risk choice, labelled
    untested.

### 34. The option-to-stock premium ratio: does heavy option trading foretell weaker returns?

*Source: Johnson and So (2012), "The option to stock volume ratio and future returns", reported a
weekly spread between the lowest and highest deciles of option volume over stock volume, largest
where short sales are costly. Proposed 2026-10-30 from the user's request for outside sources.
**Look-alike:** item 32 reads large opened orders from the same store; this reads total option
trading, a different signal, and shares item 32's grid, windows and holdout fetch. Nothing in the
flow store's outcomes has been read.*

- **Question:** do stocks whose options trade heavily relative to their shares underperform, over the
  next five sessions, those whose options trade lightly?
- **Where the edge would live:** **information in where trading goes**: a trader with bad news, facing
  short-sale costs, uses options, so heavy option trading carries negative information the share
  price absorbs later.
- **The signal,** per name and grid session D (item 32's fetched grid, names fetched whole that
  session): the premium of the day's single-leg option orders, summed from the store's premium
  histogram at each bucket's geometric midpoint, over the stock's dollar volume that session (raw
  close times volume). Contract volume is not in the store, so this is a premium ratio, not the
  paper's contract ratio, declared as such. Known at D's close.
- **The outcome:** item 32's: the close of D+1 to the close of D+6, name minus SPY.
- **Measured,** per session: the mean outcome of the lowest decile of the ratio less that of the highest
  (long the lowest, short the highest), less 0.10% a side on each leg. Sessions weighted equally.
- **Pass-or-fail rule,** in the design window (2022-05-16 to 2025-06-30, the fetched grid):
  - the mean session spread above zero, with the stationary-bootstrap one-sided 95% lower bound above
    zero (grid sessions, mean block 5, 20,000 resamples, seeded);
  - positive in each time-half and in each name-half (`name_half`, B9);
  - positive at 1.5x the costs;
  - positive with name-sessions whose outcome window holds a report's reaction day removed;
  - then the holdout (item 32's fetch, 2025-07-01 to 2026-10-12), read once: the mean spread above zero.
  - Fewer than 100 grid sessions with both deciles filled is no verdict.
- **Rival explanations, each with its check:**
  - *Size or liquidity:* the ratio falls with share volume; the spread is also read within terciles of
    dollar volume, reported.
  - *Momentum or reversal:* the spread read within terciles of the prior five sessions' return,
    reported.
  - *Reports:* judged with report windows removed (above).
  - *The short leg is untradable:* the long-only half (lowest decile against the session's mean) is
    reported; no borrow cost is charged, a declared limit.
- **Declared limits (B11):** premium, not contracts; single-leg orders only; the histogram's buckets
  are coarse; grid sessions only; no borrow cost on the short leg.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/option_stock_ratio_item34.py`,
  `cherrypick.backtest.ratiostudy`):**
  - **The premium** counts each histogram bucket at its geometric midpoint; the underflow bucket
    (under $100) at $50 and the overflow bucket (over $10M) at its floor. The histogram holds every
    single-leg order of the name-day, whatever its size or side. A name-day with no single-leg
    premium is dropped from that session's ranking (it is not light trading, it is no signal), and
    the count is reported.
  - **Deciles** are by rank within the session, `n // 10` names at each end, ties by symbol; a session
    under 10 names has none. **Costs** are 0.10% a side, four sides (two legs, each entered and
    exited), 0.40% a session; the long-only half pays two sides. Terciles redraw the deciles inside
    each third.
  - **The bound** is the lower end of a two-sided 90% stationary bootstrap interval, which is the
    one-sided 95% bound. **Halves** are the first and second half of the design sessions in time.
    **Name-halves** redraw the deciles inside each half. **Reports removed** drops the name-sessions
    before ranking, using item 32's reaction-day window (D+2 to D+6).
  - **The holdout** passes on a mean net spread above zero over at least 30 sessions (the plan states
    no holdout floor; item 32's is used), and is refused without a design pass or once spent.
- **Data:** the flow store (design fetched; holdout by item 32's row) and the local bars. Results stay
  under `~/.cherrypick/data/backtest/results/research/item34/`, verdict here without figures. The
  study is `packages/backtest/scripts/option_stock_ratio_item34.py`, run as `item34/study`.
- **Decides:** **a pass** makes the ratio a candidate board method beside item 32's tags (read from
  the broker's nightly data, as item 32's would be); **a fail** closes it for this store and grid.

### 35. The bwb module's whole rule at real quotes: does the put broken-wing butterfly or any add-on arm earn after costs?

*Source: the user, 2026-10-30. Their standing rule is that no module is retired without a backtest of
its own rule; this is bwb's. They approved it with bwb's paper loop kept running and live off (bwb has
never traded live). The retired `delta` arm was added to the judged set the same day, with two variants.
**Look-alikes, said out loud.** (1) The modelled two-year backtest (`scripts/bwb_history_backtest.py`,
2024-10 to 2026-10) priced the same rule off a fitted smile and daily bars: control and `delta` lost,
`bounce` was about flat, and the paper window's `delta` lead was a rebound. (2) Its 2011-onward extension
found the VIX9D/VIX gate roughly halves the losses and that no arm was profitable out of sample, a
modelled result. (3) The add-on standalone study (2026-10-23) replayed the add-on put spread alone, at
real quotes, on this same minute store: no trigger arm passed in design or holdout. That study
traded the add-on without the fly; this one trades the whole position, so the fly, its credit and
its tail are priced for the first time at real quotes. (4) Item 6 (a down-day entry filter) failed.
(5) The GEX sign gate (2026-10-15) was not adopted for bwb. (6) The advisor's paper experiment
`delta-trigger-early` (an earlier trigger) never armed (its base was `control`, which has no trigger)
and measured nothing; the variants below are not that experiment and no other trigger level
(no 60 or 70 delta) is added, since that would be a search. **Seen before declaring, honestly:** the
modelled results above; the add-on study's verdict (qualitatively, not its figures); and the paper
ledger's outcomes by arm to 2026-10-14, which have been read. The `delta` arm's paper record
(2026-08-24 to 2026-10-14) sits in a rebound and is not a clean check for it, and none of the paper
ledger is a clean holdout. No real-quote result for the base fly or for any whole arm has been
computed.*

- **Question:** does the module's rule, the SPX put broken-wing butterfly entered once a session at
  10:00 ET for the next weekly expiry and held to expiry, earn more than zero per trade after the
  suite's costs, alone (`control`) or with an add-on put spread (`bounce`, `flip`, `delta` and two
  `delta` variants), and does it do so if entries are kept to days when VIX9D is below VIX?
- **Where the edge would live:** a **risk premium**: the implied move the body is sold one expected
  move below overstates the realised move, and the butterfly's short body earns the difference. The
  add-on is **payoff shaping** and a **timing signal** at once: it sells more premium after the market
  has fallen toward the far wing, on the reading that a reversal follows. The VIX9D/VIX gate is a
  **selection signal**: an inverted short-dated term structure marks stress, when the premium is
  least likely to be harvested. **What would falsify it:** mean net per trade zero or negative after
  costs in a half, or a positive mean that lives in a few tail weeks, or one that needs the
  gate to be chosen after seeing the result.
- **The rule, from the module's own code.** Expiry `clock.target_expiration` (the next PM-settled weekly
  strictly after the entry day, a holiday Friday shifted back to Thursday: 1 to 7 days, 8 after a
  holiday-shifted Thursday). Expected move `core.structures.expected_move` from the ATM call and put
  mids. Strikes `engine.select_strikes` ($5 increment: body at spot less the move, near wing one
  increment above, far wing two below, body sold twice). Gates as `engine.plan_entry`: a leg spread
  over 25% of mid refuses `spread_too_wide`, a credit at mid of zero or less refuses `no_credit`. Fees
  and slippage from `engine` and `core.fees`, the $5 settlement fee per distinct in-the-money
  symbol. The replay calls these functions over chain rows read from the store; the chain readers are
  the only things replaced. One lot.
- **The add-on** (`engine.plan_addon`): a put credit spread, sell one increment above the far wing, buy
  one below, which must price as a credit at mid (floor zero); once armed it re-prices each minute
  and fires on the first credit minute; one per position; held to expiry.
- **The arms judged (six, each ungated and gated, twelve judged tests).**
  - `control`: no add-on.
  - `bounce`: arms when the near wing's absolute delta has reached 0.50 and fires when it is back at
    0.45 or below.
  - `flip`: arms when spot has traded below the gamma flip, fires when it reclaims 1.001 times the flip.
  - `delta` (retired 2026-10-15): fires once the near wing's absolute delta reaches 0.50, as bwb ran it.
  - `delta-dte3`: `delta`, but the add-on opens only while at least 3 calendar days remain to expiry (the
    expiry date less the day of the opening minute); a trigger met later opens no add-on and the
    position is the bare fly. **Mechanism:** an add-on sold near expiry carries the most gamma and the
    least premium to absorb a further fall, and the standalone study's add-on losses were tail-driven.
  - `delta-shortstop`: `delta`, but the add-on alone (never the fly) is bought back at the first minute
    after it opens that spot is at or below the add-on's short strike, at that minute's real quotes.
    **Mechanism:** it caps the tail that decided the add-on's losses. It is expected to change the shape
    more than the mean, so it must still pass the full rule below.
  - **Reported, not judged:** `wall` (retired; a call-side structure, and the store holds no call chain
    beyond a 10:00 ATM strip, so it cannot be replayed at all, said here so its absence is not read as
    a pass); the live pilot's shape (`bounce`, gated, entries on Tuesdays only, one lot, with the live
    quarter-end skip) as a slice of the `bounce` gated arm; the advised twins (none can arm).
- **The VIX9D/VIX gate, declared now, both states judged.** Gated: an entry day counts only when the
  day's VIX9D opening print divided by VIX's opening print is below 1.0 (the live bar, `vix9d_vix_max`,
  which refuses at or above it); a day missing either print is refused, as live refuses
  `regime_unmeasured`. The prints are the exchange's public daily files (open values are known before
  10:00; the module reads the intraday prints at the tick, which the store cannot reproduce). Reported
  beside it: the prior close's ratio, and, on the paper ledger's recorded ratios (from 2026-10-09), how
  often the open-based gate agrees with the one the tick saw. Paper never gated; live-only.
- **The entry.** The 10:00 ET minute stamp's quotes and index price. A paper entry is also dropped when
  the minute lacks a two-sided quote on any needed leg, the ATM call mid, or the index price; counted
  by reason, year and arm. Refusals are not trades, as in paper.
- **The triggers**, on the minute series, as the module defines them: latches advance only on a
  measured minute (a missing quote, a zero implied volatility or a boundary delta of exactly minus one
  is unmeasured and evaluates nothing), never carried on a guess. Delta is the store's near-wing put
  delta at the minute. The module ticks every 60 s on its own cache, so the minute store is the same
  cadence but a different feed (the feed's delta has run about a minute behind the cache's); the
  rival below stresses it.
- **The gamma flip (`flip` only).** A historical flip series exists in the 60-second store
  (`gex_regime_history.zero_gamma`, about every five minutes, 2022-05-16 on), but it is the 0DTE
  chain's flip, and the module computes `flip` from the position's **own weekly expiry** chain and
  open interest. They are different numbers, so that series is not used for the judged arm. The
  judged `flip` is **recomputed** each minute from the weekly chain in the minute store (the put
  implied volatility gives each strike's gamma; call gamma at a strike equals the put's) and the
  weekly open interest of that morning, fetched by the same vendor path as the open-interest store
  (to be queued; availability for the SPXW weeklies is **not yet verified**). **Validation before
  any outcome is read:** the recomputed flip against the flip the paper loop recorded in
  `bwb_trigger_ticks` since 2026-08-24; within 5 index points on at least 80% of measured ticks, or the
  `flip` arms are recorded **no verdict (input)** and nothing about them is read. They stay in the
  twelve for Holm either way.
- **Settlement.** Index close for the expiry day (the PM weekly settles on it), from the exchange's
  public daily file, cross-checked against the store's 16:00 index price (differences reported); the
  module's paper settles on the last cached tick and its live ledger on the official print, so this is
  nearer the live basis. Intrinsic per leg, the $5 settlement fee per distinct in-the-money symbol.
- **Fills and costs.** The paper ledger's basis, so the replay and the paper check read the same fills:
  each leg filled at mid, plus slippage of 12.5% of its quoted spread (capped at 15% of mid) on
  every opening leg, which is 25% of the way from mid to the natural side, plus `core.fees` opening
  fees (`ic_open_fee`: 4 legs and 2 sells for the fly, 2 legs and 1 sell for the add-on) and the
  settlement fee. **Verdict basis: this one.** Stressed (the pass must survive each): halfway to the
  natural side (25% of the spread, uncapped) and 1.5 times the fees. Reported: the natural side, and
  the live basis (mid less 0.05 on the fly's net credit and on the add-on's).
  - **The `delta-shortstop` exit.** bwb has no closing order in paper or live (positions settle), so
    the exit basis is declared here: the suite's close schedule (`ic_close_fee`, 2 legs) and slippage
    of 12.5% of each leg's spread, at the quotes of the first minute the condition holds; a minute
    without two-sided quotes on both legs waits for the next. Stressed with the fill one minute later.
- **Measured,** per trade (one entry of one arm, the whole position): net dollars in columns that add
  up (fly gross, add-on gross, entry fees and slippage, exit fees and slippage, settlement), and the
  number of fires. Per arm: the mean, its week-clustered bootstrap, the win rate, the worst trade, the
  largest five losses, the fire count by distinct expiry week (never by position), and net by year.
- **Windows** (the store covers expiries 2022-05-20 to 2026-10-16, entries from 2022-05-13):
  - **Design:** 2022-05-13 to 2024-12-31 (about 650 entries). Halves: 2022-05-13 to 2023-09-29 and
    2023-10-02 to 2024-12-31.
  - **Holdout:** 2025-01-02 to 2026-08-21 (about 415 entries), run after the design whatever it shows,
    counting only after a design pass.
  - **The paper ledger** (entries from 2026-08-24; the store runs to the 2026-10-16 expiry) is used
    **for validation of the replay's entries only**: same expiry, same strikes and entry credit within
    a tick (0.05) on at least 90% of the paper entries on overlapping dates, below which the study
    stops and the replay is fixed first; add-on fire-or-not and fire day agreement is reported, not
    gated. Paper outcomes have been read (by the coordinator on 2026-10-30), so paper is not a
    holdout, and nothing in the replay reads a paper outcome.
  - **Minimum trades:** 300 entries per arm in the design window (250 gated), 150 (125 gated) in the
    holdout; an add-on arm also needs at least 40 fires in distinct expiry weeks in the design window.
    Fewer is no verdict for that arm and state.
- **Pass-or-fail rule,** per arm and gate state (twelve tests), all in the design window:
  - the mean net per trade above zero, with a one-sided week-clustered bootstrap p (resampling
    settlement weeks, 2,000 resamples, seeded), **Holm across the twelve** at 0.05;
  - for the five add-on arms, the mean net per trade also above `control`'s on the **same entries in
    the same gate state** (paired, all entries, week-clustered, one-sided p under 0.05). This is the
    unconditional pairing: the add-on study's pairing over fired cohorts only was selected by
    construction (triggers fire on down weeks, where a daily trade loses) and is not reused. A variant
    (`delta-dte3`, `delta-shortstop`) is also reported against `delta`, not judged on it;
  - the mean net positive in each time-half;
  - still positive at halfway-to-natural fills and at 1.5 times fees (each);
  - still positive with the five worst settlement weeks removed;
  - then, in the holdout, the mean net above zero and (for an add-on arm) above `control`'s.
  - **Reading a partial pass.** A gated arm passing while its ungated arm fails is recorded as that, and
    never as the structure passing. An add-on arm that is positive but not above `control` is recorded
    "pays, not for the add-on".
- **Rival explanations, each with its check:**
  - *One regime (the 2024-25 rebound):* both time-halves, then the holdout; net by year and by
    calendar quarter reported; the result with the 2022 drawdown removed and with 2025 removed, reported.
  - *Tail weeks decide the mean:* the five-worst-weeks removal in the rule; the share of net lost in
    the worst 5% of weeks reported.
  - *Model against real fills:* the earlier modelled credit missed the recorded entry credits by about
    14 cents; here quotes are real and the same-date paper entries validate them. The stresses above
    and the natural side bound what fill quality alone can do; the quote age of a minute stamp is nil,
    so the replay is kinder than a cache that is up to 300 s old, reported as a limit.
  - *Trigger timing at the minute against the module's tick:* the same series run with the trigger read
    one minute late, and the validation's fire-day agreement against paper.
  - *The gate chosen by looking:* declared now, one threshold (the live bar), both states judged, the
    open-based ratio with the prior-close reading reported beside it. No other threshold is run.
  - *A fire on one ladder row counted many times:* fires counted by distinct expiry week; the
    bootstrap resamples weeks.
  - *The `flip` input is not the module's:* the recomputed-flip validation above gates its verdict.
  - *A thin start or refusals dropping the big losers:* refusals and drops counted by reason, year and
    arm; a drop rate that differs by more than 5 points between the halves, or is highest in the
    worst years, is reported with the result.
- **Minimum detectable effect (B12), with the twelve tests.** Holm over twelve puts the first test's bar
  at one-sided p of about 0.004 (z about 2.6), against 2.4 for six tests: about 8% more effect
  needed than the six-test family the arms would otherwise carry, and the gated tests keep fewer
  trades (a further few per cent). The spread is an **assumption** until the design window's own
  replaces it before the holdout is read: the per-trade standard deviation about $200 (the structure's
  worst case is a few hundred dollars a lot and most trades win a little), and an effective sample
  about 0.4 of the trades because five ladder rows share each expiry week. On those, 650 design
  trades (about 260 effective) detect a mean of about $45 a trade at the Holm bar (about $40 at
  six tests, about $31 unadjusted), and a gated arm with 85% of the trades about $48. An add-on arm's
  paired difference concerns only the fired rows and is detected only if it is larger; a fail reads "no
  edge larger than about $45 a trade", which is about as large as the costs. The `flip` and `delta`
  variants with few fires will often be no verdict.
- **Name split (B9):** does not apply (one underlying).
- **Declared limits (B11):**
  - The 7 holiday-Thursday expiries (2023-04-06, 2024-03-28, 2025-04-17, 2025-07-03, 2026-04-02, 2026-06-18,
    2026-07-02) and the Thursday before each holiday (8-day entries for the next expiry) are
    not in the store (it was fetched for Friday expiries only); they need a fetch by the same
    committed code (`packages/backtest/scripts/fetch_addon_weeklies.py`, registered in `stores.STORES`, extended to take
    those dates). Until fetched, those entries drop and are counted. Two Fridays (2024-06-21, 2024-06-28)
    were refused by the vendor and cannot be fetched; their entries (about ten) drop.
  - Minute quotes, not the module's cache ticks; the vendor's delta feed lags the cache's.
  - The store holds puts at all strikes and calls only as a 10:00 ATM strip (enough for the expected
    move); no call-side structure can be replayed.
  - About 0.4% of put rows carry no index price and 0.8% a zero implied volatility; they are
    unmeasured, not repaired.
  - The VIX9D/VIX gate is read from daily opening prints, not the tick.
  - The cost and exit bases are declared stand-ins where bwb has no rule (the close of the add-on).
  - Early exercise is not an issue (cash-settled, European). The SET-print AM monthly is not traded.
  - The `flip` input is recomputed from end-of-previous-day open interest; the module's cache refuses
    `flip` until open interest arrives.
  - One lot of a $5/$10 structure at index levels from about 3,700 to 7,000; the wings are fixed in
    points, so the same rule is a different trade in 2022 and 2026. Reported by year, not scaled.
- **Data:** the minute store `addon_weeklies.db` (registered in `stores.STORES`, built by
  `packages/backtest/scripts/fetch_addon_weeklies.py`; 222 Friday expiries with 5 entries each, minute stamps from 09:30
  to 16:15, puts at all strikes in a band around spot), the 60-second store for the paper-validation
  gamma series, the exchange's public daily volatility and index files under `~/.cherrypick`, the
  paper ledger (validation only), `cherrypick.core.fees`. Everything fetched and derived stays under
  `~/.cherrypick/data/backtest/results/research/item35/`; this plan records the verdict without figures.
  The study is a new script (`packages/backtest/scripts/bwb_item35.py`), run as `item35/plan`, `item35/fetch`,
  `item35/validate` and `item35/study`, queued as research-queue rows.
- **Settled with the build, before the first read (2026-10-31, `packages/backtest/scripts/bwb_item35.py`):**
  - The replay uses bwb's own entry planner, add-on planner, trigger management, execution gate and
    costs; only the chain reader is replaced. **The module's execution gate is applied** (a fire is
    held while any fly leg is missing or wider than 25% of its mid), as paper applies it.
  - Arming and firing are separate minutes, as in the module, evaluated from the entry minute through
    15:59 of the expiry day. A minute whose near wing has no usable quote, no implied volatility or a
    boundary delta is unmeasured and advances nothing. `delta-dte3` counts a fire only with at least 3
    days left; `delta-shortstop` closes the add-on at the first minute after the fire with spot at or
    below its short strike, with ic_close_fee and 12.5% slippage, and once more a minute later
    (reported).
  - The add-on bracket is placeable only at exactly the far wing plus and minus 5; an entry whose
    strikes land off the module's spacing is dropped and counted. The flip is recomputed from the put
    implied volatility at zero rate and that morning's open interest, and must match paper's flips on
    80% of at least 500 measured ticks or the flip arms read no verdict (input).
  - The fetches run as a new queue kind (`fetch-addon-weeklies`) and the existing open-interest fetch,
    kept to weekly SPXW expiries. The bootstrap clusters by expiry; its p is the smoothed share at or
    below zero. An entry whose expiry has no published SPX close is dropped for every arm.
- **The entry check split in two (2026-11-01, the user's decision, before any outcome was read).**
  The first `item35/study` stopped at the entry check with 12 of 37 exact matches.
  - **Why it failed:** nearly every miss had all three strikes one $5 step over, or a credit a few
    cents off. The body is spot less the expected move rounded to $5. Paper read spot from the
    streamer's cache at about 10:00:30; the store's minute is a different feed. No store minute lines
    up better: at 10:01, 20 of 37 are within a point.
  - **What gates now, each on at least 90% of the overlapping entries:**
    - **Rule:** paper's own entry spot and expected move through `engine.select_strikes`, on the
      strikes the store lists that minute, give paper's three strikes, and the replay's expiry is
      paper's.
    - **Feed:** the store's 10:00 spot is within 5 index points of paper's.
  - **Reported, not gating:** the exact match and the credit agreement.
  - **Before any outcome:** the 5-point bound was set after reading those spot gaps. On the first
    run, the rule check matched 37 of 37 and the feed check 33 of 37, one entry short of 90%, so the
    study still stops. The bound is not moved after that reading. What to do with the feed check is
    the user's call.
- **Decides** (the user decides everything about retirement and live; this item only supplies evidence):
  - **An arm passes:** bwb continues in paper with that arm, a paper check begins from the declared
    boundary, and the live pilot may be reconsidered by the user. It is *eligible to be considered*:
    nothing about live gates changes here.
  - **Every arm fails or has no verdict:** the evidence the user's rule needs before any retirement
    decision is in hand (the real-quote record of the whole rule, arm by arm, with the minimum
    detectable effect), and the retirement decision stays the user's. Paper keeps running meanwhile.
  - **A variant passes where `delta` fails:** recorded as the variant only, a new arm at a declared
    boundary, never `delta` itself brought back.

### 36. pmcc's own rule on real quotes: the shield, three variants and two baselines

*Source: the user, 2026-10-30. The rule: no module is retired without a backtest of its own rule. The
user approved keeping pmcc paper running unchanged and declaring this backtest, with these variants.
**Look-alikes, said out loud.** Item 5 (the EMA-driven short delta) failed, and is not retried. The
2026-10-12 roll-policy replay found the early roll losing on five of six symbols, so the early-roll
policy is not varied here (`shield` carries it as pmcc runs it). The 2026-10-19 covered-call delta study
(shares, 16 names, daily paths) found the call overlay trailing the shares on most names with the index
the exception; it is the closest prior for `hold-30d` and `hold-30d-monthly`, and it did not use a
year-long long. The 2026-10-04 shield study priced everything off a model and said so: its short-premium
edge flipped sign within a tenth of the implied-volatility level, and the skew was uncalibrated. This
item replaces the model with quoted chains. **Seen before declaring:** the model replay's aggregate
tables for the shield arms (2011 to 2026, modelled prices), the three paper arms' first weeks (the
ledger is not read for this item), and the stored chain coverage (counts of what is fetched; no price
or outcome). No real-quote outcome of any arm below has been computed.*

- **Question:** does pmcc's own rule, a year-long deep in-the-money call with a weekly short call sold
  against it, earn more than the long held alone, and more than a one-trade-a-year short put, once costs
  are paid on quoted prices? And does any of three declared changes to the short earn more than the
  rule as run?
- **Where the edge would live:** **the variance premium in the short call, net of the exposure it
  takes on.** A short call earns the premium option buyers pay for variance. It also sells equity
  reversal exposure the market does not reward (Israelov and Nielsen, "Covered Calls Uncovered", Financial
  Analysts Journal, 2015), and that exposure grows with how far in the money the strike sits. pmcc's
  0.70-delta short sits deep in the money. **What would falsify it:** the arm earns no more than the long
  alone after costs. The long alone carries equity beta, the year-long call's own variance cost and
  the 45-day close; any arm that merely adds net long delta in a rising market will look good against
  the put, so the long-alone baseline is the one that isolates the short.

#### The arms (six judged, Holm across them)

Rules are read from `packages/pmcc/src/cherrypick/pmcc/engine.py` (`ARM_RULES`, `select_long`,
`select_short_by_delta`) and `management.py` (`evaluate`, `assignment_exposed`), not restated from
memory; the replay imports their parameters. What they share: the long is the third-Friday monthly nearest
360 days in [240, 540], chosen by delta in 0.88 to 0.92, no extrinsic fallback; held to 45 DTE, then closed
and re-bought the next session; closed early if P&L to date falls to -30% of the long's cost; the
account policy is `ira` (an expiring short is bought back at the close at any moneyness).

| arm | short | management of the short |
|---|---|---|
| `shield` | 0.70 delta (band 0.65 to 0.78), soonest Friday 5 to 11 DTE, above the long's strike | rolled on its expiry day; also early at 85% of its sale extrinsic decayed, or when spot reaches its strike; at most once a session |
| `shield_hold` | as `shield` | rolled on its expiry day only |
| `shield_guard` | as `shield` | `shield_hold` plus: an in-the-money short whose extrinsic is under 0.05 a share is rolled, at most once a session, never on a cash-settled leg |
| `hold-30d` | 0.30 delta (band 0.25 to 0.35), soonest Friday 5 to 11 DTE | `shield_hold`'s long and management |
| `hold-30d-monthly` | 0.30 delta (band 0.25 to 0.35), the listed expiry nearest 37 DTE within [30, 45] | held to its expiry, bought back at the close that day, the next sold |
| `hold-vrp` | `shield_hold`'s short | sold only on a Friday when the at-the-money implied volatility at about 30 days exceeds the underlying's realised volatility over the last 20 sessions; otherwise no short that week and the long runs alone |

- **Mechanisms, one each.** *`hold-30d`:* a far out-of-the-money short keeps the volatility premium with
  less of the equity-reversal exposure (the paper above). *`hold-30d-monthly`:* costs. Weekly rolling paid
  about $3k in fees over two months of paper; a monthly short collects its premium with about a quarter of
  the trades. *`hold-vrp`:* pmcc's own shield study found the short's edge flipping sign within a tenth
  of the implied-volatility level, so the short is sold only when implied volatility is above
  realised. The gate follows from that finding; it is one declared rule, not a search over thresholds.
- **Not included, said out loud.** Item 5's EMA-driven short delta (it failed); the early-roll policy
  (it lost five of six symbols in the 2026-10-12 replay); other delta levels such as 0.20 or 0.40 (a
  search the sample cannot afford under a Holm of six).
- **Measured arms' definitions that need a rule.** *Strict greater-than* in `hold-vrp`'s gate, no margin.
  *Implied volatility* for the gate: the Friday chain's expiry nearest 30 DTE within [21, 38], the mean of
  the call and put implied volatilities at the strike nearest the forward. *Realised:* annualised
  close-to-close over 20 sessions ending that day. The monthly arm takes the nearest-37 expiry that
  clears every declared ex-dividend date and, for single stocks, report date (pmcc's refusals); if none in
  the band clears, no short that cycle, counted.

#### The baselines every arm must beat

- **`long-alone`:** the same long, no short, under pmcc's own long management (45-DTE close and the -30%
  stop on the long's own P&L). It isolates what the short adds. Also reported without the stop (a rival).
- **`put-benchmark`:** pmcc's own put benchmark: a short put nearest 20 delta at the same expiry the
  long uses, sold on the day the long is bought, held to 45 DTE, re-sold the next session. No stop. It
  shares the long's chain path, so it costs no extra fetch.

#### Symbols and the XSP choice

- **Symbols:** the eleven in the deployed config. Funds (judged): XSP, QQQ, GLD, IWM, SLV, SMH. Stocks
  (reported, not judged): AMZN, TSLA, AMD, NVDA, PLTR.
- **XSP is replayed on SPY's chains**, labelled `XSP(SPY)` everywhere. Reasons: (1) XSP is absent from the
  fetched store, and the account's tier refuses index endpoints, so SPX has no underlying price to
  select strikes against; (2) SPY's chains are listed weekly for the whole window and are the deepest
  there are, where XSP's early years are thin and a thin chain's closing quotes would measure the
  spread, not the strategy; (3) the shield study already replays XSP on SPY. **What is lost and how it is
  handled:** SPY is American with dividends. The `XSP(SPY)` row is treated as cash-settled as pmcc
  treats XSP (no ex-dividend refusal, no assignment flags, `shield_guard` never rolls), so on that row
  `shield_guard` is identical to `shield_hold` by construction and is dropped from that row's
  comparison; it is not independent evidence. SPY's would-be flags and ex-dates are still counted and
  reported, as what an SPY holder would have met. One request at build time may check whether
  the options store serves a clean XSP chain; if it does, a 2023-2026 side check on XSP's own chain is
  open, but the declaration does not depend on it.
- **Minimum data (per symbol, per half):** a symbol is judged only with at least 4 completed long cycles
  and at least 120 priced weeks in the design half and 90 in the holdout (monthly arm: 25 and 18 priced
  cycles), and with no more than 20% of the half's weeks missing for unlisted expiries or unusable
  quotes. A symbol below the floor is reported, not judged; PLTR (listed 2020-09) cannot meet the design
  floor and is reported only. **Fewer than 4 judged funds is no verdict for any arm.** SMH's weekly
  expiries before 2023 are unconfirmed; the first fetch pass finds out, and a SMH short-less stretch
  counts against it under the floor, not as a zero.

#### Measured

Everything per symbol, per arm and per baseline, on a weekly grid (Friday close to Friday close), one
contract, marked from the stored closing bid and ask each session.

- **% a year on capital.** Capital is the arm's cash tied up: the long's debit at each long entry, held
  fixed through the cycle (the put's is its cash-secured strike). The weekly return is the week's marked
  change in the whole position less that week's costs, over capital; a year is 52 weeks. Interest on the
  idle cash is left out of the primary measure; it earns the same rate per dollar posted in every
  arm and baseline and cancels in a paired difference. Reported beside it: the same difference per dollar
  of underlying notional (the put posts about three times the shield's capital, so the notional basis is
  the like-for-like one against it, the long-alone baseline the like-for-like one in capital).
- **Paired difference.** Per symbol and week: the arm's weekly return minus the baseline's. The pooled
  measure is the equal-weight mean across judged funds of each symbol's mean paired difference. Both
  baselines are subtracted separately.
- **Windows.** Reported per symbol and pooled, per half, and per five-year window starting each January
  2016 to 2021 (six overlapping windows; the shield study's 11-of-15 framing). The windows read the
  holdout, so they are tabulated only at the holdout read.
- **Drawdown.** Maximum peak-to-trough of the cumulative weekly return on capital, per symbol and arm,
  against the baselines'. Reported and read, not a gate (see the rule).
- **The short's contribution** (arm less `long-alone`) split into premium collected, the short's
  mark-to-market, fees, settlement and slippage, in their own columns (the money layout).
- **Beta-adjusted alpha.** The regression intercept of the paired difference against `long-alone` on the
  underlying's weekly return, per symbol. Reported. It tells a reader whether a failure of the raw
  rule is lost equity beta or lost premium; it does not change the verdict.

#### Fills, fees, assignment and dividends (pmcc's basis)

- **Fills and fees:** pmcc's paper basis, imported not rewritten: mid of the stored closing bid and ask
  with slippage as the suite's cost model charges it (`engine.leg_costs` over `cherrypick.core.fees`,
  the module's `tastytrade_costs` overrides), commissions per its stack, $5 settlement event on every
  in-the-money expiry. An action is refused, not filled, on a missing side, a crossed quote, or a leg
  spread over `max_leg_spread_pct` (0.25), as pmcc refuses it; refusals are counted per arm. Everything
  happens at the close's quotes: pmcc rolls at the close minus 60 minutes with a buyback deadline 20
  minutes from the bell, so the replay is a close-quote approximation (a declared limit).
- **1.5x costs:** slippage, commissions and settlement all scaled by 1.5.
- **Early assignment: measured, never modelled.** No exercise is simulated. On every held in-the-money
  short on a physical-settlement symbol the daily mark is tested with `management.assignment_exposed`
  (extrinsic under 0.05 a share) and the sessions and weeks flagged are counted per arm and symbol. Only
  `shield_guard` acts on the flag. Pin risk is not modelled.
- **Dividends:** a short whose life [sale day, expiry] spans a declared ex-date is refused, on physical
  symbols only, via `core.settlement.ex_date_in_span`; in the replay the ex-dates are the dividend history
  already on disk (GLD and SLV pay none), and the weeks without a short are counted. For single stocks,
  report dates from the local earnings calendar likewise refuse a short across an announcement (the
  `earnings_span` refusal).
- **Splits:** a cycle that spans a split of its underlying (NVDA, AMZN, TSLA) is dropped from every arm
  and baseline and counted, as pmcc treats a split mid-position as a measurement break. Spot is the
  unadjusted close; where only an adjusted series is at hand, spot comes from put-call parity at the
  strike nearest the forward on the shortest expiry, and is checked against the bar on unsplit days.
- **Greeks.** The store holds bid, ask, close and volume, no implied volatility or delta. Delta is
  computed from the mid's implied volatility by Black-Scholes with the 3-month T-bill rate and the
  trailing dividend yield, no early-exercise premium (a declared limit: pmcc selects on the broker's
  delta, which on American deep-in-the-money calls runs below parity). A strike with no solvable
  implied volatility is skipped as pmcc skips a strike with no delta.

#### Windows and the pass rule

- **Design:** 2016-01-01 to 2021-12-31 (six years, the bull market, the 2018 fourth-quarter fall and the
  2020 crash). **Holdout:** 2022-01-01 to 2026-10-23 (the 2022 bear, then the recovery), read once.
  The split is the only calendar one that gives each half a drawdown and the long cycles their floor.
  There is no untouched forward check for the three variants (they have no paper twin); a passing
  variant would get one by joining paper at a declared boundary.
- **Pass rule, in the design window, per arm, against each of the two baselines (an arm passes only if
  every clause holds against both):**
  - the pooled mean paired difference above zero, with the one-sided 95% lower bound above zero from a
    stationary bootstrap over calendar weeks (mean block 8 weeks, weeks resampled jointly across
    symbols, 20,000 resamples, seeded);
  - the arm's p-value is the larger of its two baseline p-values; **Holm at 0.05 across the six arms**;
  - above zero on at least two thirds of the judged funds (rounded up);
  - above zero in each time-half of the design window (2016-18 and 2019-21), pooled;
  - above zero, pooled and on at least two thirds of the judged funds, at 1.5x costs;
  - above zero, pooled, with the best calendar year of the design window removed.
- **Then the holdout, read once, for the arms that pass the design:** the pooled mean paired difference
  above zero against both baselines, above zero on at least two thirds of the judged funds, and at 1.5x
  costs; and the six five-year windows' symbol-by-window cells (cells with under 40 weeks dropped)
  showing the arm ahead in at least two thirds of them against each baseline.
- **Drawdown reading, not a gate.** A pass whose maximum drawdown on capital is deeper than
  `long-alone`'s on a majority of symbols is reported to the user as a pass with that caveat.
- **Minimum detectable effect (B12).** Estimated from the volatility arithmetic of a 0.70-delta weekly short
  on a capital base of about a third of notional, not from any outcome: one symbol's mean paired
  difference over six years has a standard error of several points a year on capital, and pooling six
  correlated funds does not remove most of it. Only a difference of roughly the size of the whole
  premium collected can be told from zero in the design window; the 0.30-delta arms, whose short moves
  half as much, are measured somewhat more tightly. **A fail reads "no edge of detectable size", not "no
  edge".**

#### Rival explanations, each with its check

- **One regime (a 2016-2021 bull).** Two halves with different regimes, per-year pooled tables, the
  best-year-removed clause, and the 2020 crash weeks reported with and without.
- **The long carries everything.** The `long-alone` baseline is in the pass rule itself; the short's
  contribution is shown on its own; the beta-adjusted alpha is reported.
- **Costs.** Fees, settlement and slippage in their own columns; the 1.5x clause; the weekly arms'
  trade counts beside the monthly arm's.
- **Skew.** The 2026-10-04 study's uncalibrated skew is replaced by the real chains' own: the short and
  the long are priced where the market quotes them. What replaces it is a different limit, the close's
  quote as a fill, handled by costs and the 1.5x clause. The replay's own WPUT check (the weekly
  at-the-money put on SPY, costs removed) is re-run on quotes, tolerance 2 points a year as a
  data-and-engine sanity check, before any arm is read.
- **Stocks against funds.** The stocks are tabulated on their own with the same statistics and no
  verdict: the 2026-10-05 study found every tested stock negative on a model, and a stock cycle that
  spans a split or a report is thrown out, so a stock result rests on less. A pass that holds on the funds
  alone is the pass; the stocks are the measurement they were added as.
- **The gate and the cadence are not independent of the delta.** `hold-vrp` is `shield_hold`'s delta, and
  the 0.30-delta arms are compared with each other as well as the baselines in the report (reported, not
  judged).

#### Guards, each shown to fail

Before an arm is read, and each broken on purpose to see the check fail:
- **Reproduction:** the replay's chosen long and short strikes match the paper ledger's recorded legs on
  the sessions both cover (since 2026-10-06), within one strike on at least 80% of entries. Broken by
  moving the long's delta band to 0.80 to 0.84.
- **Accounting:** each arm's P&L equals `long-alone`'s plus the short's, less costs, to the cent; rows add
  up. Broken by dropping a cost.
- **Coverage:** a week with a missing leg quote is a counted refusal, never a zero return. Broken by
  deleting one quote.
- **The WPUT check** above, on SPY.

#### Data and the fetch

All options history is the licensed store's end-of-day chains (`eod_chain_quotes`), fetched by
`fetch-chain-paths` and `fetch-chains` into the marked vendor directory; the store is already declared in
`stores.STORES`. Nothing licensed enters the repo, a PR or an issue. Underlying closes and rates come
from the local bar store and the T-bill series on disk. Results stay under
`~/.cherrypick/data/backtest/results/research/item36/`; this plan records the verdict without figures. The
study is `packages/backtest/scripts/pmcc_item36.py`, run as `item36/plan` (writes the request files and counts),
`item36/pilot` (SPY first: the fetch, the guards, no arm read), and `item36/study`.

**What a full test needs, per symbol** (about 564 Fridays, 2016-01 to 2026-10):

| request | unit | per full-history symbol |
|---|---|---|
| weekly short: each Friday expiry's path from 11 days out to expiry (covers entry, roll and early-roll sessions) | 2 seven-day calls per expiry | 1,128 |
| monthly short: the same expiries' earlier days, chosen by nearest-37 within [30, 45] (about 113 expiries) | 4 calls each | 452 |
| `hold-vrp` gate: the Friday chain of the expiry about 28 days out, each Friday | 1 call each | 564 |
| year-long long, its put and the long-alone baseline: one path from entry to 45 DTE, about 315 days, per long (about 13 cycles, 17 with stop re-entries) | 45 seven-day calls each | 765 |
| **gross** | | **about 2,900** |

- **Already stored** (counted, not assumed): about 108 Friday expiries per symbol of 2022 onward on the
  nine names the store holds for other items (a 14-to-18-day path each, which covers the 11-day need), about 23
  to 70 of the 28-day chains, about 23 to 73 of the monthly stretch, and no chain beyond 66 days to
  expiry, so **no year-long long is stored for any symbol**. SMH and PLTR have none of the weekly paths.
- **Net requests:** about 2,650 per full-history symbol (SPY, QQQ, IWM, GLD, SLV, AMZN, TSLA, AMD, NVDA:
  about 23,800), SMH about 2,900, PLTR about 1,560 (listed 2020-09), **about 28,200 in all**. Allow 10% more
  for expiries a symbol did not yet list (recorded `empty`, still one call each).
- **Time:** at about one second a request, the basis `chainfetch.py` states for the account's tier on
  single-name chains, 28,200 requests is **about 7.8 hours serial**; the fetcher takes up to three
  workers on one client, which if the tier lets them overlap would shorten it to a few hours, unverified,
  so budget the serial figure. Run it as research-queue rows, one per symbol, SPY first and the
  stocks last, resumable (the store skips complete requests).
- **Disk:** the year-long paths dominate (an ETF's long-dated chain is several hundred rows a session
  for about 315 sessions a cycle); the order of 2 to 3 GB in all, estimated, not measured. The SPY rows
  now stored are 1.5 million.

#### Declared limits (B11)

Close-of-day quotes, not the intraday tape pmcc trades on; one contract, so lot-size effects on spreads
are invisible; delta computed, without early-exercise premium; early assignment unmodelled, counted;
an expiry not listed is a week without a short; `XSP(SPY)` is a stand-in; stocks lose cycles to splits
and reports; the three variants and `shield_guard` have no paper twin before a boundary and so no
live-fill check; an unlisted arm (other deltas, other expiries) is outside the sample by design.

- **Settled with the build, before the first read (2026-10-31, `packages/backtest/scripts/pmcc_item36.py`):**
  - The replay imports pmcc's own long and short selection, entry planning, management (stop, rolls,
    assignment roll, decay and breach rolls in pmcc's order), expirations and costs; it reimplements
    none of them. Delta is computed from each chain's mids with the T-bill rate and trailing dividend
    yield.
  - The fetch follows the long's no-stop cycle; a stop re-entry onto a long that was not fetched is a
    counted refusal. The three weekly arms and `hold-30d` need a short to enter, as pmcc does; the
    monthly arm, `hold-vrp` and the baselines may enter long-only.
  - A measured week is one the arm held at the previous Friday close with every leg quoted at both
    closes; flat and unpriced weeks are counted, never zero. An expiring short whose buyback the
    spread gate blocks settles at intrinsic; early assignment is counted only.
  - The monthly arm is judged on priced monthly cycles (25 in the design, 18 in the holdout). The
    holdout's 1.5x-cost clause is the pooled mean above zero at 1.5x. The holdout, even per half, is
    withheld for any arm that did not pass the design.
  - The strike-reproduction guard excludes XSP(SPY), whose strikes are not SPY's; with no ledger
    overlap it reads as failed. The stocks run only if the earnings calendar can be read.
- **Fixed after the first run, before any arm was read (2026-11-01).** The first `item36/study` stopped
  at its guards: no arm was judged and the holdout was not read, so nothing is spent. Two of the
  failures were the plumbing's, not the rule's:
  - **Reproduction had nothing to compare.** The fetch followed the replay's own long cycles and
    ended with the holdout, so no paper entry's legs were in the store, and each uncovered entry
    counted as a miss. The plan now also writes `chain_requests_ledger.json` (each paper entry's long
    and short expiry on its entry session), and the guard compares on the sessions the store covers,
    as declared above, counting the rest as uncovered. A refused selector is still a miss, and
    nothing covered is still a fail.
  - **The rate read zero before 2025.** Treasury's curve files held 2025-26 only, and the reader fell
    back to zero, so every computed delta for 2016-24 used a zero rate. The past years are seeded
    once (`scripts/fetch_market_files.py treasury-history --since 2015`), and a session with no
    3-month yield within seven days now stops the run.
  - **The WPUT check failed, and still does with the rate fixed.** The replay's weekly at-the-money
    put beats the index in nearly every year. That is an open question about the replay or its
    quotes, looked into before any arm is read. The tolerance is unchanged.
- **The WPUT check replaced as the gate (2026-11-01, the user's decision, before any arm was read).**
  Looked into, the gap is the index's construction rather than the replay's quotes:
  - The index takes the strike at or below the level before 11:00 and sells at a midday traded price,
    on one-month bills. The replay sells at the close's mid.
  - At the close, the quotes sit where the bar close says. The spot implied by put-call parity at the
    at-the-money weekly is within a few hundredths of a percent of the close in every year.
  - The put's implied vol sits one to three points under VIX9D, which carries the skew.
  
  Two quote guards over the WPUT check's weeks and coverage floor now gate in its place:
  - **Parity:** the median absolute gap between the parity spot and the close is at most 0.25%.
  - **Implied vol:** the median of the at-the-money put's implied vol less VIX9D is between -5 and +1
    points.
  
  WPUT is computed and reported, not gating. Both bounds were set after reading those per-year quote
  readings (no arm, no outcome), and on the full span both guards pass.
- **Selection greeks in the broker's convention (2026-11-01, the user's decision, before any arm was
  read).** With paper's entries fetched, reproduction read 0 of 28. Every miss was the long, about ten
  points shallower than paper's: the store's 0.90 long sat 23-43% in the money, paper's 35-46%.
  - **Why:** the broker's recorded implied vol at paper's long is 6 to 20 points above the vol the
    store's mid solves to on the 3-month yield and the trailing yield. Solved with no rate and no
    yield, the store's mid gives the broker's vol within a few points, and a delta of 0.86-0.91. An
    American tree on the same mids moved no strike.
  - **The fix:** the replay's selection deltas carry no rate and no yield (`GREEKS_RATE`,
    `GREEKS_YIELD`). Prices, costs and the quote guards keep the real rate. No number was fitted.
  - **The guard reads paper's own entry spot,** with the close's vols. Paper prices its entry
    intraday, and the hours to the close moved the near-the-money weekly short by several strikes.
  - **A counting fix:** the guard joined the two legs' strike lists with repeats, so one listed strike
    counted as two steps. Each leg now counts on its own expiry's strikes, once each.
  - A depth band read off paper's entries was weighed first, fitted on the entries to 10-22 and
    checked on the later eight. It matched 5 of the 8 longs and was dropped.

  On the real inputs every gating guard passes. Reproduction reads 28 of 28: 12 on paper's exact
  strikes in both legs and 16 one listed strike away in a leg.

#### Decides

- **A pass:** the passing arm or arms continue in paper as pmcc's base, and a variant joins as a paper arm
  at a declared boundary (a measurement-affecting change, batched). The shield arms pass or fail by this
  same rule; one passing makes it the base, none passing leaves paper running unchanged.
- **A fail or no verdict:** the evidence the retirement rule needs, with the minimum-detectable-effect
  note beside it. Any retirement of the module or removal of a symbol stays the user's decision; paper
  keeps running unchanged until then.

### 37. A real-quote test of curve's own rule: the contango-gated VXX call spread, with two variants

*Source: the user, 2026-10-30. Their rule: no module is retired without a backtest of its own rule. They
approved keeping curve's paper unchanged and declaring this test. **Look-alikes, said out loud.** The
2026-10 history studies replayed curve on VXX's closes with a modelled mark path; the modelled `control`
and `noflip` lost after costs and the modelled `hook` could only lose its costs (`research/history-studies-2026-10-b.md`).
A separate replay at recorded credits, held 20 sessions, put the $2 width slightly ahead. Both used
modelled option prices; this is the first test on real end-of-day quotes. **Seen before declaring:** those
aggregate verdicts and the module's own paper record (a handful of sessions, three arms). No real-quote
outcome of any arm has been read. `hook` is retired (it never fired) and is not tested.*

- **Question:** run exactly as curve runs it, on every session the gate allows, does the VXX call credit
  spread make money per trade after fees and slippage? And do two changes to its exits and its width
  make it do so where the base does not?
- **Where the edge would live:** **premium (the term-structure roll yield) and execution.** VXX decays in
  contango, so the underlying drifts down and a short call spread sells that drift with a defined loss.
  The gate (VIX/VIX3M under 0.97) is the signal; the spread is the structure. The earlier replays say the
  signal is real and the costs eat it. **What would falsify it:** a mean net per trade at or below zero
  after costs, or one that only holds in a window without a volatility spike.
- **The arms (judged, Holm across five):**
  - **`control`, `noflip`, `near`:** as curve runs them, read from `engine.py`, `management.py`,
    `regime.py` and the deployed config (below). `noflip` is `control` without the regime-flip exit;
    `near` is `control` on a 0.40-delta short.
  - **`hold-expiry`:** `control` without the profit take and without the 7-DTE close; held to expiry,
    or out on the flip exit. **Mechanism:** costs. Each early close pays the exit spread, and VXX's wing
    spreads run near half of mid. Most spreads expire worthless, so holding avoids that cost on most
    trades, at the price of exposure to a late spike, which the worst trade, the drawdown and the
    assignment count measure.
  - **`wide5`:** `control` at $5 wide. **Mechanism:** VXX's option costs are close to fixed dollars a
    leg, so a wider spread's costs are a smaller share of its credit and of its max loss. The $2 width was
    chosen from one day's quotes (2026-10-05) and a modelled mark path.
  - **Not tested, said out loud:** a 0.90 gate (worse in the 10-05 replay); UVXY options (the same trade
    at a fair price, no cost edge); entry time of day (end-of-day quotes cannot test it); other widths
    ($1, $3, $10: a search); `hook`.
- **The rule as curve runs it** (`packages/curve`, the deployed config; every number below is the
  config's, none is chosen here):
  - **Gate:** the day's VIX/VIX3M ratio under `contango_max` 0.97. A missing ratio is a refusal
    (`regime_unmeasured`), never an entry.
  - **Expiry:** the monthly-cycle Friday (holiday-shifted back) inside 25 to 60 days, the one nearest
    35 (`clock.target_expiration`). No candidate is a refusal.
  - **Short:** the call above spot whose delta is nearest `short_delta_target` (0.30; 0.40 in `near`).
  - **Wing:** the lowest listed strike at or above the short plus the width ($2; $5 in `wide5`).
  - **Quotes and refusals,** applied in the module's order:
    - a leg quote is usable when its ask is above zero and its bid is not above its ask
      (`core.streamcache.usable_quote`);
    - the short leg is refused when its spread exceeds 30% of mid;
    - the wing is refused only when its spread exceeds 30% of mid and also $0.25;
    - the entry is refused when its net credit after entry costs is under 10% of max loss
      (`min_net_credit_to_max_loss`, with quantity 2). The percentage-of-width floors are not applied
      because the deployed config declares the net floor;
    - no strike with a delta, no wing strike, or no chain, are refusals with their own reasons.
  - **Size and holding:** quantity 2, one open position an arm. Within a session curve enters first and
    manages second, so a close frees the slot for the next session's entry.
  - **Exits** (`management.evaluate`, in this order, then the exit-spread gate):
    - `close_dte`: 7 or fewer calendar days to expiry;
    - the **flip:** the session's ratio at or above `contango_max`. **The code closes on 0.97, not the
      1.0 the module's CLAUDE.md and config text say;** the test follows the code and the docs are
      corrected separately;
    - the **profit take:** the cost to close at mid at or under half the entry credit;
    - an exit is refused when any leg is wider than 30% of mid and also $0.05 (`exit_spread_blocks`), and
      is tried at the next session's quotes.
- **How the test runs it,** each session `D` in the window, in date order, one arm at a time:
  1. Spot is the raw VXX close from the technicals history; the ratio is that session's VIX and VIX3M
     closes (the exchange's public files already under `~/.cherrypick`).
  2. Open positions are marked at `D`'s end-of-day chain quotes and managed by the rule above. A close is
     at `D`'s quotes.
  3. If no position is open and the gate is open, the entry is planned on `D`'s chain by `engine.plan_entry`
     itself (the module's own function, fed the stored chain), so the selection and every refusal are the
     module's code, not a reimplementation.
  4. The entry check precedes management, as in the loop, so a position entered on `D` is first managed
     on `D+1`.
- **The delta:** the stored chain has bid, ask and last, not the feed's delta or IV. Each call's IV is
  inverted from its mid by Black-Scholes at rate 0 and no dividend, and its delta is
  `engine.bs_call_delta`, the module's own fallback (`short_selected_by = delta_computed`). A strike whose
  mid is at or under intrinsic has no IV and is skipped, as a strike with no delta is in the module.
- **Costs and fills (curve's paper basis, unchanged):**
  - Legs are priced at mid. The suite's cost model is charged on top, as the paper ledger charges it:
    `cherrypick.core.fees` defaults (`tastytrade_costs` is empty in the deployed config), meaning $1.00 a
    contract to open, clearing and regulatory fees on every contract, nothing to close, and slippage of
    0.125 of each leg's spread (capped at 0.15 of its mid) on each fill. VXX carries no index exchange fee.
  - **Settlement:** a spread that reaches expiry is settled at the raw expiry-day close. The paper
    ledger's physical decomposition applies: intrinsic value, $5 for each in-the-money symbol, and the
    delivered shares disposed at the next session's open with their share-side fees
    (`core.fees.assignment_fee`, `core.settlement`).
  - **Early assignment is measured, not modelled,** as the module does. Each session a short leg's
    extrinsic value is under `assignment_exposure_tv` ($0.05) it is counted as exposed. Reported: exposed
    sessions and trades per arm, and a sensitivity that closes each exposed trade at that session's
    natural fill. The verdict is the unadjusted paper basis, an upper bound (honesty rule 2).
  - **Stress:** every fee and slippage figure at 1.5x. Reported beside it, not judged: fills at the
    natural (buying at the ask, selling at the bid) and fills at mid with no cost.
- **Splits:** VXX's raw closes jump on three ex-dates in the local technicals history, each a one-for-four
  reverse split: **2021-04-23, 2023-03-07 and 2024-07-24.** No other day in 2019-05 to 2026-10 moves by
  more than a factor of 1.6 either way. A split ex-date inside a trade ends it at the session before, at
  that session's quotes, because an adjusted contract's deliverable and strikes change (as item 29).
  Those trades are counted and are kept in the verdict; the result without them is reported. An entry
  needs a short strike above the raw close and a chain that lists the strikes the plan reads, which turns
  away a session whose chain is the adjusted series. Share-side data (the reference below) is adjusted by
  the three ratios.
- **Measured,** per arm, per trade: net dollars for the whole position (credit, less exit cost or plus
  settlement, less every fee and slippage, in separate columns: fees, slippage, settlement) and net as a
  share of the position's max loss at entry. Per arm and window: the trade count, the mean and the median,
  net per calendar year, the worst trade, and the maximum drawdown of cumulative net dollars over closed
  trades, in dollars and in units of the arm's mean max loss. Quantity is held at 2 in every arm, so
  dollars are not comparable between widths; shares of max loss are.
- **Windows** (entries; a trade is followed to its close wherever that falls):
  - **Design:** 2019-05-13 to 2022-12-30. It holds 2020-02 to 2020-04 and 2022.
  - **Holdout:** 2023-01-03 to 2026-10-28, run flat from its first session, counting only after a design
    pass. It holds 2024-08 and 2025-04. A position still open on 2026-10-28 is left out and counted.
  - The window starts at 2019-05-13 because the local VXX history has no bars from 2019-01-30 to
    2019-05-10; filling the hole is a declared limit (below), not part of this test.
- **Pass-or-fail rule,** per arm, all must hold:
  - in the design window, the mean net share of max loss above zero, with the stationary-bootstrap
    one-sided p (trades in entry order, mean block 3, 20,000 resamples, seeded) passing **Holm across the
    five arms at 0.05**. One trade is one observation;
  - positive in each design half (2019-05-13 to 2021-02-26, and 2021-03-01 to 2022-12-30);
  - still positive at 1.5x costs;
  - then the holdout's mean net share of max loss above zero. The holdout's interval is reported.
  - **Minimum trades:** an arm with fewer than 30 closed trades in a window has **no verdict** for that
    window, and a half with fewer than 10 is not read. A no-verdict from refusals is stated as such, is
    not a fail, and means that arm's holdout is not read. `noflip` and `control` share every trade until a
    flip fires, so `flip_divergence_count` is reported beside the pair as their real difference.
- **Reported, not judged:** the refusal rate and the refusals by reason and year (below); the worst
  trade; the arm with each pre-declared episode removed; natural-fill and no-cost mean; the exposure
  counts; the sensitivity without the split-ended trades.
- **Rival explanations, each with its check:**
  - *One spike decides (2020-03, 2024-08):* both episodes are inside a window, so a pass cannot be
    "no spike in the sample". Each arm's trades open during 2020-02-19 to 2020-04-30, 2024-07-31 to
    2024-08-30 and 2025-04-01 to 2025-04-30 are listed with their nets and the mean is reported with
    them removed. A verdict that turns on one of them is called that.
  - *Refusals differ at the close from 10:00 to 10:30:* curve enters in the morning and the stored quotes
    are the day's last. The refusal rate by reason is reported against paper's (the share of sessions with
    the gate open and no fill, from `curve_entry_attempts`, read when the study runs). **A sample check:**
    one session in every 25 of the sessions the gate allows has the target expiry's chain fetched at
    10:00 to 10:30 from the intraday chain store, and `plan_entry` is run on it. Reported: how often the
    refusal and the strikes differ from the close's, and the vendor's own delta against ours on the
    short. Not judged. If the morning refuses much more or less often than the close, the verdict says
    how far it can be carried.
  - *Splits:* above, with the split-ended trades kept and removed.
  - *The signal without the spread:* gated short VXX shares are the reference. Short at the close of the
    session after a close with the ratio under 0.97, flat otherwise, close to close on the split-adjusted
    series, 0.05% a side, no borrow, no dividends. CAGR, drawdown and worst day per window, reported next
    to the arms. If the shares make money and the spreads do not, the cost is the structure's.
  - *Costs read too kindly:* the 1.5x stress is in the rule; the natural fill is reported.
  - *The Holm family is too narrow:* four of the five arms share the gate and most of their sessions, so
    the correction is conservative. It is kept.
- **Minimum detectable effect (B12):** recorded in the local result before the holdout is read: each arm's
  design standard error of the mean and the mean it would need for the bound to clear zero. With a few
  dozen trades whose outcomes run from small wins to a full loss, the standard error is several points of
  max loss, so only a mean well above the modelled replay's reading is detectable. **A fail reads "no edge
  that large", not "no edge".**
- **Declared limits (B11):**
  - end-of-day quotes: curve enters from 10:00 to 10:30 and acts on 60-second marks, so entry, profit take
    and flip are read once a day, and a profit take is found a session late;
  - delta and IV are ours, not the feed's;
  - the gate reads the day's closing ratio; the loop reads it at the entry tick (the 27 recorded paper
    sessions matched the close within a few hundredths);
  - early assignment is measured, not modelled, so the result is an upper bound;
  - ETN risks (the 2022 creation halt, issuer risk) are not modelled;
  - the local VXX history has no bars from 2019-01-30 to 2019-05-10 (about 72 sessions), so they are out;
  - no more than about 90 monthly expiries, so the design holds few trades.
- **Settled with the replay, before the history was fetched (2026-10-30):** none yet. Anything found
  while building the replay is written here before the first result is read.
- **Data:** the licensed end-of-day chain store (`eod_chains.db`), daily paths for the monthly VXX expiries
  from 2019-06-21 to 2026-12-18, each from the first session it can be the target to its expiry (or the
  last stored session). Fetched by research-queue `fetch-chain-paths` rows, not by hand. The sample check
  uses `fetch-intraday-chains`. Spot from the technicals bars, ratio from the public index files. The
  replay is `packages/backtest/scripts/curve_item37.py`, run as `item37/plan`, `item37/fetch-chain-paths`,
  `item37/fetch-intraday` and `item37/study`. Results are derived from licensed data and stay under
  `~/.cherrypick/data/backtest/results/research/item37/`; this plan records the verdict without figures.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/curve_item37.py`):**
  - The replay calls the module's own entry planner, management, exit-spread gate, costs, assignment
    and expiry code; it reimplements none of them. Each arm is the module's defaults with its one
    change; `hold-expiry` keeps the flip.
  - Each session: when flat, entry is tried first, then a position from an earlier session is managed,
    so a position entered on a session is first managed the next one.
  - An entry the session before a split is refused; a split on the next session closes the trade at
    that session's quotes, ahead of the other exits and the spread gate, at the last priced quotes
    (flagged) if that session has none. A chain on the adjusted basis is refused.
  - On the expiry day a position settles at the raw close and no exit is tried; in-the-money legs
    deliver shares, disposed at the next session's open.
  - The bootstrap p is the add-one share of resamples at or below zero; an arm without 30 trades
    takes p = 1 in the Holm family of five. A half under 10 trades is not read. The holdout is run only
    for an arm that passed the design.
  - The gated short-share reference is short at a close with the ratio under 0.97, held to the next
    close, 0.05% a side on a change. Net by year groups by entry year.
- **Decides:**
  - **A pass:** that arm continues in paper as curve's base, proposed for a declared boundary (a width,
    exit or delta change is measurement-affecting). If more than one passes they are all reported and the
    user picks; `control` stays unless a variant's design mean is higher.
  - **A fail or no verdict:** curve stays as it is in paper, unchanged, and this section is the evidence
    the retirement rule needs. Retirement stays the user's decision.
  - Curve's paper config is not changed while this item is open.

### 38. The calendars module's own rule at real quotes: does the weekly SPY double calendar earn after costs, entered Monday or the Friday before?

*Source: the user, 2026-10-30. Their standing rule is that no module is retired without a backtest of
its own rule; this is calendars'. They approved it with calendars' paper loop kept running unchanged.
The module is a forward exit-parameter experiment, so its paper ledger answers "which exit is least
bad"; it has never been asked whether the entry it holds every week, with the best of those exits,
earns anything after costs. **Published mechanism the Friday arm tests:** Jones and Shemesh (2018,
Journal of Finance, "Option Mispricing around Nontrading Periods") find option returns lower over
weekends, with little effect in S&P 500 index options. A calendar is short the front week and long
the back, so a weekend of differential decay is the thing the Friday-close entrance would own and the
Monday entrance forgoes; the paper's index-option null is the reason to expect SPY to show little,
and the test is whether it does. **Look-alikes, said out loud.** (1) The module's own read-side
exit-policy table (`exit_policies.py`), which replays a Friday-noon exit, profit targets, stops and
the strike-touch close over `path`'s recorded marks in paper; it has ranked exits, never the entry's
sign. (2) The advisor's paper experiments on a noon exit (`time_exit: fri_noon`, concluded by advisor
kill and removed from the bounds on 2026-10-15): the `noon-friday` arm below is that exit again,
at real quotes over years rather than a few paper weeks, not a new idea. (3) Step 0 of the time-spread
plan scored the retired calendars and found nothing that made money; it was a modelled read, not this
module's rule at real quotes. (4) Item 31 (the earnings module) and item 35 (bwb) are the same kind
of study for other modules and share this item's fetcher and fee code. **Seen before declaring,
honestly:** the paper ledger since 2026-08-24, whose outcomes the coordinator read on 2026-10-30; the
hold-to-settlement `path` arm loses in nearly every paper week, which is why `noon-friday` was
chosen, and no paper figure is used here. None of it is a holdout. No real-quote result for any arm
has been computed.*

- **Question:** does the module's double calendar earn more than zero per trade after the suite's
  costs, entered on Monday morning (`control`) or at the previous Friday's close (`friday:control`),
  and does it do so if entered only when SPY's implied volatility is low (`low-ivr`) or if it is closed
  at Friday noon instead of the last fifteen minutes (`noon-friday`)?
- **Where the edge would live:** a **risk premium and a decay differential at once**. A calendar sells
  the front week's time value and buys the back week's, so it earns when the front decays faster than
  the back and spot stays near the strikes. The strikes sit about 0.85 expected moves either side, so
  the structure is a bet that the week is quieter than the straddle priced, and that the term structure
  is not already pricing the difference. The Friday arm adds a **calendar effect** (the weekend's
  decay, the published mechanism above). `low-ivr` is a **selection signal**: a calendar is long the
  back week's vega, implied volatility mean-reverts, so an entry when it is low gives that vega a
  tailwind and one when it is high fights it. `noon-friday` is **payoff shaping and timing**: the
  short legs' gamma is steepest in Friday's last hours near the short strikes, so an earlier close
  avoids the steepest part of the path (its price is the extra spread paid at noon on the long legs and
  the theta given up). **What would falsify it:** a mean net per trade of zero or less after costs in
  a half; or a positive mean that lives in a few big-move weeks; or a gate or an exit that helps only
  because it was chosen after the result.
- **The rule, from the module's own code** (`clock.py`, `engine.py`, `management.py`, the deployed
  config):
  - **Week and expiries.** The entry session is the week's Monday (the next trading day of that week if
    Monday is closed). Front (short) legs expire on the week's last trading day; back (long) legs on
    the first trading day of the following week. The ordinary week is tagged `dc_4_7`
    (`dc_7_10` for the Friday arm). The module never pools tags; **judged here: ordinary-tag weeks
    only** (`dc_4_7` for the Monday arms, `dc_7_10` for the Friday arm). Holiday-shifted weeks
    (`dc_3_6`, `dc_4_8`, Thursday fronts) are counted and reported, not judged and not fetched.
  - **Expected move and strikes.** `core.structures.expected_move` from the front expiry's ATM call and
    put mids with the 0.85 factor; put strike at spot less the move, call strike at spot plus it, each
    the strike quoted on **both** expiries nearest the target (`engine.plan_entry`). A side whose debit
    (back mid less front mid) is zero or less refuses the week (`non_positive_debit`); no common
    strike refuses (`no_intersection_strike`); no ATM quote refuses (`no_em_quotes`). One lot of each
    side (the double is two positions).
  - **Entry time.** Monday arms: the first bar from 10:00 ET whose chain meets the entry rules, through
    12:15 (the module retries each tick to the window's end; at real quotes the 10:00 bar will almost
    always pass). Friday arm: the first passing bar from 15:50 to 16:00 on the previous trading day,
    **only after** that session's Monday-regime exits are done (the module's state gate; the replay
    enforces it by order: the exit marks are fixed before the Friday entry bar is read).
  - **Exits.** `control`: every leg closed in the window 15:45 to 15:55 on the front expiry, each bar
    gated by `core.spreadbook.exit_spread_blocks` (a leg is too wide only when wide in percent,
    over 25% of mid, **and** in money, over $0.05, per leg); a window with no passing bar falls through
    as in the module: shorts settle, longs are sold at the Monday disposition (09:45, bars to 09:55).
    `path`: nothing closes; shorts settle on the Friday close, longs are sold at the Monday
    disposition. `friday:control` and `friday:path` close the same way on the same expiries.
  - **Ex-dividend weeks.** A week with a declared SPY ex-date in `[entry session, back expiry]`
    (Friday arm: from the entry Friday) is skipped, as the module skips it. The historical dates are
    declared from the issuer's distribution schedule and written to the run card before any fetch
    (see the open choices in the plan step); they are never computed.
- **The arms judged (four; Holm across four).**
  - `control`: the Monday entry above, all legs closed in the Friday window.
  - `friday:control`: the Friday-close entry above, all legs closed in the following Friday's window.
    Its strikes are its own (the module's design: a seven-day expected move at the Friday close), so it
    is judged on its own mean. Reported beside it, not judged: the difference to `control` on the
    weeks both traded (the two skip different weeks, so no surface assumes a match), and the module's
    paired-debit read, the Monday-moment price of the strikes the Friday arm bought, which needs no
    extra request (the Monday bar is already fetched).
  - `low-ivr`: `control`, entered only when SPY's 30-day at-the-money implied volatility is in the
    lowest third of its trailing range. **The reading, declared:** each Friday at the 15:55 bar (known
    before Monday), the two standard monthly expiries bracketing 30 calendar days give the vendor's
    at-the-money implied volatility (call and put mean at the strike nearest spot), interpolated in
    total variance to exactly 30 days; the **rank** is (reading less the trailing minimum) divided by
    (maximum less minimum) over the trailing 52 weekly readings (the same 252-session window at weekly
    sampling, a declared saving: daily readings would add about 5,000 requests); entered when the rank
    is **at or below one third**, one threshold, no other run. A week with a missing reading is
    refused as the live module would refuse an unmeasured regime. Reported beside it: the same rank
    from the public 30-day volatility index (zero requests), and the agreement of the two.
  - `noon-friday`: `control`'s entry; every leg closed at the first passing bar from 12:00 ET on the
    front expiry's day, the same gate, falling through to the `control` window if no bar to 12:10 passes.
  - **Reported, not judged (recording arms):** `path` and `friday:path`, with settlement and the
    delivered shares' disposal as below.
  - **Not included, said out loud.** Other strike distances (a search over a parameter the module
    does not vary); event skipping around Fed days, CPI or earnings (there is no clear sign for a
    calendar: a long back week gains from a vol rise, a short front loses from a move, and the sign
    depends on which dominates); the read-side grid's profit targets, stops, strike-touch and
    Thursday-close exits (they need the whole week's path, which this fetch does not hold, and they stay
    a forward paper question); the advised twins (they cannot arm in a replay).
- **Data.** Everything comes through the intraday chain fetcher built for item 31
  (`packages/backtest`: `intradayfetch.py`, `fetch-intraday-chains`, store `intraday_chains.db`,
  client `ThetaDataClient.chain_window`, already registered in `stores.STORES`). A request is a symbol,
  a session, an expiry and a window; SPY, one request returns every strike and both sides at each bar
  with the bid, ask, delta, implied volatility and the underlying's price. Per fetched week:

  | request | session and expiry | window |
  |---|---|---|
  | Monday entry, front | entry session, front expiry | 10:00 to 12:15, 15-minute bars (10 bars) |
  | Monday entry, back | entry session, back expiry | the same |
  | Friday noon, front and back | front expiry's day, each expiry | 12:00 to 12:10, 5-minute bars |
  | Friday close, front and back | front expiry's day, each expiry | 15:45 to 15:55, 5-minute bars |
  | Monday disposition (`path`, and any fall-through) | back expiry's day, back expiry | 09:45 to 09:55, 5-minute bars |
  | Friday entry, front and back | previous trading day, each expiry | 15:50 to 16:00, 5-minute bars |
  | 30-day reading, the two bracketing monthlies | previous Friday, each | the 15:55 bar |

  That is 11 requests a week. **The bar choice, stated:** the judged Monday entry is the 10:00 bar (the
  first bar the module's window opens on); the 10:30, 11:30 and 12:00 bars of the same request are
  reported as sensitivities at no extra request. The 16:00 bar of the Friday window may not exist;
  the 15:50 and 15:55 bars are the judged ones and a request with no 15:50 or 15:55 bar is counted by
  reason. Settlement spot is the official SPY close (broker daily bars first, the history's end-of-day
  file as the cross-check, differences reported); the 15:55 bar's underlying is the sensitivity.
  Other inputs: the public 30-day volatility index file, the declared ex-dividend dates, the paper
  ledger (validation only), `cherrypick.core.fees` and `core.structures`.
  - **Window start, found not assumed.** The structure needs a Friday and a following-Monday SPY
    expiry in the same week. Monday and Wednesday SPY expiries are believed to date from somewhere
    between 2016 and 2022; this is **not verified**. A listing step (one expirations call a year, about
    11 calls, counting nothing else) finds the first Monday for which both exist in the vendor's
    history; the start **S** is that Monday, written to the run card before any chain is fetched. A
    **coverage pilot** then draws 40 weeks by a seeded hash of the date (never by outcome), across the
    years from S, and fetches their 11 requests; the declared rule is that S moves to the first year
    from which **every** later year has at least 90% of the pilot's requests complete (rows at the
    needed bars, with delta, implied volatility and the underlying present), and the study runs on
    that one basis, never mixed. The pilot reads row counts and bar presence, never a price into a
    result. It also tests the 15-minute interval and the 16:00 bar.
  - **Request count and time.** About 42 judged-candidate weeks a year (52 less holiday-shifted weeks,
    ex-dividend weeks and Good Friday), 11 requests each, plus the 52 weeks of warm-up readings (104
    requests), plus about 10% for retries and refusals.
    - **If S is September 2016** (the optimistic reading): about 424 weeks to the week of 2026-10-19,
      4,660 requests, 4,800 with warm-up, about **5,300** with retries. At the pace item 31's smoke test
      saw (about 0.4 to 1.0 seconds a request) that is **35 minutes to 1.5 hours**, in the research
      queue, holding the one vendor session (nothing else may use the options history meanwhile).
    - **If S is May 2022** (the pessimistic reading, with item 35's store): about 186 weeks, 2,050
      requests, 2,150 with warm-up, about **2,400** with retries, **16 to 40 minutes**. This window
      cannot meet the minimum below, so the study would read no verdict; it is stated now so that is
      not a surprise.
    - Rows: strikes are bounded either side of spot as the minute store does (50), about 200 rows a
      bar-chain; about 43 bar-chains a week, about 8,600 rows a week, about 3.8 million rows over ten
      years. Unbounded, about five times that.
    - The exact count and the pace replace these figures after the listing step and the pilot's first
      20 requests.
  - Everything fetched and derived stays under `~/.cherrypick/data/backtest/results/research/item38/`;
    this plan records the verdict without figures. The study is a new script
    (`packages/backtest/scripts/calendars_item38.py`), run as `item38/plan`, `item38/pilot`, `item38/fetch`,
    `item38/validate` and `item38/study`, queued as research-queue rows.
- **Fills and costs: the paper ledger's basis,** so the replay and the paper check read the same fills.
  Each opening and closing leg at mid plus slippage of 12.5% of its quoted spread, capped at 15% of
  mid (`core.fees` default, calendars' config sets no override): that is 25% of the way from mid to the
  natural side. Fees from `engine.entry_cost` and `engine.close_cost` (`core.fees.spread_entry_cost`
  and `spread_close_cost`: SPY carries no index exchange fee), the $5 settlement event per in-the-money
  symbol (`ic_expire_fee`), and for `path` the physical-settlement terms below. **Verdict basis:
  this one.** Stressed (the pass must survive): **1.5 times all modelled costs** (fees and slippage
  together). Reported, not required: halfway to the natural side (25% of the spread, uncapped, twice
  the paper's slippage), the natural side, and mid with no slippage.
  - **The spread gate and the strike window,** applied to the stored quotes as the module applies
    them. Entry: `strike_window_pct` 0.04 admits only strikes within 4% of spot into the entry
    snapshot; the module has **no** spread gate at entry (its gate acts on exits), so an entry leg
    wider than 25% of mid is counted and reported, not refused. Exit: a leg wide in percent and in
    money blocks that bar; the next bar in the window is tried; none passing means the fall-through
    above. Stored quotes have no age; the module's quote-age test (300 seconds) cannot bind and its
    absence is a stated limit, kinder than a cache.
  - **Settlement (`path`, `friday:path`, and a fall-through).** SPY is physical: an in-the-money short
    hands over 100 shares per contract at the Friday close; the shares are booked at the settlement
    spot and disposed at the Monday 09:45 bar's underlying, with the module's share-disposal costs and
    the $5 event (`engine.assignment_from`, `core.fees.assignment_fee`); the long legs are sold at
    the Monday bar's quotes through the close cost. Calendars' dividend skip stands in for early
    assignment, as in paper.
  - **Refusals.** Refused weeks are not trades, as in paper. Counted by reason (`no_em_quotes`,
    `no_intersection_strike`, `non_positive_debit`, no usable bar, ex-dividend, calendar shift), by
    year and by arm; exits that fell through counted by arm and year. **Compared with paper's:** the
    paper ledger's skipped-week reasons since 2026-08-24 (its first Monday took no position on a
    stale cache) are tallied by the same names. The replay has real minute-stamped quotes, so
    feed refusals (`no_fresh_quotes`) have no counterpart and the comparison is on the reasons that do:
    the debit and strike refusals and the exit-gate fall-throughs. A rate that differs by more than
    5 points between the halves, or is highest in the worst years, is reported with the result.
- **Measured,** per trade (one week of one arm: the double, both sides, one lot each): net dollars in
  columns that add up: gross at the entry and exit marks, entry fees, entry slippage, exit fees, exit
  slippage, settlement and share-disposal costs, and the net. Per arm: the mean, its week bootstrap,
  the win rate, the worst trade, the largest five losses, net by year and by quarter, and the entry
  debit (so net is also reported as a share of the debit; SPY roughly tripled over the window, so the
  dollar size of a lot differs by year and the share is the scale-free check, **not scaled**).
- **Windows** (S per the listing step and pilot; end: the week of 2026-10-19, whose Monday
  disposition falls on 2026-10-26; the week of 2026-10-26 is not included):
  - **Holdout:** entries 2024-01-02 to 2026-08-21 (about 105 judged weeks), run after the design
    whatever it shows, counting only after a design pass.
  - **Design:** S to 2023-12-29. Halves: at the median judged week, the date written to the run card.
  - **If S is after 2019-12-31,** the split moves before any quote is read to design S to 2024-12-31
    and holdout 2025-01-02 to 2026-08-21 (about 75 weeks), so the design is as long as the history
    allows; the minimums below then decide whether there is a verdict.
  - **The paper ledger** (entries from 2026-08-24, to the week of 2026-10-19) is used **for
    validation of the replay's entries only**, since it is not a clean holdout and its outcomes have
    been read. Rule: the same expiries, and on at least **75% of the overlapping Monday weeks and of
    the overlapping Friday weeks** the same strikes on both sides and each side's debit within $0.10
    (the paper's 30-second tick against a 15-minute or 5-minute bar moves spot; the strike is the
    check, the debit the tolerance), else the study stops and the replay is fixed first. With about
    ten Monday weeks and seven Friday weeks this is a coarse check and is said to be one; the entry
    bar nearest the paper's recorded entry time is also run and reported. Exit and
    settlement agreement on those weeks is **reported, not gated**, and nothing in the replay reads a
    paper outcome.
  - **The check split into rule and feed (2026-11-01, the user's decision, before any arm was read).**
    The first `item38/validate` read 5 of 6 Monday weeks and 3 of 5 Friday weeks:
    - The two Friday misses were a put strike flipped at the half-dollar by a spot 20 and 34 cents
      off paper's.
    - The Monday miss had paper's strikes but a put debit of 0.18, against 0.42-0.45 on every replay
      bar.

    Each regime now gates on two parts, at 75% of its weeks, at the bar nearest paper's entry time:
    - **Rule:** paper's own entry spot and expected move, through the module's strike choice on the
      store's listing, give paper's strikes.
    - **Feed:** the store's spot is within $1.00 of paper's (about one listed strike).

    The full agreement (the replay's own strikes, each debit within $0.10) is reported, not gated. The
    $1.00 bound was set after reading those gaps. On the real inputs the rule matches 6 of 6 and 5 of 5
    weeks; the feed gaps run from 0 to 70 cents, all inside the bound.
  - **Minimum weeks:** 150 judged weeks per arm in the design window (50 for `low-ivr`) and 60 in the
    holdout (20 for `low-ivr`). Fewer is no verdict for that arm. If S is September 2016 the design
    holds about 290 weeks; `low-ivr` about a third of that.
- **Pass-or-fail rule,** per arm (four tests), all in the design window:
  - the mean net per trade above zero, with a one-sided bootstrap p resampling **weeks** (one trade per
    arm per week; 2,000 resamples, seeded) and the lower bound of the 95% interval above zero,
    **Holm across the four** at 0.05;
  - the mean net positive in each time-half;
  - still positive at **1.5 times the costs**;
  - still positive with the five worst weeks removed;
  - `noon-friday`: the mean net also above `control`'s on the same weeks (paired, one-sided p under
    0.05);
  - `low-ivr`: the mean net also above the mean of `control` on the weeks it did **not** enter
    (two-sample, week bootstrap, one-sided p under 0.05); a `low-ivr` that is positive but not above
    those weeks is recorded "pays, not for the gate" and means `control` itself is the thing;
  - `friday:control`: no pairing is required; the difference to `control` is reported;
  - then, in the holdout, read once: the mean net above zero and, for `noon-friday` and `low-ivr`,
    above their comparators.
  - **Reading a partial pass.** An arm passing while `control` fails is recorded as that arm only;
    `control` failing and `friday:control` passing is recorded as the Friday entry only.
- **Rival explanations, each with its check:**
  - *One regime (a single volatility regime, a trending decade):* both time-halves, then the holdout;
    net by year and by calendar quarter; the result with each calendar year removed in turn (the
    worst two reported); the low-rank weeks counted by year for `low-ivr`.
  - *A few big-move weeks decide the mean:* the five-worst-weeks removal in the rule; the share of net
    lost in the worst 5% of weeks reported; the win rate beside the mean (a calendar wins small and
    loses on a move).
  - *The intraday bar choice:* the 10:30, 11:30 and 12:00 entry bars, the Friday entry at 15:50 and at
    15:55, the exit at each bar of its window, all reported as sensitivities of the same weeks; the
    sign must not depend on a bar the module did not name. The first-passing-bar entry is the judged
    one.
  - *The module's own exit-policy replay (`exit_policies.py`):* it already derives `control`, the
    Friday-noon exit and `path` (`expiry-longs-mon`) through the live cost stack and validates itself
    against the recorded arms to the cent. **Reused if it fits:** the replay builds week records
    in the shape `week_data` returns, from the stored bars (ticks at the fetched bars only), and calls
    `derive` for the three policies that need no other tick (`control`, `time-fri-noon`,
    `expiry-longs-mon`) and `validate_against_control` against a paper week to confirm the code reads
    it the same way. If `derive` cannot be fed without the ledger, its pure helpers
    (`_close_roles`, `_settle_shorts`) are reused and the validation is the cent check on the paper
    overlap weeks. A second derivation of the same rule would drift where nothing could see it.
  - *Model against real fills:* quotes are real, and the same-date paper entries validate them; the
    stresses above and the natural side bound what fill quality alone can do. Early SPY Monday
    expiries were thin, so the back leg's spread by year is reported and a mid-fill result in
    those years is not read as a fill.
  - *The entry quote is stale or one-sided:* a bar with a zero bid or ask on a needed leg is a usable
    bar only if the module would price it (`mid` from a two-sided quote); counted by year.
  - *Selecting the Friday arm's strikes by a seven-day move:* the paired-debit read at the Monday
    bar isolates what each entrance paid for the same strikes; reported beside the judged mean.
  - *The signal chosen by looking:* one threshold (one third), one reading declared; the public-index
    rank beside it; no other threshold is run.
  - *Dividend skips bias the sample:* the skipped weeks (about four a year) are the quarterly
    expirations; the judged population is ordinary weeks and says so, the same as the module's.
  - *Multiple comparison:* four tests under Holm; the sensitivities are reported and none is judged.
- **Minimum detectable effect (B12).** Holm over four puts the first test's bar at a one-sided p of
  about 0.0125 (z about 2.24). The trade-to-trade spread is an **assumption** until the design
  window's own replaces it before the holdout is read: per-week net standard deviation of one double
  about $90, weeks independent (one trade per arm a week). On those, 290 design weeks detect a mean of
  about **$12 a trade** at the Holm bar (about $9 unadjusted, and about **$16** at 80% power at the
  Holm bar); `low-ivr` with about 95 weeks about **$22** (about $29 at 80% power); `noon-friday`'s
  paired gap, with a smaller spread on the difference, is detected if larger than about $8 (an
  assumption: the paired spread is taken as half the unpaired). A fail reads "no edge larger than about
  $15 a trade", which is smaller than the calendar's costs, a figure that depends on the debit (the
  costs are the second number to read it against). If S is later and the design shorter, the same
  formula gives the larger figure the run card records.
- **Name split (B9):** does not apply (one underlying).
- **Declared limits (B11):**
  - Bars, not the module's 30-second cache ticks; the Monday entry is read at 15-minute bars and the
    Friday windows at 5 minutes.
  - The vendor's delta and implied volatility are used only for the `low-ivr` reading and the
    delta in reporting; the module's entry rule needs neither.
  - Calendars before the weekly structure existed on both expiries cannot be built; the start is the
    listing step's, not chosen.
  - Early assignment is not modelled (the module does not model it either; a skipped week stands in
    for ex-dividend risk, a real-money module would need the live prerequisites in the module file).
  - Settlement is the official close, the paper's is the last cached trade, so replay is nearer the
    live basis.
  - SPY's level changed about threefold, so a lot's dollar size differs by year; reported by year and
    as a share of debit, not scaled.
  - Weekly sampling stands in for 252 daily readings in the IV rank.
  - The historical ex-dividend dates are declared from the issuer's schedule and are only as good as
    that declaration.
- **Settled with the build, before the first read (2026-10-31, `packages/backtest/scripts/calendars_item38.py`):**
  - **The trim check is judged both ways.** Removing the five worst weeks can only raise a mean, so on
    its own it can never fail; the check that shows a mean living in a few big weeks is the five best
    removed. Both are judged; the best-removed one is the one that bites.
  - The start is found by a one-bar probe of each Monday's front and back expiries (a vendor call, so
    run as a fetch row), then a 40-week pilot sets the first year from which every later year is at
    least 90% complete. Chain requests carry a 50-strike range; item 31's files are unchanged.
  - The implied-vol rank is a weekly series fetched from 52 weeks before the start; a rank needs 45 of
    52 readings and the current one. The bracketing monthlies are the third Friday (the session
    before if a holiday), the lower 1 to 30 days out.
  - Weeks, strikes, the paired debit, costs, share delivery, the exit gate and the exits are the
    module's own (`exit_policies.derive` on week records in its own shape). The exit gate acts on the
    whole structure. A Friday entry may use only bars after the prior week's control exit.
  - Settlement closes are the broker's daily bars where they reach, the local history before. Weeks
    that cannot be resolved are counted and dropped, never read as zero. `study` refuses until the
    replay's entries match paper's.
- **Decides** (the user decides everything about retirement and live; this item only supplies evidence):
  - **An arm passes:** that arm continues in paper as calendars' base, a paper check begins from a
    declared boundary (`dc_4_7` and `dc_7_10` still never pooled), and calendars' paper config is
    changed only at that boundary. No live prerequisite in the module file is touched; a pass makes
    the arm *eligible to be considered*.
  - **Every arm fails or has no verdict:** the evidence the user's rule needs before any retirement
    decision is in hand (the real-quote record of the module's rule, arm by arm, with the minimum
    detectable effect and the weeks that decided it), and retirement stays the user's. Paper keeps
    running meanwhile, unchanged.
  - **Only `noon-friday` passes:** recorded as the exit only, the finding the module's grid already
    carries (a Friday-noon row) confirmed or refuted at real quotes, over years.
  - **Only `friday:control` passes:** recorded as the Friday entrance only, and Jones and Shemesh's
    weekend effect found in SPY where the paper found little in the index.

### 39. The contango module's own rule on real daily prices: the switch, a 9-day exit and a realised-volatility gate

*Source: the user, 2026-10-30. The rule: no module is retired without a backtest of its own rule. The
user approved keeping contango's paper running unchanged and declaring this backtest, with these two
variants. **Seen before declaring, said out loud.** `scripts/contango_replay.py` ran over SVXY and SHV
from 2018-03 to 2026-10 before the module was built (2026-10-05), and its aggregate table (CAGR,
maximum drawdown, switches, at 2 and at 10 bps a side, for `control`, `flipexit` and holding SVXY) is
in the module's CLAUDE.md. It was exploratory: the 0.97 and 1.0 thresholds were chosen having seen it,
it was never a declared test, it had no holdout (its span covers both windows below) and no stress
beyond the 10 bps line. So for `control`, `flipexit` and the SVXY baseline the holdout below is not
clean; the clean checks are paper (from 2026-10-06, untouched) and, for the two new arms, which have
never been run, the holdout. The same aggregate table is why the return floor below is a live
question for `control` at 10 bps rather than a formality. Also seen: the stored coverage (counts of
sessions and dates, no return or outcome). **No outcome of any arm below has been computed under this
declaration.***

- **Question:** does contango's own rule, holding SVXY while VIX/VIX3M is below 0.97 and SHV
  otherwise, earn a better risk-adjusted return than holding SVXY, once switching costs are paid? And
  does either of two declared changes to the exit do better than the rule as run?
- **Where the edge would live:** **premium, timed by a regime filter.** SVXY (-0.5x short VIX futures)
  earns the roll yield while the curve is in contango and gives it back, with interest, when the curve
  inverts. The gate claims to sidestep the inversions at the price of the quiet days it sits out. The
  edge is the *avoided loss*, not extra return, which is why the judgement is risk-adjusted. **What
  would falsify it:** the gate's Sharpe ratio is not above holding SVXY's, or it is only above in one
  crash, or the return it gives up exceeds 3 points a year. The 2026-10-05 notes are the prior: the gate
  bought drawdown, not return.
- **Look-alikes:** curve (the same signal on VXX call spreads; costs take about half the credit);
  the `/VXM` plan (`research/vxm-plan.md`, CFE settlements, awaiting the user's decisions, not built);
  item 26-27 (a leveraged-fund rule with a long-hold problem, the same family of funds).

#### The arms (four judged, Holm across them)

Rules are the module's own (`regime.target_state`, `replay.run`), not restated from memory; the script
imports them. A decision is a state, SVXY or SHV; `control` and the gates are stateless, `flipexit`
holds through the band.

| arm | holds SVXY when | otherwise |
|---|---|---|
| `control` | VIX/VIX3M < 0.97 | SHV |
| `flipexit` | VIX/VIX3M < 0.97 to enter; stays in until it reaches 1.0 | SHV |
| `vix9d-exit` | `control`'s test holds **and** VIX9D/VIX < 1.0 | SHV (both conditions must clear to re-enter) |
| `rv-gate` | `control`'s test holds **and** VIX > SPX's 10-session realised volatility | SHV |

- **Mechanisms, one each.** *`vix9d-exit`:* the 9-day index reacts to a shock before the 30-day one
  does; the front of the curve inverts first, so the exit can come a session or two earlier than the
  30-day ratio's. *`rv-gate`:* SVXY earns the variance premium (implied over realised). When
  realised volatility runs above implied, the premium is negative whatever the curve's shape.
- **Definitions that need a rule.** *Realised volatility:* the sample standard deviation of 10
  daily SPX log returns ending on the decision day's close, times the square root of 252, times 100,
  in volatility points beside VIX. Strict greater-than in the gate, no margin. *VIX9D/VIX:* both at
  the same close, strict less-than 1.0. The gates add no state: a day either clears them or not.
- **Not included, said out loud.** Other ratio thresholds (a search the sample cannot afford under a
  Holm of four); the `/VXM` plan (another instrument); leveraged short-volatility funds (borrow, and
  worse risk-adjusted in the 2026-10-05 notes); SVIX (-1x, replayed worse).

#### The baselines

- **`hold-svxy`:** SVXY bought on the first session and held, one side of cost. The comparison every
  arm is judged against.
- **`hold-shv`:** SHV held; reported, not judged. Excess return over the T-bill is measured against
  SHV's own total return, so an arm sitting in SHV earns an excess of zero by construction.

#### Measured

Daily, for each arm and baseline, in each window and half: the Sharpe ratio (mean daily return in
excess of SHV's, over its standard deviation, times the square root of 252), the CAGR, the maximum
drawdown, the Calmar ratio (CAGR over the absolute drawdown), the worst day and worst five-session
week, the share of sessions in SVXY, the number of switches, the **whipsaw count** (a switch followed
by the opposite switch within 5 sessions), and the costs paid as points a year. Each arm's difference
from `hold-svxy` is a paired daily series.

#### Fills and costs

- **The decision is approximated by the close.** The module reads the ratio at 15:50 and fills inside
  an 8-minute window; the replay reads the close's ratio and fills at the close, as
  `cherrypick.contango.replay` does. Reasons: the daily index files carry no 15:50 print, the
  stream cache has no history before 2026-10-05, and the module's own replay is the one the paper loop
  is validated against (`contango_replay.py --validate`). **What is lost:** the close can sit on
  the other side of a threshold from 15:50's reading, and it uses ten minutes of information the module
  did not have. Two handlings: the **lag clause** below (the prior close's ratio, same-day close
  fill, which uses less information than the module had), and the validation's per-session decision
  agreement on the paper days, reported.
- **Costs:** 10 bps of NAV a side, two sides per switch, and one side to open. Judged at 10 bps;
  reported at 2 bps (the module's slippage floor). The two funds trade at a few basis points in the
  sizes this suite runs, so 10 bps is a stress, not an estimate.
- **Returns:** SVXY from the store's raw bars, split-adjusted; SHV total return with its
  distributions credited on the ex-date (the technicals store's `dividends`, as the module credits
  them). A session missing any input for an arm is skipped and counted, never filled with a zero.

#### Data

All on disk, nothing licensed, nothing fetched. Results and any derived series stay under
`~/.cherrypick/data/research/item39/`; this plan records the verdict without figures.

- **Prices:** SVXY and SHV daily bars from the technicals store (`history.db`), through
  `pmcc_shield_replay.closes(total_return=True)`, the reader `contango_replay.py` uses.
- **Indexes:** VIX, VIX3M, VIX9D and SPX daily closes from the exchange's public files in
  `~/.cherrypick/data/market-files/`.
- **Coverage, counted 2026-10-30 (no returns):**
  - SVXY has bars from 2011-10-04 to 2026-10-29 and **one split, 2024-04-11, 2 for 1** (a forward
    split, which the adjustment carries). No dividends. The 2018-02-27 change from -1x to -0.5x is a
    change of objective, not a split, so the store has no marker for it: **the start is 2018-03-01**.
  - SHV has bars from 2011-01-03 and 184 recorded distributions to 2026-10-01.
  - VIX has 2018-03 onward complete. VIX3M starts 2009-09 and has no gap in either window. VIX9D
    starts 2011-01-04. SPX is complete through 2026-10-16.
  - **VIX9D and SPX stop at 2026-10-16**, nine sessions short of VIX and VIX3M. They are refreshed
    before the study runs; if they are not, the two arms that need them end at 2026-10-16 and the
    report says so. `control` and `flipexit` need only VIX and VIX3M.
  - 2020-02-17 (Presidents' Day) is a row in the SVXY store but in none of the index files. It is
    skipped and counted as a non-session; seven session dates differ between the SVXY and SHV
    stores in all, listed by the plan step and skipped the same way.
  - Session counts, 2018-03-01 on: design 1,216; first half 586, second half 630; holdout 960 to
    2026-10-29, the last stored session (today's bar is not yet in the store).
  - **More than 1% of a window's sessions missing an input for an arm is no verdict for that arm.**

#### Windows and the pass rule

- **Design:** 2018-03-01 to 2022-12-30 (1,216 sessions), split at 2020-07-01 into 2018-03 to
  2020-06 (the 2018 fourth-quarter fall and the 2020 crash) and 2020-07 to 2022 (the recovery and
  the 2022 bear). **Holdout:** 2023-01-03 to the last stored session (2026-10-29 at drafting), read
  once, run after the design. **Paper** from 2026-10-06 is the untouched later check, read with
  `contango_replay.py --validate` and the console's `tracking`; it has no say in the verdict.
  The 2020-07-01 split is the only date that puts a different volatility event in each half; the
  crash sits in the first, the 2022 rise in rates in the second.
- **Pass rule, per arm, all at 10 bps a side, in the design window against `hold-svxy`:**
  1. **Sharpe:** the arm's Sharpe ratio above `hold-svxy`'s, with the one-sided 95% lower bound of
     the difference above zero from a stationary bootstrap of paired daily returns (mean block 20
     sessions, 20,000 resamples, seed 39, the difference in Sharpe ratios recomputed on each
     resample). The arm's p-value is the share of resamples with a difference at or below zero;
     **Holm at 0.05 across the four arms.**
  2. **Drawdown:** a smaller maximum drawdown than `hold-svxy`'s.
  3. **Return floor:** CAGR no more than 3 points a year below `hold-svxy`'s. A non-inferiority
     floor: item 27's margin was 2 points for a rule that changed an exit; this rule gives up
     exposure by design and the seen aggregates had it giving up several, so 3 is the declared
     price of the drawdown, and it is set here, before any run.
  4. **Both halves:** in each half separately, the Sharpe difference above zero and a drawdown no
     deeper than `hold-svxy`'s.
  5. **Not one crash:** with 2020-02-19 to 2020-04-30 removed from every series (sessions dropped,
     the rest joined), the Sharpe difference still above zero.
  6. **Not the close:** with the ratio (and the 9-day and realised-volatility inputs) lagged one
     session and the fill still at the same-day close, the Sharpe difference still above zero.
- **Then the holdout, read once, for the arms that pass the design, at 10 bps:** the arm's Sharpe
  above `hold-svxy`'s and the return floor met (CAGR no more than 3 points below). A holdout cannot
  overturn a design fail.
- **If more than one arm passes,** the one with the higher design Sharpe difference becomes the base
  candidate; the others are reported.
- **Minimum detectable effect (B12), an assumption, not an outcome.** Taking SVXY's volatility as
  roughly 45 to 50% a year, an arm that is in SVXY about two thirds of the time (correlation with
  holding about 0.8), and 1,216 daily sessions, the standard error of the Sharpe difference is of
  the order of 0.3, and clearing a Holm-of-four one-sided bound needs a difference of roughly
  0.6 to 0.7. Volatility shocks cluster, and the design window holds about three independent ones
  (2018 fourth quarter, 2020, 2022), so the effective sample is smaller than the session count and
  the bootstrap's block of 20 only partly allows for it. **A Sharpe difference under about 0.5 cannot
  be told from zero here, so a fail reads "no edge of detectable size", not "no edge".** Drawdown
  and the return floor are descriptive: a gate can pass them and fail the Sharpe clause for want of
  power, and the report says which.

#### Rival explanations, each with its check

- **One crash decides (2020-03).** The not-one-crash clause above, the per-year table, and the
  worst-day and worst-week columns with and without the window. A gate that works only in 2020 is
  not a rule.
- **Costs.** Judged at 10 bps, reported at 2; switches, whipsaw count and costs as points a year
  beside every figure. `flipexit` switches about half as often as `control`; `vix9d-exit` and
  `rv-gate` add switches, so they are expected to pay more, and the count shows it.
- **The ratio read at the close against at 15:50.** The lag clause, and the paper-days decision
  agreement from `--validate`, reported. A rule that flips on a one-session lag was reading the
  close's noise.
- **One regime.** Two design halves with different events, the holdout's own run, and per-year
  tables. The holdout is a low-volatility stretch for most of its length; a gate that sits in SVXY
  almost always has little to show there, so a holdout in which the arm is out of SVXY for under
  5% of sessions is reported as uninformative about the gate rather than as a pass.
- **The fund, not the rule.** SVXY is a fund, not the futures: the roll, rebalancing and fees are
  inside its price; the fund's own history is what an account holds, so it is the right test, and
  it is a single fund (a declared limit).
- **Tuning.** The 0.97 and 1.0 thresholds were seen (above). The two new arms add one test each at
  fixed values (1.0, 10 sessions) and no grid; the thresholds of `control` and `flipexit` were chosen
  with the data in sight, which the report states beside their results.

#### Guards, each shown to fail

Before an arm is read, each broken on purpose to see the check fail:
- **Reproduction:** `control` and `flipexit` from the script equal `contango_replay.py` and
  `replay.run` NAV for NAV on the same inputs. Broken by moving a threshold to 0.98.
- **Accounting:** each NAV is the product of the held fund's daily returns less costs, to 1e-9; the
  cost column equals switches times two sides. Broken by dropping a side of cost.
- **No look-ahead:** the ratio, the VIX9D/VIX ratio and the realised volatility on day t use closes
  through day t only. Broken by shifting the inputs back one day: the result must change.
- **Split:** SVXY's return across 2024-04-11 is an ordinary day's, not a halving. Broken by using
  the raw closes.
- **Coverage:** a session missing an input is counted and skipped, never a zero return. Broken by
  deleting a VIX3M row.

#### Declared limits (B11)

Daily closes, not the 15:50 print; the decision and fill both at the close, which uses ten minutes of
information the module did not have (the lag clause bounds it); one fund (SVXY) and one cash fund
(SHV); costs a flat fraction of NAV, no spread or size effects; whole shares ignored; taxes ignored;
the rules judged here are the module's, at thresholds seen before; four arms and about three
independent volatility shocks in the design window, so low power (see the MDE); `hold-svxy` is the
only judged baseline, and SHV is reported.

#### Data and the run

A script, `scripts/contango_item39.py`, importing `contango_replay.py`'s readers and the module's
`regime` and `replay` for `control` and `flipexit`, and run as `item39/plan` (the coverage counts and
the listed skipped dates, no returns) and `item39/study` (queue rows, supervisor-run). It writes
`~/.cherrypick/data/research/item39/results.json`. The plan step runs first and must report the
VIX9D and SPX refresh done.

- **Settled with the build, before the first read (2026-10-30, `scripts/contango_item39.py`):**
  - The design window holds 1,215 sessions, not 1,216: the count above included a store row on a
    day that was not a session (2020-02-17), which is skipped.
  - The VIX files carry rows on some exchange holidays, so the realised-volatility window and the lag
    run read SPX's own dates as the calendar; an SVXY session absent from SPX counts as missing for
    those two runs.
  - The crash-removed reading drops that window's daily returns from each full run and joins the
    rest; it does not re-run the switching path. The lag run lags the final daily signal one session
    (the same as lagging each input), with the fill at the same close.
  - Each arm is paired with holding SVXY over the arm's own usable sessions. The first day's return is
    the opening side of the cost. The halves are slices of the one design run. Holding SHV has no
    Sharpe, its excess being zero by construction.
  - If any declared guard fails, every arm reads no verdict and none is read. VIX9D and SPX were
    refreshed from the exchange's public files to 2026-10-30 before the run.

#### Decides

- **A pass:** the passing arm (the higher design Sharpe difference if two) becomes contango's base
  in paper at a declared boundary: a measurement-affecting change (which arms exist), batched, with a
  `measurement_breaks` row. `control` and `flipexit` passing keeps the module as it is, with that arm
  named the base.
- **A fail or no verdict:** the evidence the retirement rule needs, with the minimum-detectable-effect
  note beside it. Paper keeps running unchanged. Retiring the module, or either arm, stays the
  user's decision.

#### Not worth revisiting

| Idea | Why not | Evidence |
|---|---|---|
| Other ratio thresholds (0.90, 0.95, 1.05) | A search the sample cannot afford under a Holm of four | This item |
| A `/VXM` arm | Another instrument; the plan awaits the user's decisions | `research/vxm-plan.md` |
| Leveraged short-volatility funds | Hard to borrow, worse risk-adjusted | 2026-10-05 notes |

### 40. Legged flies without the strand tail: a fixed stop on an uncompleted vertical, and the whole fly bought at once

*Source: the user, 2026-10-31, asking for flies variations not yet tested. flies is retired
(2026-10-19); a pass is evidence for reinstating it, which stays the user's decision. **Look-alikes,
said out loud.** The 10-17 history sweep (18 rule arms and 5 entry-credit filters, entry windows among
them) found no arm positive per trade in either half, and found that completing more flies loses
slightly more at every step: completion is a symptom, and any edge must come from the price paid.
Item 21's resting entry limits failed. The closing agent's shadow closes (2026-10-06/07) were 8 tags,
too few to read; the funded debit hedge cost more on completed trades than it saved on strands. Late
entries are not retested here: the entry-window arms covered them. **Seen before declaring:** the
design-window control run (2026-10-17) and item 21's runs, in aggregate; no session has been split by
either rule below.*

- **Question:** does capping an uncompleted vertical's loss, or buying the whole butterfly in one order
  instead of legging into it, earn more per session than flies' `control`?
- **Where the edge would live:**
  - `strand-stop`: **payoff shaping**, removing the full-width losses on trend days that decide the
    result, at the cost of stopping verticals that would later have completed.
  - `whole-fly`: a test of **where the price paid comes from**. Legging sells the vertical first and
    buys the completing vertical later, hoping to finish at a net credit; a whole fly pays the fly's
    market price and carries no strand. If the whole fly does as well, legging buys nothing but risk.
- **The arms**, each beside `control` on the same sessions (`control` runs beside every arm, as the
  runner does):
  - `strand-stop`: `control`, plus: a vertical not yet completed is closed at the first tick its cost
    to buy back reaches the credit plus half the vertical's maximum loss (the width less the credit),
    that is, the first tick its loss is half its maximum, at the natural with the module's slippage and
    fees. One fraction, fixed here; no grid.
  - `whole-fly`: at each tick `control` would sell its vertical, buy instead the butterfly `control`
    would complete to (the same body and wings), in one order at mid less the module's entry
    concession, held to settlement. No legging, no completion step.
- **Measured,** per session: each arm's net (fees, slippage, settlement), and the paired difference
  against `control` on the same session.
- **Windows:** the backtest's own over the 60-second store: design 2022-05-16 to 2025-06-30, holdout
  2025-07-01 to 2026-10-12, read once after a design pass. **Provisional:** flies' replay cannot be
  validated (validation needs 10 sessions of paper's book; paper stopped at 5 when flies was retired),
  so both readings are provisional, as items 21 and 23 were, and the result says so.
- **Pass-or-fail rule,** per arm, in the design window:
  - the mean paired difference against `control` above zero with a stationary-bootstrap one-sided
    95% lower bound above zero (sessions, mean block 5, 20,000 resamples, seeded), Holm across the two;
  - the arm's own mean net per session above zero (beating a losing `control` is not enough);
  - both of the above in each half of the window, and at 1.5x fees and slippage;
  - then the holdout: the mean paired difference and the own mean net above zero.
  - Fewer than 300 sessions with an entry in an arm is no verdict.
- **Rival explanations, each with its check:**
  - *Fewer trades, not better ones* (`strand-stop` stops; `whole-fly` may refuse when the fly's quote is
    unusable): sessions and entries per arm reported beside every figure.
  - *One trend regime:* both halves; the result without the five worst `control` sessions reported.
  - *Costs read too kindly:* the 1.5x stress; the whole fly's four legs pay four legs of fees at once.
  - *The stop fires on noise:* the stop's fires and how many of the stopped verticals `control`
    completed later, reported.
- **Minimum detectable effect (B12):** from the design window's own spread of paired session
  differences, recorded locally before the holdout is read.
- **Declared limits (B11):** 60-second ticks; fills under the runner's fill model; a provisional replay;
  the whole fly's fill at mid less the concession, not a resting order's path.
- **Data and the run:** the 60-second store; the arms registered in flies' `engine.ARMS` (in no config,
  as item 21's), run by `python -m cherrypick.backtest run flies --arms strand-stop,whole-fly --window
  design --cadence 60 --provisional`, then the holdout with `--unvalidated-holdout`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item40/`; this plan records the verdict without figures.
- **Decides:** a pass is evidence for reinstating flies with that arm, paper first, the user's decision;
  a fail closes these two levers, and with the 10-17 sweep leaves no tested way round the strand.
- **Settled with the build, before the first read (2026-10-31, `packages/backtest/scripts/flies_item40.py`, flies
  `engine.strand_stop_*` and `evaluate_whole_fly`).** Nothing below has read an outcome.
  - **The stop's rule was corrected on 2026-10-31, before any read.** The declaration first said three
    times the credit received. That is a buy-back cost above the 5-point width for any credit over a
    third of the width (about 1.67), and `control` enters at 1.00 to 3.00, so it could not fire on most
    entries. It is now half the maximum loss (`strand_stop: {"max_loss_fraction": 0.5}`), reachable at
    every credit. The number of fires is reported beside the verdict; an arm whose stop never fired
    equals `control` on every session and says nothing, which the runner's `no_exposure` flag shows.
  - **The stop's price** is the natural (the short's ask less the long's bid, `close_tags.natural_close`),
    which already concedes the whole spread, so no slippage fraction is added on top; mid to natural is
    recorded as the slippage measure. Fees are the vertical's close (two legs, one sold) on top of its
    open. It is checked after the completion step on the same tick, so a vertical that completes on the
    tick its loss is over the stop is a fly, not a stop. The closed row is written settled, with
    `close_tag_source = 'stop'`, nothing to settle and no exercise fee.
  - **A stop frees its position slot but not its centre.** `max_positions` counts open positions, so a
    stopped vertical lets the arm enter again where `control` could not; the duplicate-structure rule
    still sees its centre. This is part of the arm, and is why the stopped verticals' later effect on
    entries is reported as entries per arm.
  - **The whole fly's price** is flies' own `fly_debit`: the fly's mid plus the slippage fraction on all
    four leg-spreads, the entry concession paid on a debit (what "mid less the concession" means as a net
    credit), with `fly_open_fee`, four legs at once. It books on the ticks `control`'s entry gates admit
    (window, caps, centre, side, credit floor and ceiling, cadence, duplicate and sign rules), and it is
    refused, without spending the cadence slot, when any of the three strikes has no quote or the
    price is not positive. Its ledger rows are `entry_mode = 'whole_fly'`, kind fly, never completed;
    the backtest's outcome label for a fly reads "completed" for them.
  - **The sessions** are every replayed session for both arms and `control`; a session with no entry
    nets zero. The paired difference, the own mean net and the bootstrap run over all of them. "With an
    entry" (the 300 floor) counts sessions where the arm held at least one trade.
  - **Holm and the bootstrap.** The p-value is the add-one share of stationary-bootstrap resample means at
    or below zero, and Holm at 0.05 across the two arms is applied once, to the whole design window. The
    halves and the 1.5x stress each require the paired difference's 95% lower bound and the own mean above
    zero, without a second Holm. The stress charges half again on fees (settlement included) and on the
    slippage the fills conceded, read from each session's ledger; a session whose ledger is missing is
    counted and reads zero slippage.
  - **The holdout** is read once, only for an arm that passed the design window, and then needs the mean
    paired difference and the own mean above zero. An arm that passed the design waits as "no verdict"
    until its holdout is read. A design rerun starts `results.json` over.
  - **The minimum detectable effect** is written in `results.json` from the design window's spread of
    paired differences, at the design window's sessions and at 320 for the holdout, before the holdout
    is read.

### 41. The stabilization entry gate at real quotes: does waiting for flat five-minute bars improve the break-even condor or the 14:00 rule?

*Source: the user, 2026-10-31, after reviewing a contributor's gate (PRs #723, #728): "I would also
like to create a backtest of this strategy/arm", then four variants and one control chosen from a
list. The gate is `cherrypick.meic.stabilization_gate` (research/breakeven-condor.md, gap 2).
Declared here before any of it is run. Item 42 tests the strategy at its own wing widths, once the
store holds them.*

- **Question:** does entering only when the last completed five-minute bars are flat and the ATR
  sits at or below its 20-bar average earn more per session than entering on the first tick the
  other gates allow?
- **Where the edge would live:** **timing**, a signal. A condor sold after a move has spent itself
  would face less of the next hour's range than one sold mid-move. Against it: the wait moves
  entries later in each hour and drops some altogether, and fewer or later trades can look better
  for reasons that have nothing to do with the signal.
- **Look-alikes:** the contributor's paired paper arms (2026-10-28..30, three sessions, `multi`
  ahead), outside this window and not evidence here; item 24 (the entry slot, which closed time of
  day as a lever for the 14:00 rule); MEIC's `session_quality` pauses, which time by the clock, not
  by the tape.
- **Rival explanations, each with its check:**
  - *Fewer, later entries, not better-timed ones:* **Check:** `be10-skip`, the same arm refusing
    ticks at random at the gate's own refusal rate, is reported beside every judged `be10` arm,
    with trades per session and net per trade for each. A gate that does no better than its
    placebo is reported as such, whatever its own verdict.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves; net by
    year and the worst session are reported.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5× fees.
  - *Four looks:* **Check:** Holm across the four judged arms; the variants are fixed here.
  - *The store's coarser spot:* the vendor store has one spot print a minute (five per bar), the
    recorder four times that, so bars here are a little narrower and the gate a little more willing
    than live. **Check:** the refusal rate here is reported beside paper's over 2026-10-28..30.
- **The structure:** every arm is SPX, one condor per entry, 12 delta, per-side stop at 1.0× the
  whole credit, entries 09:45–15:30 at least 55 minutes apart, up to seven a session, 5% credit
  floor, the regime gates neutralised: the `be-hourly-1x` profile in
  research/breakeven-condor.md, except that both wings are **10 points wide** (`equalize_credit`
  off). The store holds only about 100 points of strikes either side of spot, and a 12-delta short
  with a 25–40-point wing falls outside it on most mornings (item 42).
  - `be10` is that arm without the gate: the base for the first three judged arms.
  - **Judged:** `be10-multi` (`stabilization_entry`, oracle `multi`, ATR threshold, 2 bars),
    `be10-perday` (oracle `perday`) and `be10-multi-3b` (`multi`, 3 bars), each against `be10`;
    and `live-1400-multi`, item 23's `live-1400` (the registry's `pm-200` entering 14:00–14:30, all
    its gates) with the gate (`multi`, 2 bars), against `live-1400`. A gated arm that sees no
    stable bar in its window does not enter that session, and the session counts at zero.
  - **Reported, never judged:** `be10-skip` (`stabilization_placebo_rate` set to the rate the plan
    step measures, seed 41), `live-1400`, and `control`, which the runner requires.
  - **IV mode is not tested.** The vendor store has no recorded `atm_iv`, so an IV arm would never
    enter.
- **Costs:** MEIC paper's own model: fees from `core.fees`, stops filled under the replay's fill
  model, cash settlement at the store's close.
- **Measured:** each session's summed net per arm, in dollars at one condor.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Plan step first** (no P&L read): over the design window's sessions, the share of 60 s ticks
    from 09:45 to 15:30 on which `multi` (2 bars) does not read STABLE. That rate is `be10-skip`'s,
    written to the plan file before the study step runs.
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after
    the design whatever it shows, as item 23's. It counts toward a pass only after a design pass.
  - The gate and every gated arm have never run before 2026-10-28, so both windows are out of
    sample for them. `live-1400` was chosen with the holdout dates seen; it is the base there, not
    a judged arm. Item 23 spent `live-1400`'s holdout, so the runner will not run it there again:
    the holdout pair reads item 23's recorded `live-1400` sessions (its run id from item 23's
    result file), and is no verdict if that run's arm spec differs from this one's.
  - **Both runs are provisional:** MEIC validation has not unlocked. The holdout spends once per
    arm through `unvalidated_holdout`. Results carry the vendor data's own unchecked error.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per judged arm, all must hold:
  - the paired difference against its base (one session one observation) has a mean above zero and
    a one-sided t above 2;
  - Holm across the four arms;
  - the paired difference positive in each time-half of the window;
  - the arm's own mean net above zero, and still positive at **1.5× fees**;
  - then the holdout: the paired difference with a mean above zero and a one-sided t above 2.
- **Declared limits (B11):** 60 s ticks and one spot print a minute; 10-point wings, not his 25–40;
  strikes beyond the stored ~100 points do not exist here, so high-volatility mornings may offer no
  candidate to any arm (counted per arm and reported by hour); stops under the fill model; ATR
  threshold only.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. Needs PR #728 merged (the replay computes the verdicts, and the
  `stabilization_bars` and placebo keys exist); the script refuses to run without them.
  `packages/backtest/scripts/meic_stabilization_item41.py --step plan|study --window design|holdout` builds a scratch
  MEIC arm registry from the machine's (the arms above added) and runs `cherrypick.backtest.runner`.
  Results go under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A `be10` pass:** the gate earns a paper arm on the break-even condor at a declared boundary,
    and item 42 runs with the passing oracle and bar count named its first judged arm.
  - **A `live-1400-multi` pass:** a proposal to add the gate to live's 14:00 rule at a declared
    boundary, after MEIC validation unlocks, with the kill criteria re-derived and fresh sessions
    after 2026-10-12 read first.
  - **A fail or no verdict:** the gate stays off every arm, and the contributor's paper arms are
    read as exploratory. Item 42 still runs, to test the strategy itself.

### 42. The break-even condor at its own wing widths, with and without the stabilization gate

*Source: the user, 2026-10-31, choosing "both, in order" over testing at 10 points alone. The
strategy's 25–40-point wings need strikes the vendor store does not hold. Declared here before the
store is fetched or any of it is run.*

- **Question:** does the break-even condor as he describes it (research/breakeven-condor.md, the
  `be-hourly-1x` arm) earn after costs, and does the stabilization gate improve it?
- **Where the edge would live:** **premium**, for the condor: hourly 12-delta condors whose
  per-side stop at the whole credit turns one tested side into a near-flat trade, so the edge is
  surviving trades outweighing double stops (his ~8%). **Timing**, for the gate, as item 41.
- **Look-alikes:** item 41 (the same gate at 10 points); items 23 and 24 (MEIC's live rule, which
  earns at 16 delta and 14:00); the 10-18 condor study; `be-hourly-1x`'s paper run from 2026-10-20,
  outside these windows.
- **Rival explanations, each with its check:** as item 41's (placebo `be-skip` at the gate's rate,
  both halves, 1.5× fees, Holm), plus *the wings decide, not the rule*: **Check:** `be` against item
  41's `be10` over the same sessions is reported.
- **The structure:** `be` is the `be-hourly-1x` profile exactly as the doc gives it (25, 30, 35, 40
  wing search with `equalize_credit`). **Judged:** `be` itself (own net against zero), `be-multi`
  and `be-perday` (each against `be`); if item 41's `be10` arms pass, the passing variant replaces
  the one it matches. **Reported:** `be-skip`, `control`.
- **Costs, measured, window and sample:** as item 41, over the wider store. The design window
  decides. The gate's holdout was spent by item 41, so item 42's holdout is a consistency check for
  the gated arms; for `be` alone it counts after a design pass.
- **Pass-or-fail rule:** `be`: own mean net above zero with a one-sided t above 2, positive in both
  halves, still positive at 1.5× fees. `be-multi`, `be-perday`: item 41's rule against `be`. Holm
  across the three.
- **Prerequisite, a new store:** `SPX-60s-wide`, the same 60 s SPX 0DTE fetch with
  `strikes_each_side` 40 (about 200 points either side), declared in `stores.STORES` with its
  fetch code committed, fetched over 2022-05-16..2026-10-12 as research-queue rows. The fetch is
  its own PR, and nothing is run until it lands and the store's coverage is reported (sessions,
  and the share of 12-delta shorts whose 40-point wing is inside it).
- **Settled with the build, before any read (2026-10-31):** the store is built (#744, #745) and
  fetched as research-queue row `item42/fetch-wide-store` over 2022-05-16..2026-10-30.
  `packages/backtest/scripts/meic_be_condor_item42.py --step coverage` reports that reach for the wide store and the
  plain one side by side, so what the wider fetch adds is on record; `--step study --window
  design|holdout` refuses until coverage has run and the wide store holds the window's sessions.
  `be-skip` uses item 41's measured refusal rate (the spot is the same in both stores), seed 42.
  `be10` runs beside `be` in the design window only: item 41 spent its holdout.
- **Declared limits (B11):** item 41's, less the wing limit; his 5-cent buy-back, hand-managed
  longs and dynamic stop tightening are not modelled (the doc's gaps 3, 4 and 7).
- **Decides:**
  - **`be` passes:** the break-even condor earns a place as a paper arm at a declared boundary,
    with the gate if a gated arm also passes.
  - **`be` fails:** the strategy as described does not earn after costs here, whatever the gate
    does. That is the evidence for closing it as a MEIC arm; closing it stays the user's decision.

### 43. The wing width of MEIC's live rule: 15, 20, 25 and 30 against 10

*Source: the user, 2026-10-31: "did we ever test wider wings?", then "I'd like to complete a test of
several wing widths", choosing to run up to 30 on the current store and 35 and 40 separately (item
44). No MEIC backtest has run a wing wider than 10. The 2026-10-19 `pm-200-1400-w5` run tried only 5,
which did worse; the 2026-07/08 width arms were paper-only and retired without a reading; item 42
(PR #742) tests the break-even condor's own 25-40 search, a different rule. Declared here before any
of it is run.*

- **Question:** does a wider wing raise the expected value per session of the rule live trades,
  `pm-200` entering once a day 14:00–14:30, without simply risking more for it?
- **Where the edge would live:** **premium**, with width as payoff shaping. A wider wing buys a
  cheaper long, so the condor collects more credit for the same short and fees take a smaller share;
  the 2× stop sits further away in dollars. Against it, the maximum loss grows faster than the
  credit, and a stopped side loses more. Which wins is the question.
- **Look-alikes:** `pm-200-1400-w5` (5 against 10, full vendor history, 10 ahead in nearly every
  quarter); item 23 (the delta of the same rule: no lever away from 16); the flies width question in
  docs/quote-history-replay-plan.md (tag archive/docs-2026-11), a different module.
- **Rival explanations, each with its check:**
  - *Paying more by risking more:* a wider condor holds more buying power, so a larger net per
    session can be a larger bet. **Check:** the arm's net over buying power (summed net over the
    summed `(width − credit) × 100` of its entries) must be at least `w10`'s over the same sessions.
  - *A gate, not the width:* the credit floor is 15% of the width, so it would refuse more of the
    wide condors. **Check:** the judged arms carry no credit floor and no call-delta ceiling, as item
    23's; a session with no entry counts at zero, and trades per arm are reported.
  - *The store, not the width:* the store keeps about 20 strikes, roughly 100 points, either side of
    spot. A wing beyond that is MEIC's own "no candidate", and a leg that leaves it while open holds
    `quotes_unavailable`. **Check:** per arm, sessions entered, sessions `w10` entered and the arm did
    not, and entries with an unquoted tick are reported; and the paired difference over only the
    sessions both arms entered is reported beside the verdict.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5× fees.
  - *Searching a grid:* **Check:** Holm across the four arms; the grid is fixed here.
- **The structure:**
  - `live-1400` is item 23's: the registry's `pm-200` (SPX, 16 delta, 10 wide, per-side stop at 2×
    the whole credit, 30-minute spacing) with entries 14:00–14:30, so one condor a session, all its
    gates.
  - `w10` is `live-1400` with no credit floor (`min_credit_pct_of_width` and the low-IV relief floor
    both 0) and no call-delta entry ceiling (all three set to 1): item 23's `d16`.
  - `w15`, `w20`, `w25` and `w30` are `w10` with `wing_width_points` changed. Nothing else differs.
  - **Reported, never judged:** `w5` (already answered on 2026-10-19), `live-1400`, and `control`,
    which the runner requires. `w10` against `live-1400` is reported.
  - The stabilization gate (#728) is off in every arm: it is item 41's question, and item 44 crosses
    it with width.
- **Costs:** MEIC paper's own model: fees from `core.fees`, stops filled under the replay's fill
  model, cash settlement at the store's close.
- **Measured:** each session's summed net per arm, in dollars at one condor; each session's buying
  power per arm from the run's ledgers.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after
    the design whatever it shows, as item 23's. It counts toward a pass only after a design pass.
  - No arm wider than 10 has run on either window, so both are out of sample for the grid.
  - **Both runs are provisional:** MEIC validation has not unlocked. The holdout spends once per arm
    through `unvalidated_holdout`. Results carry the vendor data's own unchecked error.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per grid arm, all must hold:
  - the paired difference against `w10` (one session one observation) has a mean above zero and a
    one-sided t above 2;
  - Holm across the four arms;
  - the paired difference positive in each time-half of the window;
  - the arm's own mean net above zero, and still positive at **1.5× fees**;
  - its net over buying power at least `w10`'s over the same sessions;
  - then the holdout: the paired difference with a mean above zero and a one-sided t above 2.
- **Declared limits (B11):** 60 s ticks; strikes beyond the stored ~100 points do not exist here; a
  stop fills under the fill model, not a recorded fill; one width per arm, never a per-side pair.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/meic_wing_width_item43.py --window design|holdout` builds a scratch
  MEIC arm registry from the machine's (the arms above added) and runs `cherrypick.backtest.runner`.
  Results go under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal to move `live.arm`'s width to the passing one at a declared boundary,
    after MEIC validation unlocks, with the kill criteria and live's buying-power cap re-derived from
    that arm's replay. Whether the floor and ceiling come with it is read from `w10` against
    `live-1400`, not decided here.
  - **A fail or no verdict:** live stays at 10 wide, and width up to 30 is closed as a lever for the
    14:00 rule. Item 44 still runs.

### 44. The stabilization gate across wing widths 10 to 40 on MEIC's live rule

*Source: the user, 2026-10-31, after item 43 was scoped: "I do want to backtest the stabilization
gate with the wing widths up to 40 if possible". Wings past 30 need strikes the 60 s store does not
hold; item 42 already declares the wider store. Declared here before the store is fetched or any of
it is run.*

- **Questions:**
  - **(a)** at each width from 10 to 40, does the stabilization gate raise the expected value per
    session of item 43's rule?
  - **(b)** do 35- and 40-point wings beat 10 on that rule, ungated, as item 43 asks of 15–30?
- **Where the edge would live:** **timing** for (a), as item 41: a condor sold after the move has
  spent itself faces less of the remaining range. A wider wing tolerates a larger move before the
  long pays, so the gate's value may change with width; that interaction is why widths are crossed
  with it. **Premium** for (b), as item 43.
- **Look-alikes:** item 41 (the gate at 10 wide, including `live-1400-multi`, the same rule with all
  its gates); item 42 (the gate on the break-even condor at 25–40); item 43 (width without the gate,
  up to 30).
- **Rival explanations, each with its check:** item 43's for (b), the buying-power bar included;
  item 41's for (a), and:
  - *Fewer, later entries, not better-timed ones:* **Check:** `w10-skip`, `w10` refusing ticks at
    random at the gate's own refusal rate over 14:00–14:30 (measured by a plan step before the study,
    seed 44), is reported beside every gated arm. The gate reads spot only, so one placebo serves
    every width.
  - *Item 43's store, not the wider one:* **Check:** `w10` through `w30` ungated are rerun on the
    wide store, and their result against item 43's is reported; a difference beyond noise is listed
    and the wide store's arms are read first.
- **The structure:** item 43's `w10` rule, widths 10, 15, 20, 25, 30, 35 and 40.
  - `wN` is item 43's arm at width N, ungated.
  - `wN-multi` is `wN` with `stabilization_entry` on, oracle `multi`, ATR threshold, 2 bars: item
    41's `live-1400-multi` gate exactly. A gated arm that sees no stable bar in its window does not
    enter that session, and the session counts at zero.
  - **Judged, (a):** each `wN-multi` against its own `wN`, seven tests. **Judged, (b):** `w35` and
    `w40` against `w10`, two tests.
  - **Reported, never judged:** `w10-skip`, `w15`–`w30` (the store check), `live-1400`, `control`.
  - If item 41's `live-1400-multi` is still to run when this does, both run unchanged; neither's
    verdict decides the other.
- **Costs and measured:** item 43's.
- **Window and sample:** the backtest's own windows, over `SPX-60s-wide`.
  - **Design:** 2022-05-16 to 2025-06-30; it decides.
  - **Holdout:** 2025-07-01 to 2026-10-12, run straight after. For (b) it counts after a design
    pass, as item 43's. For (a) it is a consistency check only: item 41 reads the gate on this rule
    over the same dates first, so they are no longer unseen for the gate.
  - **Provisional,** as item 43. Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule:**
  - **(a), per gated arm:** item 41's rule against its own `wN` (paired mean above zero with a
    one-sided t above 2, positive in both halves, own net above zero and at 1.5× fees), Holm across
    the seven; and the gated arm's paired difference must exceed `w10-skip`'s against `w10` by the
    same t bar. A gate no better than its placebo fails.
  - **(b), per arm:** item 43's rule against `w10`, net over buying power included, Holm across the
    two.
- **Prerequisite, the store:** item 42's `SPX-60s-wide` (the same 60 s SPX 0DTE fetch with
  `strikes_each_side` 40, about 200 points either side), declared in `stores.STORES` with its fetch
  code, fetched over 2022-05-16..2026-10-12 as research-queue rows, in its own PR. One fetch serves
  both items. Nothing here runs until it lands and its coverage is reported: sessions, and the share
  of 14:00 16-delta shorts whose 40-point wing is inside it.
- **Declared limits (B11):** item 43's, with ~200 points of strikes in place of ~100; item 41's for
  the gate (one spot print a minute, ATR threshold only, no IV mode).
- **Name split (B9):** does not apply; one symbol.
- **Data:** the script (`packages/backtest/scripts/meic_wing_width_item44.py --step plan|study --window design|holdout`)
  is written after the store lands, in its own PR, and implements exactly the arms above. Results go
  under the backtest data directory only; this plan records the verdict.
- **Settled with the build, before any read (2026-11-01):**
  - The store's code landed (#744, #745) and its fetch is research-queue row
    `item42/fetch-wide-store`; the script is built before that fetch ends and refuses until it has.
  - A third step, `--step coverage`, comes first. It reports each store's sessions per window and the
    share of 14:00 16-delta shorts whose 40-point wing is quoted, beside the plain store's. The plan and
    study steps refuse until it shows wide sessions in their window.
  - The plan step reads the gate's refusal share over 14:00-14:30 on the wide store, five-minute
    intervals as item 41's (one shared count).
  - (a)'s placebo bar: per session, the gated arm's net less its own width's, less `w10-skip`'s net
    less `w10`'s; mean above zero and one-sided t above 2. It applies in the holdout too.
  - **The holdout reads `w10`-`w30` from item 43.** The runner spends the holdout once per arm spec,
    and a spec does not name its store, so these five arms here are item 43's specs. The holdout
    refuses until item 43's holdout result exists. Each of those arms whose holdout is already spent is
    read from the run that spent it (plain store); one whose spec has changed since is replayed here.
    In the holdout, then, (a)'s pairs at 10-30 and (b)'s base are plain-store sessions against
    wide-store gated arms; the design window's store check is what says how far that matters. The
    store check runs in the design window only.
  - `w5` is not run; item 43 reports it.
- **Decides:**
  - **An (a) pass at some width:** with item 41's verdict, a proposal to add the gate to live's rule
    at that width at a declared boundary, after MEIC validation unlocks, fresh sessions after
    2026-10-12 read first.
  - **A (b) pass:** joins item 43's pass branch; the width proposal names the widest passing arm
    only if it also beats item 43's best on net over buying power.
  - **Fails:** the gate stays off the live rule at every width, and 35–40 wings are closed for it.

### 45. A published GEX share strategy, out of sample: buy the calm after an implied-vol spike

*Source: the user, 2026-10-31, after reviewing a public repository shared in a trading Discord: a
long-only share strategy on 15 large US names that buys after a put implied-vol spike has halved,
near the put wall, with ATR stops and a wall-trailing stop. Its author reports a full-period
backtest from 2018 and says every parameter was tuned on that whole period. The repository is
licensed CC BY-NC-SA, so nothing of its code comes here: the rule below is restated from its
documentation and its published default values, and implemented fresh. Declared before any of its
inputs are fetched.*

- **Question:** does the rule as published, at its own defaults, make money after its own costs on
  data its author could not have tuned on: the sessions after its release, and names it dropped?
- **Where the edge would live:** the author's account is **flow**: dealers short puts hedge into an
  IV spike and buy back stock as IV compresses. Two rivals sit inside the rule itself. Its IV gauge
  is the highest IV of any put within 5% of spot across every expiry from 0 to 60 days, so an
  expiring contract's IV, or IV into an earnings report and its crush after, reads as a spike and a
  compression. And a long-only buy after a fall in large names over 2018-2026 is short-term
  reversal in a rising market. The arms below separate the three.
- **Look-alikes:** item 12 and item 30 (GEX levels and monthly walls, both failed: no barrier at
  walls away from 0DTE); item 26 (a dip-buying share ladder). This is a retest of walls as support
  inside a different rule, said out loud.
- **The rule, restated** (`shipped`), on 15-minute bars from 10:30 to 15:00 ET:
  - *Gauge and walls:* each bar's put IV gauge as above; a five-session EMA of its end-of-day value
    is the baseline, frozen on a spike day. Walls are the strikes with the most gamma times open
    interest on each side, at least 3% out of the money, smoothed with a 25-bar half-life; gamma is
    computed from the vendor's IV (`greeks.bs_gamma`), open interest is the vendor's morning report.
  - *Spike:* the day's running high of the gauge above 3.5 times the baseline (scaled with the ATR
    regime as the source does), price at or below the smoothed put wall, and 15-minute ATR at least
    0.30% of price. A 50-bar window opens.
  - *Entry:* the first bar in the window where the gauge has fallen to half its spike peak, ATR is
    between 0.30% and 0.50% of price (the slow ATR under 0.55%), the walls are present with their
    spread under 10 ATR, the call wall at least 0.5 ATR above its smoothed level for 5 bars, the put
    wall no more than 1.5 ATR under its smoothed level, normalised net GEX under 2, and the TSI
    dead-zone and ADX checks pass. The order fills 3 minutes after the bar closes.
  - *Exits:* stop 4.5 ATR under entry, adapted by TSI (factor 1.625); the target as the source
    derives it from ATR, scaled with the regime; a wall-trailing stop 3 ATR under the highest put
    wall once the trade is well up, a Hurst-exhaustion trail (Hurst under 0.45 for 4 bars) and the
    early exit at 85% of the target. Each derived level is restated in the script's docstring.
  - *Book:* three slots of a third of equity, candidates ranked by TSI, at most 10 entries a day, a
    15% daily loss halt. Costs as published: $0.005 a share, $1 minimum, 1% cap, and $0.10 a share
    slippage each way.
  - Where the documentation and the defaults disagree, the defaults rule, and each such case is
    listed in the result file. JPM's calm-path entry (WallBounce) is out: the author runs it on one
    name only.
- **Arms:**
  - `shipped`, the rule above. **Judged.**
  - `cleaned`, `shipped` with the gauge taken over puts 3 or more calendar days from expiry, and no
    spike counted from five sessions before a report to one after (Dolt `earnings_calendar`, as item
    31). **Judged, for the mechanism.**
  - `placebo`, the dip control: for each `shipped` trade, one entry on the same name, at the same ET
    bar, on a session drawn with seed 45 from that name's sessions in the window with no `shipped`
    entry within 10 sessions, and whose 10-session return to that bar falls in the same quintile of
    the name's window distribution as the real entry's. It is managed by the same exits. **Paired
    with `shipped`.**
  - Reported, never judged: the author's own 15 names in his three-slot book, and that book over 200
    seeded shufflings of the candidate order (seed 45). The author says 78% of signals are dropped for
    want of a slot and the ranking predicts nothing, so a single path is one draw.
- **Measured:** per trade, net return on the position's cost after commissions and slippage, with
  one position per name at a time and **no slot cap**, so the measure does not depend on which
  candidate a full book happened to drop.
- **Universe:** the options-tradable rule (2026-10-27). The author's names that the liquidity
  verdict calls tradable (AAPL, GOOG, MSFT, JPM, WMT, HD, DIS, KO, CAT, MS, MCD, COST; GS, NRG and SO
  read thin and are reported only). His source lists 24 names he does not trade; the 17 of them the
  verdict calls tradable, ranked by sha256 of `item45:<symbol>`, give the first ten: NEE, JNJ, BAC,
  CCJ, V, PFE, UNH, PEP, C, XOM. The label is today's (hindsight, B11).
- **Windows:**
  - *Cell P, after release:* the 12 tradable names, 2026-04-13 to 2026-10-30. Out of sample in time.
  - *Cell N, new names:* the ten, 2018-01-16 to 2026-04-10. Out of sample in names, not in time: his
    tuning saw these years on other names. **It decides.**
- **The stock bars, and the pilot that decides their basis.** The vendor tier is options only and
  the broker's 15-minute candles reach back only to 2026-08-02, so the bars are built from the
  underlying price the chain fetch returns at each sampled minute. Before any rule output is read,
  a pilot on AAPL, JPM and KO:
  - fetches cell P's chains for the three, the underlying sampled each minute (one far-dated contract
    at a one-strike range, beyond the 60 days the gauge reads, so it never overlaps a wide request),
    and a coverage probe of one name on five sessions spread over 2018-2025 at 5 minutes;
  - compares 15-minute bars built from those samples, at 1-minute and at 5-minute sampling, with the
    broker's own 15-minute bars over 2026-08-03 to 2026-10-30: the median ratio of built to true
    14-bar ATR, and the share of bars whose built high or low misses the true one by more than 0.1
    ATR;
  - accepts a sampling if that median ratio is within 0.95 to 1.05 and the miss share is 10% or less.
    If 5-minute sampling is accepted, cell N runs on it. If only 1-minute is, cell N is dropped (the
    vendor serves single stocks no finer than 5 minutes before 2026) and cell P alone runs, read as
    below. If neither is, the study ends with no verdict for want of data.
- **Pass-or-fail rule:**
  - *Cell N (decides):* `shipped`'s mean net per trade above zero with a one-sided t above 2; above
    zero in both time-halves (split at 2022-03-01) and both name-halves (`name_half`); still above
    zero at 1.5x costs; and the paired difference `shipped` minus `placebo` above zero with a t above 2.
    Fewer than 150 trades is no verdict.
  - *Cell P:* a consistency check. With 20 or more trades, its mean net per trade must be above zero
    for a pass to stand; fewer is reported only. If cell N was dropped by the pilot, cell P is the
    only read: a mean at or below zero over 20 or more trades is a fail; anything else is no verdict.
  - *Mechanism:* `cleaned` is held to the same rule. A `shipped` pass with a `cleaned` fail reads
    "the edge is in expiry and earnings readings, not dealer fear"; it still records a `shipped`
    pass, and no flow claim is made.
- **Minimum detectable effect (B12):** computed in the plan step from the spread of `placebo`'s
  per-trade returns, before `shipped` is read, and recorded in the result file.
- **Robustness (B13), reported beside a pass:** the three parameters the author flags as sharp
  (`exit_width_atr`, `spike_min_atr_pct`, `vf_max_atr_pct`) at ±0.05 and ±0.10, read as a plateau
  or a lone peak; costs at 1.5x and 2x; `drawdown_range` on the trades.
- **Declared limits (B11):** stops and targets are checked on the sampled prints, not a full tape:
  a stop fills at the print that crossed it (the session's first print on a gap), a target at its
  level. A position open at a window's end settles at the last print. A session missing any wide
  chain request has no gauge or walls, so no entry, and the count is reported. Prices are as the
  vendor reports them, so a position spanning a split is adjusted by its ratio (NEE, 2020-10-27,
  4:1). Dividends are ignored, as the source does. The tradable label is hindsight.
- **Name split (B9):** applies in cell N (ten names); not in cell P, whose names are the author's.
- **Data:** `packages/backtest/scripts/gex_strategy_item45.py plan|requests|bars|pilot|study --cell pilot|P|N`.
  `plan` writes the open-interest plan, `requests` the chain requests (wide, the minute samples and
  the probe), `bars` the broker's 15-minute candles for the pilot (read-only, the shared credential),
  `pilot` the basis decision, `study` the arms. Inputs are fetched as research-queue rows; results
  stay under the backtest data directory. Cell N's fetch, about 220,000 chain requests, is queued
  only after the pilot accepts 5-minute bars.
- **Decides:**
  - **Pass:** the rule earns a paper arm proposal (a share module does not exist; that is its own
    declaration), sessions after 2026-10-30 read first.
  - **Fail:** published rules of this kind are closed for the suite; the walls-as-support thread
    stays closed with items 12 and 30.

### 46. Where implied runs above realised: the variance premium by underlying, tenor and strike

*Source: the user, 2026-10-31, asking which options' implied volatility is most likely to run above
the volatility that follows. The published answer is index options, their out-of-the-money puts,
and short-to-mid tenors. The suite's own single-name tests found no premium after costs, but SPY
was the one name positive in every Dolt test. Index options have never been tested on full chains.
Declared before any of its inputs are fetched.*

- **Question:** on which underlyings, tenors and strikes does a short option, delta-hedged daily and
  held to expiry, make money after costs? That is the variance premium measured by itself, with no
  management rule on top.
- **Where the edge would live:** a **risk premium**. Buyers pay above expected variance for
  insurance against the index falling, and most of all for the stocks falling together. The
  non-equity funds are the control: their options carry no correlation premium, so a premium there
  would need a different explanation.
- **Look-alikes:** item 16 (put credit spreads on metals funds, failed), item 14 (credit-spread
  selection, failed) and item 22 (an overnight SPX condor, premium about fair at mid). The Dolt
  income-screen tests, which predate the register, delta-hedged short puts on 52 single names. GLD and
  SLV are a retest of item 16's funds, as a hedged premium instead of a spread, said out loud. SPY,
  QQQ, IWM and GLD from 2021-12 have been read before as unhedged single legs (the income
  confirmation run), so the 2016-2021 half is the cleaner of the two.
- **Names and groups:** *equity index*: SPX (the SPXW third-Friday expiry, PM-settled, cash),
  SPY, QQQ, IWM. *Non-equity*: GLD, SLV, TLT. Every one was listed and liquid throughout the window,
  but choosing these seven is today's choice (hindsight, B11).
- **Cycles:** each standard monthly expiry (the third Friday, the session before it when that is a
  holiday) from 2016-03-18 to 2026-10-16, each fetched as a daily end-of-day path from 66 days before
  expiry, the convention the store already holds.
- **Entries:** in each cycle, one per tenor of 60, 45, 30, 14 and 7 calendar days: the first session
  on or after expiry minus the tenor, at its end-of-day quotes.
- **Legs (four), one contract each:**
  - `straddle`: the call and the put at the strike nearest the forward;
  - `put25`, `put10`, `call25`: the strike whose Black delta is nearest 0.25, 0.10 and 0.25.
  - The forward on each session is put-call parity at the strike where the call and put mids are
    closest, F = K + C − P, undiscounted. Delta and IV are Black's on that forward from the mid, at
    zero rate.
- **The hedge:** at every session's close until expiry, the position is hedged to zero delta in
  that expiry's forward, a futures-style hedge, so dividends and carry drop out. The hedge earns the
  delta times each session's forward change. A session missing from the path carries the last hedge
  through without a rebalance; the count is reported.
- **Exit:** held to expiry, settled at intrinsic against the expiry session's forward. An
  in-the-money ETF leg pays `cherrypick.core.fees`' share-side delivery costs. SPX settles in cash,
  and each in-the-money SPX leg still pays `core.fees`' $5 settlement charge (added 2026-11-01 with
  the study step, before any result was read). Early assignment is not modelled, so an ETF put cell
  is an upper bound.
- **Costs:** the option side uses `cherrypick.core.fees`: commission, pass-throughs, the
  per-symbol index fee for SPX, and slippage at 0.125 of the quoted spread from mid on entry. The
  hedge pays 0.5 bp of the notional it trades at each rebalance, about a cent a share on the funds
  and the half-tick plus fees on /MES. The 2x stress equals the 1/4-spread working price the income
  studies used.
- **Measured:** net P&L per trade in basis points of the forward notional at entry (100 x F a
  contract, the straddle counted once). Per cycle and group: the equal-weight mean over the group's
  names present that cycle, so SPX and SPY are one market and count once. **Cycles are the unit,
  not name-cycles.**
- **Pass-or-fail rule, per cell (group x tenor x leg, 40 cells):**
  - the mean over cycles is above zero, with the one-sided p of a Newey-West t (lag = tenor ÷ 30,
    rounded up, since 45- and 60-day trades in neighbouring cycles overlap) passing Holm at 0.025
    across all 40 cells;
  - above zero in both time-halves (cycles expiring before 2021-06-01, and from it);
  - still above zero at 1.5x costs;
  - above zero on at least 3 of the 4 equity-index names, or 2 of the 3 non-equity names, each on its
    own cycles;
  - fewer than 80 cycles with a trade is no verdict for that cell.
  - The study **passes** if any cell passes; it **fails** if every cell with a verdict fails; with no
    cell holding a verdict, it is no verdict.
- **Reported, never judged:**
  - *IV against realised:* per name and tenor, the model-free implied variance at entry
    (`cherrypick.core.impliedvar`) against the realised variance of daily forward log returns to
    expiry: the share of cycles implied ran above, and the mean gap in vol points.
  - *Regime:* for any cell that passes, the result split by the VIX term structure at entry (VIX
    over VIX3M below 1 or not, from Cboe's public files) and by VIX's one-year rank tercile.
  - The per-name tables, and each cell's worst cycle.
- **Minimum detectable effect (B12):** computed in the coverage step, before any P&L is read. It uses
  the per-cycle spread of each cell's realised-variance term: half the entry dollar gamma times the
  squared daily forward moves, summed to expiry. That term reads only the underlying's path and the
  entry quotes, never an option's exit. `planned_mde` at the pass bar is recorded in the result file.
- **Robustness (B13), reported beside a pass:** neighbours in tenor (the adjacent tenor cells) and
  in strike (20 and 30 delta beside 25, 8 and 12 beside 10), read as a plateau or a lone peak; costs
  at 1.5x and 2x; `drawdown_range` on the per-cycle nets; `max_size` at 10% of the account.
- **Declared limits (B11):** only finished cycles count, so no position is open at the window's
  end. A trade whose entry or expiry session is missing from the path is dropped and counted. A crash
  the sample does not hold is not priced: the worst cycle and the drawdown range are shown, and the
  peso explanation cannot be ruled out from history. The names are today's choice.
- **Name split (B9):** does not apply: four index names that are one market, and three funds. The
  per-name breadth rule above stands in for it.
- **Data:** `packages/backtest/scripts/variance_premium_item46.py plan|coverage|study`. `plan` writes the chain-path
  requests (each name's monthly cycles; paths the store already holds are skipped by the fetch).
  `coverage` and `study` land in their own changes, before any P&L is read. Inputs are fetched as a
  research-queue row; results stay under the backtest data directory.
- **Decides:**
  - **Pass:** the passing cell becomes a proposal for a paper arm, declared as its own item: an
    index premium sold monthly and hedged, or unhedged with the hedge's absence tested. Sessions
    after 2026-10-30 are read first.
  - **Fail:** the variance premium on monthly index and fund options at these tenors does not
    survive costs. The question is closed for the suite, and the income lists keep their
    near-zero note.

### 47. Selling a report when its implied move is above its past moves: a monthly strangle closed the next day

*Source: the user, 2026-11-01, after reviewing a public trading-channel video. A trader sells a short strangle
across an earnings report on names whose implied move is above both their long-run and recent average
moves, on the monthly expiry, with strikes outside the worst move the name has made on a report, and
buys it back the session after. Declared before any of its inputs are fetched.*

- **Question:** does a short strangle sold the session before a report, on names whose expected move
  is above their own past reaction moves, earn after costs when closed at the next session's close,
  more than the same strangle on the same name four weeks from any report, and more than on the reports
  the selector turns down?
- **Where the edge would live:** a **risk premium** (the report's implied move overstates the move that
  follows), picked by a **selection signal** (the implied move against the name's own history).
  **What would falsify it:** the mean net at or below zero after costs; or positive, but the no-report
  control earns as much (the premium is ordinary theta and the fall in implied volatility of a
  three-week option, not the report); or the selected reports earn no more than the rejected ones.
- **Look-alikes, said out loud:** item 31 (the earnings module's weekly fly, condor and spread at the
  15:40 bar), whose G1 gate is nearly this selector (expected move at least 1.2 times the mean of the
  last eight reaction moves). This item differs in the structure (an undefined-risk strangle), the
  expiry (the monthly, about three weeks out, so most of the premium is not the report's) and the
  strikes (beyond the worst past extreme). The 2026-10-13 expected-move fly study and the 2026-10-17
  navigator history found single-name event premium about fair at mid and costs too large for a debit
  fly or a direction read. The 2026-10-20 strangle-management test closed rolls and stops; neither is
  modelled here.
- **Events:** item 31's list: the 158 names the liquidity verdict calls tradable (hindsight, B11), Dolt
  `earnings_calendar` rows with a stated timing, item 31's entry session (an after-close report enters
  that day, a pre-market one the session before) and reaction session. Item 31's functions are imported,
  so the two cannot drift.
- **The past moves:** from Dolt's calendar and `stocks.ohlcv`: for each earlier stated-timing report of
  the name, the reaction close against the entry close (the close move) and the larger of the reaction
  session's high and low against that close (the extreme). Ratios that look like a split are left out,
  as in item 31. The calendar begins 2020-01-22, so the video's ten-year average is not reachable: the
  long average is every earlier report since then. That is a declared departure.
- **The expected move:** 0.85 times the front weekly's at-the-money straddle mid at the entry session's
  close, over the stock's close (the module's definition; item 31's stored front path).
- **The selector (`rich`, judged):** at least 4 earlier reports, and the expected move above both the
  mean close move of the last 8 and the mean of every earlier one.
- **The strangle:** the first standard monthly at least 14 calendar days after the entry session; the
  call at the lowest listed strike at or above the close times (1 + W), the put at the highest at or
  below the close times (1 − W), with W the largest extreme of the last 8 reports. Both legs need a
  two-sided quote at entry, or the event is dropped and counted. One contract a leg.
- **The fills:** sold at the entry session's end-of-day quotes at mid less the suite's slippage (0.125 of
  the spread, `fees.slippage_dollars`); bought back at the reaction session's end-of-day quotes at mid
  plus the same; `fees.ic_open_fee` and `fees.ic_close_fee` for two legs. A leg with no two-sided exit
  quote is bought back at its intrinsic value against the reaction close plus its entry spread, and the
  count is reported. Stress: 1.5x fees and a quarter of the spread.
- **Measured:** net per trade in basis points of the stock's notional (100 times the entry close); the
  net in dollars, the credit and the worst trade are reported beside it.
- **The control:** item 31's control session (the same weekday four weeks earlier, then later, then five
  weeks earlier, with no report from three sessions before it through its expiry), the same strangle
  rule with the event's W on its own monthly, closed at the next session's close. Paired per event.
- **Arms:** `rich`, judged. `unselected` (eligible events the selector turns down) and `all`, reported;
  `unselected` sets the selector check.
- **Windows:** item 31's: design 2020-01-22 to 2023-12-31, holdout 2024-01-02 to 2026-07-14. With four
  earlier reports needed, the design's first trades fall in 2021. Time-halves split at 2022-07-01;
  name-halves by `name_half`.
- **Pass-or-fail rule:** in the design window, `rich`'s mean net above zero with a one-sided
  date-clustered t above 2; the paired difference over the control above zero with a t above 2; above
  zero in both time-halves and both name-halves; above zero at the stress and with the best five trades
  removed; and above `unselected`'s mean. Then, in the holdout, the mean net and the paired difference
  are both above zero. Fewer than 150 design trades or 100 holdout trades is no verdict. The holdout is
  read after the design whatever the design shows, and counts only after a design pass.
- **Declared limits (B11):** end-of-day quotes, not the trader's mid-session close; no profit target
  inside the session, no holding a pinned position longer, no rolls, no share hedge (his defences are
  not modelled; a next-day close takes the loss); the margin of a naked strangle is not charged; the
  tradable label is hindsight; the long average spans the calendar's years, not ten.
- **Data:** `packages/backtest/scripts/earnings_strangle_item47.py requests|study`. `requests` writes the end-of-day
  singles not already stored (the monthly on the entry and reaction sessions, for the events and the
  controls; about 9,200 on 2026-11-01). They are fetched as a research-queue row, and the study runs
  after them. Results stay under the backtest data directory.
- **Decides:**
  - **Pass:** a paper arm in the earnings module (a strangle there is its own change), read on reports
    after 2026-07-14 first.
  - **Fail:** selling single-name report premium through a strangle is closed with the fly and navigator
    results, and implied-against-past moves as a selector is closed for the module's G1 too, if item 31
    finds the same.

### 48. The stop of MEIC's live rule: 1.8, 1.9, 2.0 and 2.2 times the credit, filled by the loop or resting at the broker

*Source: the user, 2026-11-02. A quote outage held a live put side unmanaged for 79 minutes, and it
was stopped at $7.15 against its $3.60 trigger; PR #796 added a stop-limit resting at the broker.
Then: "should we set it to 1.9x?" and "review MEIC backtest stop comparison". The 2026-10-18/19
stop runs compared hold, 0.95x and 2.0x only, on the five-entry `pm` book, with stops filled by the
loop. Declared here before any of it is run.*

- **Question:** on the rule live trades, `pm-200` entering once a day 14:00–14:30, does a per-side
  stop at 1.8, 1.9 or 2.2 times the whole credit earn more per session than 2.0, and does a stop
  resting at the broker earn more than the loop's own?
- **Where the edge would live:** **none new**: the stop shapes the variance premium's payoff. The
  resting stop is an **execution** question. It fills at its trigger instead of at the next minute's
  quote, which costs less on a continuous move, but it triggers off the spread's ask, earlier than the
  loop's mid plus haircut, which stops more sides that would have recovered.
- **Look-alikes:** the 2026-10-18/19 `pm-hold` / `pm-095` / `pm-200` runs (0.95x lost to 2.0x in all
  three spans, and hold beat 2.0x in two calm spans); the 2026-10-18 condor study (whole-credit 2.0x
  the only stop rule positive in both halves); item 7 (stop mechanics, never run); the live stop
  overshoot read (`packages/backtest/scripts/meic_stop_overshoot.py`).
- **Rival explanations, each with its check:**
  - *A fill model, not a stop:* a minute's quotes cannot say where the ask crossed. **Check:** the
    resting stop runs at both bounds, `rest-*` (filled at the tick's ask) and `restbest-*` (filled at
    the trigger), and only the conservative `rest-*` can pass.
  - *Fewer stops in a calm span:* **Check:** the paired difference must be positive in both
    time-halves; stopped sides per arm are reported.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5x fees.
  - *Searching a grid:* **Check:** Holm across the twelve arms; the grid is fixed here.
- **The structure:**
  - `live-1400` is item 23's: the registry's `pm-200` with entries 14:00–14:30, one condor a session,
    all its gates, its 2.0x stop filled by the loop. It is the reference.
  - `loop-180`, `loop-190`, `loop-220`: `live-1400` with `stop_trigger_ratio` changed.
  - `rest-180` to `rest-220`: `live-1400` at that ratio with `stop_resting` (paper's
    `_resting_stop_fill`: the trigger read off the spread's NBBO ask, the limit 10% of the trigger
    above it and capped at the wing, filled at the tick's ask; an ask past the limit pays that ask).
  - `restbest-180` to `restbest-220`: the same, filled at the trigger.
  - `hold`: `live-1400` with the per-side stop off. Nothing else differs between any two arms.
- **Costs:** MEIC paper's own model: fees from `core.fees`, cash settlement at the store's close.
- **Window and sample:** the design window only, 2022-05-16 to 2025-06-30, over the 60 s vendor store.
  `pm-200-1400`'s holdout dates were seen on 2026-10-19 (this plan's exception), so evidence for any
  pass has to come from sessions after 2026-10-12. The run is provisional: MEIC validation has not
  unlocked. Fewer than 100 sessions is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - the paired difference against `live-1400` (one session one observation, a session with no entry
    at zero) has a mean above zero and a one-sided t above 2;
  - Holm across the twelve arms;
  - the paired difference positive in each time-half;
  - the arm's own mean net above zero, still positive at **1.5x fees**;
  - a `restbest-*` pass decides nothing alone: it is the upper bound of a `rest-*` arm.
  - Reported beside the verdict, never judged: each model's own ratio pairs (`rest-190` against
    `rest-200`, and so on), which answer "1.9 or 2.0" within a fill model.
- **Declared limits (B11):** 60 s ticks; no outage is modelled, so the resting stop's main purpose,
  protection when the loop cannot run, is not measured here; the store keeps about 100 points either
  side of spot.
- **Data:** no new store. `packages/backtest/scripts/meic_stop_grid_item48.py --window design` builds a scratch MEIC
  arm registry from the machine's and runs `cherrypick.backtest.runner`. Results go under the backtest
  data directory only; this plan records the verdict.
- **Decides:**
  - **A `rest-*` pass:** a proposal to switch `live.resting_stop` on with that arm's ratio, at a
    declared boundary, read on sessions after 2026-10-12 first.
  - **A `loop-*` pass alone:** a proposal to move `live.arm`'s stop ratio, same boundary.
  - **A fail:** live keeps 2.0x. The resting stop can still be switched on as outage protection,
    argued as insurance, not as edge, with this run's `rest-200` against `live-1400` as its cost.

### 49. The dip-sold put on TQQQ: a cash-secured 16-delta put sold by a resting order 20% over the ask

*Source: a trader's written rules (a subscriber newsletter of 2026-07-07, not linked here; the public interview is credited in strategy-sources.md),
moved to TQQQ in [`docs/history/ivan-plan.md (tag archive/docs-2026-11)`](https://github.com/joncovington/cherrypick/blob/archive/docs-2026-11/docs/history/ivan-plan.md) ("The TQQQ version"). The
user decided on 2026-11-02: the cushion is the ask × 1.20, every put is cash secured, and this
backtest comes before any paper module. Declared here before any of it is run.*

- **Question:** does a cash-secured TQQQ put earn after costs when it is sold only by a resting order
  priced 20% over the ask, and more than the same put sold at the close on any session? Does
  defending it by rolling down and out for a credit earn more than buying it back at the defence
  line?
- **Where the edge would live:** **premium, at the fill.** After a fast fall, index put buyers pay
  above the variance that follows, most of all at the opening gap. An order that fills only then
  sells into that premium. The roll is **payoff shaping**, not edge: it is the source's rule, and it is
  tested here only against its rival.
- **This matches a "not worth revisiting" row, said out loud.** "Roll-for-a-credit, never close"
  (below) is answered. Every chain is scored from first sale to final close, so a roll can never
  turn a loss into a win, and `noroll` is a judged arm. The expectation is that `noroll` matches or
  beats `rest20`.
- **Look-alikes:** item 6 (a down-day entry filter for the put BWB, failed); item 21 (a resting entry
  limit on legged flies, failed); item 25 (the skate's cash-secured put, no verdict); item 46 (the
  variance premium on the equity index's 30–60-day puts, declared); the 2026-10-12 SPY 40-delta
  cash-secured put, which tracked Cboe's PUT index; the short-put delta and income-screen tests (edge
  about zero after costs at every delta); the pmcc roll policy (lost on 5 of 6 symbols).
- **Rival explanations, each with its check:**
  - *The plain short-put premium, not the fill:* **check:** `rest20` must beat `atclose` (the same
    put, sold at the close on any session with room), paired by month.
  - *The roll hides the loss:* **check:** chains are scored whole, and `rest20` must beat `noroll`,
    paired by month.
  - *A Nasdaq bull market:* **check:** both time-halves must agree (2018's fourth quarter, 2020 and
    2022 are inside), `trend` shows how much rests on up-markets, and the holdout holds 2025's spring
    fall.
  - *The modelled fill flatters:* **check:** every arm is re-run with the fill at the limit only (no
    gap improvement), and a pass must hold there too.
  - *Leverage, not the fund:* **check:** `qqq` runs the same rules on QQQ, compared per dollar of
    collateral.
  - *Costs read too kindly:* **check:** still positive at 1.5x fees and the natural + $0.02 a leg.
  - *Searching arms:* **check:** Holm across the seven judged arms, all fixed here.
- **The structure, shared by every arm unless it says otherwise:**
  - **Expiry:** the listed expiry 24–44 days out nearest 31.
  - **Strike:** the listed put nearest 16 delta (Black-Scholes from the leg's mid, r = q = 0).
  - **Collateral:** strike × 100 in cash for each contract, one contract a fill, and at most five
    open chains per arm (about 25% of $100,000 at TQQQ's prices).
  - **Entry:** at each session's close (except Friday's), a sell limit at the put's close ask ×
    1.20, to the tick. It lives for the next session only, then is priced again.
  - **Take profit:** buy back at half of the fill credit.
  - **Defence:** a close at or below the strike × 1.05.
  - **Roll:** buy back at the close, and sell the next monthly at least 28 days beyond the current
    expiry, at the lowest listed strike whose mid pays the buy-back. Never a debit. At most 3 rolls,
    never beyond 180 DTE; with no credit roll, the chain is closed.
  - **At expiry:** a put in the money is assigned 100 shares at the strike, sold at the next session's
    open.
- **Judged arms (seven):**
  - `rest20`: as above (results stored before 2026-11 name it `maria`; the script resolves the old name).
  - `deep`: the cushion at 1.40.
  - `atclose`: no resting order; sell at the close's mid on any session with room.
  - `overnight`: only a fill at the open counts. The order is gone by 09:45.
  - `noroll`: at the defence line, buy back at the close and end the chain.
  - `trend`: rest the order only while TQQQ's close is above its 200-session average.
  - `qqq`: `rest20` on QQQ, defence at 1.7% (unscaled).
- **Reported, never judged:**
  - `cushion10` (1.10);
  - `tp21` (half the credit or 21 DTE, whichever is first);
  - `tp75` (75%);
  - `hold` (no take profit);
  - `spread` (`rest20` with a long put 10% of spot below the short);
  - `dist15` (the strike nearest 15% below spot instead of 16 delta);
  - `single` (one open chain at a time).
- **The fill, from end-of-day data.** Daily chains can't see an intraday bid, so the next session's
  fill is modelled:
  - The put is repriced by Black-Scholes at the session's open (from the bars) and the prior close's
    IV, less half the prior close's spread. If that clears the limit, it fills at the open, at that
    price.
  - Otherwise, if the same reprice at the session low clears the limit, it fills at the limit.
  - Holding IV flat understates fills. That is declared.
  - Exits, take profits, defences and rolls are read on closing quotes, at the natural price.
- **Costs:** `cherrypick.core.fees`: $1.00 a contract to open; clearing, ORF and TAF on every fill;
  the assignment fee and the share sale's fees on assignment.
- **Measured:**
  - per chain, the net from first sale to final close (legs, fees, slippage, assignment) as a share
    of the first leg's collateral;
  - per calendar month, the summed net of chains opened that month over their collateral, for the
    paired comparisons;
  - reported beside them: the net per dollar-day of collateral against the 3-month bill yield, the
    chain-level and leg-level win rates, roll counts, the worst chain and the fill count at the open.
- **Windows:**
  - **Design:** 2016-05-02 to 2024-12-31 (the subscription's TQQQ chains), halves split at
    2020-09-01.
  - **Holdout:** 2025-01-02 to 2026-10-28. Read once per surviving arm, after a design pass.
  - Fewer than 30 closed chains in an arm in a window is no verdict.
- **Pass-or-fail rule**, per judged arm, all must hold:
  - in the design window, the mean chain net above zero with a one-sided t above 2, clustered by the
    month the chain opened, Holm across the seven;
  - positive in each time-half;
  - still positive at 1.5x fees and the natural + $0.02 a leg, and with fills at the limit only;
  - then the holdout's mean above zero.
  - **The resting-order claim** needs more: a passing `rest20`, `deep`, `overnight` or `trend` must also
    beat `atclose` and `noroll`, by a paired monthly difference with a one-sided t above 2.
- **Minimum detectable effect (B12):** from the design window's own spread of chain nets, recorded
  in the local result before the holdout is read.
- **Declared limits (B11):**
  - end-of-day quotes, so the entry is modelled, and exits and defences are read on closes;
  - Black-Scholes deltas, not the vendor's;
  - early assignment is not modelled;
  - a split inside a chain ends it at the session before, as in item 29 (TQQQ split five times in
    the windows);
  - the five-chain cap stands in for a fixed account.
- **Data:** ThetaData Options Standard end-of-day chains for TQQQ, in the backtest store from item 29.
  QQQ's come the same way. Bars come from the technicals history.
  - The replay is `packages/backtest/scripts/ivan_tqqq_item49.py`.
  - Its `expirations` lists both names' expiries once, by hand: it needs the vendor session, which a
    queued script may not hold.
  - Its `plan` writes every expiry path an arm could read that the store's records of finished work
    don't already cover: each session's entry expiry to its expiry, and each monthly from 180 days
    before it.
  - The research queue then runs `item49/fetch-chains` (`fetch-chain-paths`), `item49/study-design`,
    and `item49/study-holdout`. The holdout step refuses a second read, and reads only the arms that
    passed the design window.
  - The results are derived from licensed data, so they stay under
    `~/.cherrypick/data/backtest/results/research/item49/`; this plan records the verdict only.
- **Decides:**
  - **The resting-order claim passes:** the TQQQ paper module of `docs/history/ivan-plan.md (tag archive/docs-2026-11)` is built on
    the passing arm, paper only, with `noroll`'s defence if `noroll` did as well.
  - **Only `atclose` passes,** or no resting arm beats it: no module. Waiting for the fill adds
    nothing, and it is a plain cash-secured put, already measured.
  - **`noroll` beats `rest20`:** the roll is dropped from every version of the plan.
  - **Only `qqq` passes:** the QQQ version is proposed instead.
  - **Every arm fails:** the question is closed and the plan stays shelved.

### 50. Item 43's wider wings with live's gates on: 15 and 20 against the live rule

*Source: the user, 2026-11-04, after item 43's result: "yes, declare it and queue it". Item 43 passed
`w15` and `w20` against `w10`, but every arm it judged ran with no credit floor and no call-delta
ceiling, and `live-1400`, the rule with both, beat `w10` in its design window. So the pass says a
wider wing beats an ungated 10, not that it beats what live trades. Declared here before any of it
is run.*

- **Question:** with the rule exactly as live trades it, floor and ceiling included, does a 15- or
  20-point wing earn more per session than live's 10?
- **Where the edge would live:** **premium**, with width as payoff shaping, as item 43. The gates
  are part of the rule, so the width has to earn its keep with them on.
- **Look-alikes:** item 43 (the same widths ungated); item 44 (the stabilization gate across widths
  10 to 40); item 23 (the delta of the same rule).
- **Rival explanations, each with its check:**
  - *The floor, not the width:* the credit floor is a share of the width, so at 15 or 20 it asks for
    more credit and refuses more sessions. A gated wide arm that enters less can look better or worse
    for that alone. **Check:** per arm, sessions entered and sessions `live-1400` entered and the arm
    did not are reported; a session with no entry counts at zero, and the paired difference over
    only the sessions both entered is reported beside the verdict.
  - *Paying more by risking more:* **Check:** the arm's net over buying power must be at least
    `live-1400`'s over the same sessions, item 43's measure.
  - *The store, not the width:* the store keeps about 100 points either side of spot. **Check:**
    entries with an unquoted tick are reported per arm, as item 43.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5× fees.
  - *Searching a grid:* **Check:** Holm across the two arms; the grid is fixed here at item 43's two
    passing widths. 25 and 30 failed item 43's buying-power check and are not retried.
- **The structure:**
  - `live-1400` is item 43's: the registry's `pm-200` with entries 14:00–14:30, gates and all. It is
    the base each arm is judged against.
  - `g15` and `g20` are `live-1400` with `wing_width_points` changed. Nothing else differs, so the
    floor and ceiling are live's.
  - **Reported, never judged:** each arm against item 43's ungated twin at the same width (`w15`,
    `w20`), read from item 43's own runs, which is what the gates cost at that width.
  - The stabilization gate is off in every arm, as item 43.
- **Costs:** MEIC paper's own model, as item 43.
- **Measured:** each session's summed net per arm, in dollars at one condor; each session's buying
  power per arm from the run's ledgers.
- **Window and sample:** the backtest's own windows over the 60 s vendor store (`SPX-60s.db`).
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after
    the design whatever it shows. It counts toward a pass only after a design pass. Item 23 spent
    `live-1400`'s holdout, so the holdout pair reads item 23's recorded `live-1400` sessions, as item
    43 does.
  - **The holdout is not clean for this question.** Item 43 has already been read there for the
    ungated arms at these widths, and that read chose them. It is judged as declared, but a holdout
    pass is weaker evidence than item 43's. Before any proposal, the fresh sessions after 2026-10-12
    are read too.
  - **Both runs are provisional:** MEIC validation has not unlocked. The holdout spends once per arm
    through `unvalidated_holdout`.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - the paired difference against `live-1400` (one session one observation) has a mean above zero
    and a one-sided t above 2;
  - Holm across the two arms;
  - the paired difference positive in each time-half of the window;
  - the arm's own mean net above zero, and still positive at **1.5× fees**;
  - its net over buying power at least `live-1400`'s over the same sessions;
  - then the holdout: the paired difference with a mean above zero and a one-sided t above 2.
- **Declared limits (B11):** item 43's: 60 s ticks; strikes beyond the stored ~100 points do not
  exist here; a stop fills under the fill model; one width per arm.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/meic_wing_width_gated_item50.py --window design|holdout` builds a
  scratch MEIC arm registry from the machine's and runs `cherrypick.backtest.runner`. Its arithmetic
  is item 43's, loaded from that script. Results go under the backtest data directory only; this
  plan records the verdict.
- **Decides:**
  - **A pass:** item 43's pass branch, on the gated arm. After MEIC validation unlocks and the fresh
    sessions agree, a proposal moves `live.arm`'s width at a declared boundary, floor and ceiling
    kept, with the kill criteria and the buying-power cap re-derived from that arm's replay.
  - **A fail while the ungated twin beats it:** the gates and the wider wing work against each other.
    No live change; whether a width-aware floor is worth declaring is read from the reported pairs.
  - **A fail or no verdict otherwise:** live stays at 10 wide with its gates, and item 43's pass is
    read as a result about the ungated rule only.

### 51. Dropping the call side when the VIX curve is stressed

*Source: the user, 2026-11-05, after a session whose VIX curve inverted forty minutes after the open
and stayed inverted, VIX9D its peak for most of the day: "is this something to gate on?" An
exploratory look the same day, over 2026-01-26..2026-10-12 with intraday VIX bars from the broker's
feed, read three things, recorded here in words only: on inverted readings the rest of the day moved
more against what VIX1D priced, most clearly before midday and when SPX had barely moved yet; the
hourly break-even condor's entries made while inverted lost, nearly all of it on one episode
(March to early April 2026); and the loss sat on the call side, not the put side. That look spent
2026-01-26..2026-10-12 for this question. Declared here before any of the rest is read.*

- **Question:** when the VIX curve is stressed, read at the open (part 1) or at the entry's hour
  (part 2), does the condor do better as its put side alone: the same entries, with the call side
  never opened?
- **Where the edge would live:** **avoiding a losing side**, not a new premium. On stress days put
  skew is rich, so the 12-delta put sits far away with a fat credit while the call sits close for a
  thin one, and sell-offs carry sharp relief rallies through it. The edge, if real, is a side whose
  expectation turns negative on those days.
- **Look-alikes:** items 41 and 44 (entry gates); MEIC's live call-delta ceiling; MEIC's VIX, VIX1D
  and ATR pauses, switched off in `pm-200` and never tested at real quotes; bwb's VIX9D/VIX gate
  (modelled only); the GEX sign gate and the VIX-expiry gate (both failed).
- **Rival explanations, each with its check:**
  - *One episode:* stress clusters in time. **Check:** the paired difference must be positive in
    both time-halves, and is reported by year and with each stress episode removed in turn.
  - *The move already made:* a curve stressed at the open often follows a large overnight move.
    **Check:** reported by SPX's move from the open to each entry, in bins fixed here (under 0.5%,
    0.5–1%, 1% or more), and by the overnight gap.
  - *Less risk, not an edge:* a put side alone holds a different maximum loss. **Check:** net over
    buying power reported for both, and the verdict is read alongside it.
  - *Fee savings:* a side never opened pays no fees. **Check:** the variant must pass with the call
    side's fees not credited back (judged), and is also reported with them credited.
  - *A blurry signal:* the open catches about half the sessions the intraday curve inverted on, and
    flags others that never inverted. **Check:** part 2 reads the curve at the entry's hour.
  - *A second source's errors:* **Check:** part 2's validation against the broker's bars.
  - *Six looks a part:* **Check:** Holm across each part's six cells; the arms, states and bins are
    fixed here.
- **The structure:**
  - **Bases**, read from existing runs, no new replay: `be` (item 42's break-even condor at its own
    wings), `live-1400` (item 23's and item 43's live rule, gates on) and `w15` (item 43).
  - **Variant**, per base: on a flagged session, every entry's call side is removed. Its net is the
    condor's net less the call side's: the call legs' P&L as they traded, less half the trade's fees
    (two of its four legs). The put side keeps the stop it traded with, an order a put spread alone
    can carry. On an unflagged session the variant is the base.
  - **Flags**, from the exchange's daily files at the open, both judged: **inverted**, VIX over VIX3M
    at 1 or above; **front hump**, VIX9D over VIX at 1 or above with VIX under VIX3M.
  - Six cells: three bases by two flags.
- **Measured:** per flagged session, the variant's net less the base's (the call side's net with the
  sign reversed), in dollars at one condor.
- **Window and sample:**
  - **Design:** 2022-05-16 to 2025-06-30, the runs items 42 and 43 already hold. Fewer than 30 flagged
    sessions in a cell is no verdict for that cell.
  - **Holdout:** 2025-07-01 to 2026-01-23, which no look has touched, and every session after
    2026-10-12 once the store is extended. 2026-01-26..2026-10-12 is reported, never judged. Fewer
    than 20 flagged sessions is no verdict; the holdout is re-read as sessions accrue.
  - **Provisional:** MEIC validation has not unlocked.
- **Pass-or-fail rule**, per cell, all must hold:
  - the paired difference has a mean above zero and a one-sided t above 2, one session one
    observation;
  - Holm across the six cells;
  - the paired difference positive in each time-half;
  - still positive with the call side's fees not credited back, and with the best year removed;
  - then the holdout: the paired difference with a mean above zero.
- **Part 2, the curve at the entry's hour:** the broker's feed keeps about three months of 5-minute
  and ten months of hourly index bars, but Yahoo's public hourly bars for VIX, VIX9D and VIX3M reach
  back to 2024-01-19 (probed 2026-11-05). The same variant, flagged by the curve at each entry's
  time (the close of the last hourly bar finished by then; inverted and front hump as above), judged
  with the same rule:
  - **Validation first:** over 2026-01-26..2026-11-05, where both sources hold hourly bars, Yahoo's
    closes must match the broker's (`vol_curve_bars.db`) within 1% on at least 95% of shared bars, and
    the state they give must agree on at least 95% of shared readings. Otherwise part 2 runs on the
    broker's recorded bars only, forward.
  - **Design:** 2024-01-19 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-01-23, and sessions after
    2026-10-12 as the store is extended; 2026-01-26..2026-10-12 reported only. Fewer than 20 sessions
    with an inverted reading at an entry is no verdict for a cell.
  - Part 2's six cells take their own Holm; parts 1 and 2 are read side by side, neither alone
    decides.
  - Yahoo's bars are fetched by script into `~/.cherrypick` for personal use, never into the repo.
  - `vol-curve-bars` records the broker's bars from 2026-11-05 on, so the 5-minute reading accrues
    forward and is reported beside the hourly one.
- **Declared limits (B11):** the variant is the condor's put side as it traded, not a replay of a
  put spread entered alone: a put-only entry could fill, refuse or stop differently, and its credit
  floor would read differently. The open's curve is a daily print. 60 s ticks, as items 42 and 43.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new vendor fetch. A script reads the existing runs' per-entry ledgers (`ic_trades`,
  `ic_spread_legs`) and the exchange's daily VIX, VIX9D and VIX3M files; for part 2, Yahoo's hourly
  bars (a fetch step into `~/.cherrypick`) and the recorded `vol_curve_bars.db`. Results go under the
  backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** not a live change. It earns a replay of the real thing: a put spread entered alone and
    a call moved further out on flagged sessions, which needs an optional per-side delta in MEIC's
    strike selection (default off, so no running arm's measurement moves), declared as its own item.
  - **A fail or no verdict:** the call side stays, and the curve stays a reported column on the
    trades, re-read when part 2 has its sessions.

### 52. Diagonals across an earnings report: the short weekly takes the crush, the monthly long keeps its value

*Source: the user, 2026-11-06, after the earnings review. A 40-delta long in the next monthly and a
20-delta short in the weekly that expires just after the report, entered the afternoon before it, so
the short leg goes through the report and takes its fall in implied volatility while the monthly long
falls less. Also the textbook double diagonal, one diagonal picked against the skew, and a filter for
a cheap back month. Declared before any of its inputs are fetched.*

- **Question:** does a diagonal entered the session before a report, short a weekly that expires after
  it and long the next monthly, earn after costs when closed at the reaction session's close, more than
  the same diagonal on the same name four weeks from any report?
- **Where the edge would live:** the **term structure around an event** (the report weekly's implied
  volatility collapses after the report while the monthly's moves much less), and for arm C a
  **selection signal** (the 25-delta risk reversal, which the 2026-10-13 study found contrarian at 53%
  out of sample). **What would falsify it:** the mean net at or below zero after costs; or positive,
  but the no-report control earns as much (ordinary calendar decay, not the report); or the back month
  falls with the front, as the 2026-11-04 check of one name suggested (post-report front volatility near
  1.07 times the ex-event base), so the long leg gives back what the short earned.
- **Look-alikes, said out loud:** the retired `atm_calendar` and `double_calendar` paper books (both
  lost heavily, 2026-07-15 to 10-15: at-the-money, so a move past the strike costs them; this item's
  strikes sit away from the money and the double diagonal's longs are wings); the 2026-10-17 time-spread
  screen (step 0 separated calendar winners only weakly); item 31 (the module's weekly fly, condor and
  spread, whose G1 gate is the rich-premium selector); item 47 (a monthly strangle across the report).
  The expected-move fly and the navigator history found single-name event premium about fair at mid.
- **Events:** item 31's list and timing (the 158 names the liquidity verdict calls tradable, hindsight,
  B11; stated-timing Dolt `earnings_calendar` rows; item 31's entry and reaction sessions). Item 31's
  functions are imported, so the two cannot drift. Each event must also have, at the entry session's
  close: a close of at least $10; a weekly expiring on or after the reaction session and within 9
  calendar days of the report; the next standard monthly at least 14 calendar days after that weekly;
  every leg two-sided, with its spread at most 15% of its mid; combined open interest at least the
  earnings module's floor on each expiry; and an expected move of at least $0.90 (0.85 times the
  weekly's at-the-money straddle). An event that fails one is dropped and counted by reason.
- **Strikes:** by delta at the entry session's close, from the chain's own greeks where present, else
  solved from the mid with `core.american` and the name's trailing dividend yield; the listed strike
  nearest the target delta. One contract a leg.
- **Arms** (all judged, Holm across them):
  - **A-call:** long the 40-delta call in the monthly, short the 20-delta call in the weekly.
  - **A-put:** the same on the put side.
  - **B1:** both of A's diagonals together (longs at 40 delta, inside the shorts).
  - **B2, the textbook double diagonal:** short the 20-delta call and put in the weekly, long the
    10-delta call and put in the monthly (wings outside the shorts).
  - **C, against the skew:** one of A's diagonals, the side picked from the 25-delta risk reversal at
    entry: the call side when puts are priced richer, the put side when calls are. The two cuts are the
    risk-reversal terciles of the design window; the middle tercile takes no trade.
- **The cheap-back-month split, on every arm:** the monthly's at-the-money implied volatility at entry
  against the name's own trailing 252 sessions of the same measure (from Dolt `options.option_chain`,
  leaving out the five sessions either side of earlier reports). `cheap` is the bottom tercile of the
  design window. Each arm is reported whole and `cheap`; the `cheap` cut of each arm is judged as its
  own arm under the same Holm family.
- **The fills:** opened at the entry session's end-of-day quotes at mid less the suite's slippage (0.125
  of the spread, `fees.slippage_dollars`, per leg); closed at the reaction session's end-of-day quotes
  at mid plus the same; fees per contract per leg from `cherrypick.core.fees`. A leg with no two-sided
  exit quote is closed at its intrinsic value against the reaction close plus its entry spread, and the
  count is reported. Stress: 1.5x fees and half the spread, because the 2026-11-05 review found the
  slippage cap light on wide wings.
- **Exits:** judged on the **reaction session's close**. Two declared variants, reported, not judged:
  the next session's close, and holding the short to its expiry's close with the long closed then.
- **Measured:** net per trade in dollars, and as a share of the debit paid. The credit or debit and the
  worst trade are reported beside it.
- **The control:** item 31's control session (the same weekday four weeks earlier, then later, then five
  weeks earlier, with no report from three sessions before it through the monthly's expiry): the same
  arm rule on that session's weekly and next monthly, closed at the next session's close. Paired per
  event. An event whose control has no weekly is left out of the paired difference and counted.
- **Windows:** item 31's: design 2020-01-22 to 2023-12-31, holdout 2024-01-02 to 2026-07-14. Time-halves
  split at 2022-07-01; name-halves by `name_half`. Weeklies were listed on fewer names before 2022, so
  the design window leans to large names; the count of names per year is reported.
- **Pass-or-fail rule (per arm):** in the design window, the mean net above zero with a one-sided
  date-clustered t above 2 (Holm-adjusted across the arms); the paired difference over the control
  above zero with a t above 2; above zero in both time-halves and both name-halves; above zero at the
  stress and with the best five trades removed. Then, in the holdout, the mean net and the paired
  difference are both above zero. Fewer than 150 design trades or 100 holdout trades is no verdict. The
  holdout is read after the design whatever the design shows, and counts only after a design pass.
- **Declared limits (B11):** end-of-day quotes, not the 15:35 scan's; no profit target, stop or roll
  inside the hold; early assignment of a short weekly that ends in the money is not modelled (the judged
  exit closes before it matters); the tradable label is hindsight; deltas from end-of-day greeks.
- **Data:** the licensed end-of-day chains, fetched as research-queue rows after item 31's study: the
  report weekly and the next monthly on the entry and reaction sessions (and the next session, for the
  day-2 variant), for each event and its control; Dolt for the back-month history and the skew cuts.
  A script `packages/backtest/scripts/earnings_diagonal_item52.py requests|study` writes the requests and runs the study;
  it is written and reviewed before anything is fetched. Results stay under the backtest data
  directory; the register records verdicts only.
- **Decides:**
  - **A pass:** not a live change. Each passing arm becomes a paper strategy in the earnings module at a
    declared boundary, under the liquidity verdict and the 2026-11-06 guards, read on reports after
    2026-07-14 first.
  - **A fail:** diagonals across a report are closed with the calendars. If B2 fails with the `cheap`
    cut too, the back-month wing does not rescue a short report strangle, and item 47's verdict is read
    beside it.
- **Clarified 2026-11-06, before any fetch** (what the script `packages/backtest/scripts/earnings_diagonal_item52.py`
  does where the stores or the text left a choice):
  - The licensed end-of-day chains carry no greeks, so every delta is solved from the mid with
    `core.american` at zero rate and the name's trailing-year dividend yield (broker dividend history
    over the entry close). A name absent from that history is dropped (`no_dividend_record`); a name the
    history lists with no dividends takes yield 0.
  - Open interest comes from the separate open-interest store, fetched as its own queue row
    (`fetch-oi`); the floor is the earnings module's 2,000 combined on each expiry.
  - Which weeklies exist is found by staged requests: the store answers a (name, entry session, Friday)
    request complete or empty. A report week with no listed weekly is dropped as `weekly_unlisted`.
  - The stress lifts the 15%-of-mid slippage cap, so half the spread is half the spread on wide wings.
  - A leg with no two-sided exit quote is closed adversely both ways: a short bought back at intrinsic
    plus its entry spread, a long sold at the larger of zero and intrinsic less its entry spread.
  - `rr25` is the expected-move fly study's definition (`scripts/emfly_history.py`), read on the report
    weekly's entry chain with the same solver.
  - The cheap measure is the third-Friday monthly nearest 30 days out (14 to 60), the mean of the call's
    and put's `vol`, on the latest Dolt day up to two sessions before entry, against the trailing 252
    sessions excluding five sessions either side of reports of the name. Fewer than 60 history days is
    no reading: the event stays in the whole arms and out of the cheap cuts.
  - Holm adjusts the net test only, as declared; the paired difference is t above 2 unadjusted. The
    stricter reading (Holm on both) is reported beside the verdict, not judged.
  - The control gets the leg checks (two-sided, spread at most 15% of mid) and not the event-level
    filters (close, expected move, open interest).

### 53. The time exit for short premium opened inside 30 DTE

*Source: the user, 2026-11-06. The manage package's 21-day time exit fired on the first day for any
trade opened that close to expiry, so manage now skips it for a trade opened inside it and manages that
trade by its 50% take profit, its stop and the close three days out. The 21-day exit was tested only on
trades opened about 45 days out (the 2026-10-20 strangle management test). Declared before the design is
run; the plan step has only counted the cells.*

- **Question:** for short premium opened at 7, 14, 21 and 28 DTE, does any management beat manage's new
  default after costs, on the same trades, in both windows?
- **Where the edge would live:** **exit timing** inside the last weeks, where gamma is highest. **What
  would falsify a challenger:** its paired difference over A at or below zero after costs, or a worse
  tail than A's in either window.
- **Look-alikes, said out loud:** the 2026-10-20 strangle management test (45 DTE entries: 50%-or-21-DTE
  stayed, both stops failed); the MEIC stop backtests (0DTE stops lost); item 25 (the skate expiry).
- **Trades:** on each standard monthly expiry in the store, for each target DTE, the stored session whose
  days to expiry are the target to 3 more, the nearest to the target. One-lot SPY:
  - **strangle:** short the out-of-the-money call and put whose |delta| is nearest 0.16, two-sided only;
  - **condor:** the same shorts, long wings at the listed strike nearest 1% of the entry spot beyond each.
- **Arms**, on the same trades:
  - **A** (manage's default since 2026-11-06): 50% take profit; manage's credit stop (a loss of 1x the
    credit, or half the max loss when that is smaller); close at 3 DTE.
  - **B:** A plus a time exit at round(entry DTE x 21/45) days left, the share of life the 21-of-45 rule
    keeps (7 at 14 DTE, 10 at 21, 13 at 28). At 7 DTE it is the 3-DTE close, so B is not judged there.
  - **C:** 50% take profit and the 3-DTE close, no stop.
  - **D:** hold to the 3-DTE close (the control).
- **Marks and fills:** the store's 15:45 ET mids, one a session. A trigger fires on the first mark that
  reaches it, checked in the order 3-DTE close, stop, take profit, B's exit, and fills at that mark.
  Sold and bought back at mid with the suite's slippage (`fees.slippage_dollars`) and per-leg fees
  (`fees.ic_open_fee`, `fees.ic_close_fee`) each way. Stress: 1.5x fees and a quarter of the spread. A
  leg without a two-sided quote on a mark holds every trigger but the 3-DTE close that day; at a forced
  close it is priced adversely (a short at intrinsic plus its entry spread, a long at intrinsic less it,
  never below zero), and the count is reported.
- **Measured:** net per trade in basis points of 100 x the entry spot (so the years add up); dollars,
  the win share, the exits by reason, the worst trade and the worst-5% mean beside it.
- **Windows:** design entries 2017-01-01 to 2021-12-31; holdout entries 2022-01-01 to 2026-12-31, read
  after the design whatever it shows. Fewer than 40 trades in a cell's window is no verdict for that cell.
- **Pass-or-fail rule:** 22 tests, one per (structure, entry DTE, challenger), Holm at 0.05 on the
  one-sided t of the paired difference over A (each trade is its own expiry, so its own cluster). In
  the design: the difference above zero under Holm; above zero at the stress; above zero with the best
  five removed; and the challenger's worst-5% mean no worse than A's. Then in the holdout: the
  difference above zero and the tail no worse. Each arm's own net is reported, not judged.
- **Declared limits (B11):** once-a-session marks, so a stop or a target between marks fills at the next
  one (every arm reads the same marks, so the paired difference shares the bias); monthly expiries only,
  so one entry a month per entry DTE, not weekly, since the store holds no SPY weeklies; early assignment
  and ex-dividend exercise not modelled; deltas are the store's.
- **Data:** the licensed `SPY-monthly-1545.db` (`packages/backtest/scripts/fetch_spy_monthly_1545.py`), already stored; no
  fetch. `packages/backtest/scripts/time_exit_entry_dte_item53.py plan|design|holdout` writes under
  `results/research/item53/`; the register records verdicts only.
- **Decides:**
  - **B confirmed for an entry DTE:** a proposal to give manage a scaled time exit for trades opened at
    that DTE, in place of `skip_if_entered_inside`, at a declared boundary.
  - **C confirmed:** a proposal to drop the stop for trades opened at that DTE.
  - **D confirmed:** a proposal to drop the 50% take profit for them.
  - **Nothing confirmed:** manage's default stands (`skip_if_entered_inside` on, arm A) and the question
    is closed. Whether short-dated premium earns at all is reported, not decided here.

### 54. Does the front/back IV ratio predict a time spread's profit?

*Source: the user, 2026-11-06, with the time-spread scanner (packages/manage/README.md). The
scanner orders its calendars and diagonals by the front week's IV over the back month's and builds a
"loses with the stock unchanged" verdict per structure; neither has been tested. Declared before any
chain is fetched; the plan step only counts the requests.*

- **Question:** among the scanner's own structures, does a higher front/back ratio mean a better result
  after costs, is the top third by ratio profitable on its own, and do the structures the builder calls
  "loses unchanged" do worse than the rest?
- **Where the edge would live:** a **term-structure premium**: the front week priced above what the stock
  then does. **What would falsify it:** no positive rank relation between the ratio and the net, and a
  top third that does not make money after costs, in either window.
- **Look-alikes, said out loud:** the earnings time-spread step 0 (#348: nothing made money, the "loses
  on an unchanged stock" verdict the only separator, exploratory); the calendars module's unconditional
  SPY double calendars; the earnings navigator (lost after costs).
- **Trades:** the 40 names the liquidity verdict calls tradable with the highest median dollar volume
  today (a hindsight label, B11), entries every second Monday (the next trading day after a holiday)
  2016-01-04 to 2026-09-28. The front is the weekly expiry 5 to 16 days out nearest 11 days, the back
  the standard monthly 30 to 75 days out nearest the middle. The structures are built by the scanner's
  own builder (`cherrypick.manage.timespreads.structures`) on the stored entry chains, and one of each
  kind is held: the put and call calendar at the strike nearest the stock, the put and call diagonal
  whose long is nearest 0.65 delta.
- **The ratio:** front IV over back IV of the at-the-money put calendar's legs, solved from their mids at
  the stock's close. An entry whose at-the-money calendar fails its gates has no ratio and no trade
  (counted).
- **Fills and exit:** entry at each leg's mid with the suite's slippage (`fees.slippage_dollars`) and
  per-leg fees; held to the short's expiry, where the short is worth its intrinsic on that close and the
  long is sold at the stored chain's mid that session less the same slippage, with the closing fees.
  Stress: 1.5x fees and a quarter of the spread. A split inside the trade drops it; a long not quoted
  two-sided at the exit drops it (counted).
- **Measured:** the net in percent of the debit (a time spread's whole risk).
- **Windows:** design entries 2016-01-01 to 2020-12-31; holdout 2021-01-01 to 2026-12-31, read after the
  design whatever it shows. Fewer than 40 trades in a test's window is no verdict.
- **Pass-or-fail rule:** 12 tests (4 structures x ratio rank, top third, verdict), Holm at 0.05 on the
  one-sided p in the design: the Spearman rank correlation of the ratio with the net above zero; the top
  third's mean net above zero with sessions as clusters; the mean net of the rows not called "loses
  unchanged" above that of the rows called so (Welch). A design pass also needs the same above zero at
  the stress and with the best five sessions removed. The holdout confirms it only with the same sign at
  p < 0.05.
- **Declared limits (B11):** the hindsight universe; end-of-day marks only, held to the short's expiry
  (no take profit or stop tested here); early assignment not modelled; the store carries no open
  interest, so the leg bars' open-interest test is not applied (the cost gate and two-sided quotes are);
  the IVs are Black-Scholes at the scanner's rate with no dividends.
- **Data:** end-of-day chains from the licensed `eod_chains.db`, fetched by the plan's request file
  (three chains a trade: front and back at entry, the back at the front's expiry) through the research
  queue's `fetch-chains`; closes and splits from the technicals history store.
  `packages/backtest/scripts/time_spread_ratio_item54.py plan|design|holdout` writes under `results/research/item54/`; the
  register records verdicts only.
- **Decides:**
  - **A ratio test confirmed for a structure:** the scanner may rank that structure by the ratio, and
    its "hypothesis, untested" label comes off for it.
  - **The verdict test confirmed:** the scanner drops "loses unchanged" rows of that structure.
  - **Nothing confirmed:** the ratio stays an untested ordering, labelled so, and the scanner stays a
    convenience, never presented as a source of trades.

### 55. Does a defined-risk index collar improve a long-delta book after costs?

*Source: the user, 2026-11-06. The manage package sizes an XSP vertical when the book's beta-weighted
delta leaves its band (`hedge.py`); it now also offers a collar, the put debit spread funded by a call
credit spread, labelled "no tested edge, research item 55". The user is not entering one; this declares
the test that decides whether the label may come off. Declared before the design is run; the plan step
has only counted the cycles.*

- **Question:** for a long-delta book, does a defined-risk collar do better than no hedge, and better
  than either single vertical manage already offers, once return is set against tail risk and costs are
  paid?
- **Where the edge would live:** **tail insurance paid for by capped upside**: a fall is covered by the
  put spread and the call spread's credit pays for it. **What would falsify it:** the collar's
  return-per-tail-risk ratio at or below the bare book's, or below the put spread's alone (the funding
  is not worth the cap), or a worse tail than the comparison arm's, in either window.
- **Look-alikes, said out loud:** the flies hedge overlay (a cheap single long as a hedge: paid twice,
  recovered little, listed under "Not worth revisiting"); the curve and contango studies (a hedge's
  cost eating its edge); the position-management ruleset's treatment of the XSP hedge (a convenience,
  not a rule).
- **Cycles:** one per standard monthly expiry in the store, entered at the stored session whose days to
  expiry are 45 to 48, nearest 45, and closed at the first session three or fewer days from expiry.
  The plan step found 60 design cycles and 57 holdout cycles; three expiries had no cycle (two with no
  session in the entry window, one with no exit mark).
- **The book:** 100 SPY shares, a delta-one stand-in for a long-delta options book; its change is the
  share move. SPY stands in for XSP and SPX (the same index, and the one stored chain history with
  deltas back to 2017).
- **Arms**, on the same cycles, the hedges each scaled in fractional units to cut 20 shares of the
  book's delta at entry (so the arms differ in shape and cost, not size). The strikes and widths are
  `hedge.py`'s:
  - **N:** no hedge (the control);
  - **C:** a call credit spread, the short nearest 0.30 delta, the long five points above;
  - **D:** a put debit spread, the long nearest 0.40 delta, the short five points below;
  - **K:** D plus a call credit spread five points wide whose short, of |delta| from 0.05 to under
    0.5, brings the combined net at mid nearest zero (a tie to the strike further out). A cycle where no
    strike gets within 0.25 a share of zero is dropped from every arm and counted.
- **Marks and fills:** the store's 15:45 ET mids. Each hedge leg at mid with the suite's slippage
  (`fees.slippage_dollars`) and per-leg fees (`fees.ic_open_fee`, `fees.ic_close_fee`) each way; a
  leg without a two-sided quote at the close is priced adversely (a short at intrinsic plus its entry
  spread, a long at intrinsic less it, never below zero), and the count is reported. Stress: 1.5x fees
  and a quarter of the spread.
- **Measured:** the cycle's net in basis points of 100 x the entry spot (the share move plus the
  hedge's net of costs), each arm's mean, win share, worst cycle and worst-20% mean, and beside them what
  the hedge gave up on average and in the cycles where the book lost. The score is the **ratio**: the
  mean over the absolute mean of the worst 20% of cycles, the denominator never under one basis point.
- **Windows:** design entries 2017-01-01 to 2021-12-31; holdout 2022-01-01 to 2026-12-31, read after the
  design whatever it shows. Fewer than 40 cycles in a window is no verdict.
- **Pass-or-fail rule:** 5 tests (K against N, C against N, D against N, K against C, K against D),
  Holm at 0.05 on the one-sided p that the first arm's ratio is not above the second's, from a seeded
  stationary bootstrap of the paired cycles (mean block of two cycles, since neighbours overlap by
  weeks; 10,000 resamples). In the design: the ratio difference above zero under Holm; above zero at the
  stress; above zero with the five cycles on which the first arm gained most removed; and its worst-20%
  mean no worse than the second's. Then in the holdout: the difference above zero at p < 0.05 with the
  tail no worse. Each arm's own numbers are reported, not judged.
- **Declared limits (B11):** a 45-day cycle a month, so about 60 cycles a window and the tests are
  coarse; once-a-session marks and no managing before the close; early assignment and dividends on SPY
  are not modelled (the real hedge is cash-settled and European); the book is shares, not an
  options book, so how a hedge interacts with theta and gamma already held is not tested; the call
  spread's strike is chosen at the entry mid, so the realised net is zero only before costs; fractional
  units for equal delta, where a real 1-lot hedge is lumpier.
- **Data:** the licensed `SPY-monthly-1545.db` (`packages/backtest/scripts/fetch_spy_monthly_1545.py`), already stored; no
  fetch. `packages/backtest/scripts/index_collar_item55.py plan|design|holdout` writes under
  `results/research/item55/`; the register records verdicts only.
- **Decides:**
  - **K confirmed against N, C and D:** the "no tested edge" label comes off the collar, with the
    holdout's words in its place, at a declared boundary.
  - **K confirmed against N only:** a vertical is the better hedge; the collar keeps its label.
  - **C or D confirmed against N:** reported as evidence for the existing hedge; manage's confidence
    for it is revisited at a declared boundary.
  - **Nothing confirmed:** the collar stays offered, labelled untested, and a book that needs a hedge
    is no better off for it than the single verticals show.

### 56. The wide wing when its floor allows, else live's 10: item 50's arms composed tick by tick

*Source: the user, 2026-11-07, after item 50's report: "I'd like the solution to this as well". Item 50
failed both gated wide arms against `live-1400`, but on the sessions where both entered, each wide arm
did better than live's 10: the trade it takes is better, and the credit floor, a share of the width,
lets it enter too rarely to win over every session. This rule keeps the better trade where the floor
allows it and the 10 where it does not. The idea came from item 50's figures in both windows, so it
is declared here knowing neither window is clean; the clean check is named below.*

- **Question:** does live's rule, entering at the first tick either width's gates pass and taking
  the 15- (or 20-) point wing whenever that width qualifies at or before the 10, earn more per session
  than live's 10 alone?
- **Where the edge would live:** **premium**, with width as payoff shaping, as items 43 and 50. The
  floor decides each session which width can be sold.
- **Look-alikes:** item 43 (the widths ungated, passed against an ungated 10); item 50 (the widths
  gated, failed against `live-1400`); item 44 (the stabilization gate across widths).
- **Rival explanations, each with its check:**
  - *Hindsight in the choice:* a fallback chosen per session by which width did better would win by
    construction. **Check:** the width is chosen from the two entry times alone, the first passing
    tick, the wide one on a tie; the outcome never enters the choice, and a test flips every outcome
    and shows the choice does not move.
  - *The windows were already read:* item 50's design and holdout prompted this. **Check:** the
    verdict is judged as declared and reported as provisional and seen; a proposal waits for the
    sessions after 2026-10-12, read once 100 are stored.
  - *Paying more by risking more:* **Check:** the arm's net over buying power must be at least
    `live-1400`'s over the same sessions.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves.
  - *Fees:* **Check:** the arm's own net is still positive at 1.5× fees.
  - *Two runs mixed in the holdout:* item 23 spent `live-1400`'s holdout, so the holdout composes
    item 50's wide run with item 23's recorded `live-1400` run, as item 50 judged them. **Check:**
    each run's id is written beside the verdict.
- **The structure:**
  - `live-1400` is item 50's base: the registry's `pm-200` with entries 14:00–14:30, gates and all.
  - `f15` and `f20`: in each session, the 15- (or 20-) point entry if item 50's `g15` (`g20`) entered
    at or before `live-1400`, else `live-1400`'s entry, else no entry (at zero). Both arms enter at
    most once a session at the first tick their gates pass, over the same ticks, with nothing but the
    width different, so the composition is the rule replayed tick by tick. A session with two entries
    in either arm stops the study.
  - **Reported, never judged:** how often each width was taken, the sessions taken at 10 though the
    wide width entered later in the window, and the fallback against item 50's gated wide arm alone.
- **Costs:** MEIC paper's own model, as item 50.
- **Measured:** each session's net in dollars at one condor, the taken entry's; each session's buying
  power, the taken entry's.
- **Window and sample:** item 50's runs over the 60 s vendor store.
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, counting only
    after a design pass.
  - **Neither window is clean.** Both are judged as declared; the result is read as provisional and
    seen. **The clean check:** the sessions after 2026-10-12, composed the same way once item 50's
    arms are replayed over them, read once 100 are stored.
  - **Provisional:** MEIC validation has not unlocked. Fewer than 100 sessions is no verdict.
- **Pass-or-fail rule**, item 50's, per arm, all must hold:
  - the paired difference against `live-1400` (one session one observation) has a mean above zero
    and a one-sided t above 2;
  - Holm across the two arms;
  - the paired difference positive in each time-half of the window;
  - the arm's own mean net above zero, and still positive at **1.5× fees**;
  - its net over buying power at least `live-1400`'s over the same sessions;
  - then the holdout: the paired difference with a mean above zero and a one-sided t above 2.
- **Declared limits (B11):** item 43's and item 50's: 60 s ticks; strikes beyond the stored ~100
  points do not exist here; a stop fills under the fill model. The composition assumes one entry a
  session in each arm and refuses otherwise.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store and no new replay. `packages/backtest/scripts/meic_wing_fallback_item56.py --window
  design|holdout` reads item 50's results and both runs' ledgers (entry times, buying power) and
  writes under the backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** nothing changes live yet. The fresh sessions are read when 100 are stored; if they
    agree and MEIC validation has unlocked, a proposal at a declared boundary teaches the live rule
    to fall back from the wide wing to 10 at the tick, with the kill criteria and buying-power cap
    re-derived from the composed sessions.
  - **A fail or no verdict:** live stays at 10 wide with its gates, and item 50's better wide trades
    are read as too rare to use.

### 57. Item 46's lone pass out of sample: the index 10-delta put at 7 days on the weekly expiries item 46 never read, hedged and unhedged

*Source: the user, 2026-11-07 ("go ahead"), after item 46's result. Item 46 passed exactly one of its
forty cells, the equity-index 10-delta put at 7 days on the standard monthly expiries, and its own
robustness read called it a lone peak among its tenor neighbours. Its pass branch makes that cell a
proposal for a paper arm, declared as its own item, with the sessions after 2026-10-30 read first. One
7-day trade a month cannot reach item 46's bar of 80 cycles in any useful time, so waiting for new
monthly cycles answers nothing. Item 46 never read the weekly expiries, and a 7-day trade into a
non-monthly expiry occupies a different week from every monthly 7-day trade, so those weeks are an
untouched sample of the same trade. Declared before any weekly path is fetched.*

- **Question:** does the cell that passed item 46, the equity-index 10-delta put sold 7 days before
  expiry and held to it, also earn money after costs on the weekly expiries item 46 never read, with
  the daily forward hedge and without it?
- **Where the edge would live:** a **risk premium**, item 46's: buyers pay above expected variance
  for protection against the index falling. The unhedged arm adds a second reading: whether the premium
  survives with the forward's drift left in, which is what a paper arm without a hedge would face.
- **Look-alikes:** item 46 (the same cell, on the monthly expiries; this is its out-of-sample read, said
  out loud); item 16 (put credit spreads on metals funds, failed) and item 14 (credit-spread selection,
  failed), both defined-risk spreads rather than a naked hedged put; item 22 (an overnight SPX condor,
  premium about fair at mid). `cherrypick hypotheses --similar` on this item's tags names no rejected
  row; the register's nearest row is item 46's, passed.
- **Names:** the equity-index group only: SPX (the SPXW weekly expiry, PM-settled, cash), SPY, QQQ and
  IWM, item 46's. The names are today's choice (hindsight, B11).
- **Cycles:** every weekly expiry from 2016-03 through 2026-10-16: the Friday, or the Thursday when
  the Friday is a holiday, that is **not** a standard monthly (item 46's third Friday, or the session
  before it). The unit is the cycle. A holiday Friday moves its expiry, and so its 7-day entry, to the
  Thursday, which in a handful of weeks shares a session with a monthly's trade; those weeks are left
  out, listed in the result file, and the calendar check that no remaining trade overlaps a monthly
  7-day trade is part of the study. About 420 cycles are planned.
- **Entry:** the first session on or after expiry minus 7 calendar days, at its end-of-day quotes, as
  item 46.
- **Leg:** `put10` exactly as item 46 picks it: the put whose Black delta, on the parity forward at
  zero rate, is nearest 0.10. The strikes at 8 and 12 delta are **reported, never judged**.
- **Two judged arms**, one trade each, sold at entry and held to expiry:
  - `hedged`: item 46's trade, the position hedged to zero delta at every session's close in that
    expiry's forward, with item 46's 0.5 bp of hedge notional at each rebalance.
  - `unhedged`: the same entry and the same option costs and settlement fees, with no hedge and no
    hedge cost. The two arms differ by the hedge alone.
- **Exit and costs:** item 46's: settled at intrinsic against the expiry session's forward; an
  in-the-money SPX leg pays `core.fees`' cash settlement charge, an in-the-money ETF put its share-side
  delivery costs; slippage at 0.125 of the quoted spread on entry. Early assignment of the ETF puts is
  not modelled, so the ETF names are an upper bound.
- **Measured:** net P&L per trade in basis points of the forward notional at entry (100 x F a
  contract). Per cycle, the equal-weight mean over the names present, so SPX and SPY count once between
  them, as in item 46.
- **Pass-or-fail rule, per arm, all must hold:**
  - the mean net per cycle is above zero, with the one-sided p of item 46's Newey-West t (lag
    `ceil(7 / 30)` = 1) passing Holm at 0.025 **across the two arms**;
  - above zero in both time-halves (cycles expiring before 2021-06-01, and from it);
  - still above zero at 1.5x costs;
  - above zero on at least 3 of the 4 names, each on its own cycles;
  - fewer than 80 cycles is no verdict for the arm.
  - The study **passes** if either arm passes, **fails** if every arm with a verdict fails, and with no
    verdict on either it is no verdict.
- **Reported beside, never judged:**
  - the worst cycle, `drawdown_range` on the per-cycle nets, and `max_size` at 10% of the account, per
    arm;
  - the strike neighbours at 8 and 12 delta, read as a plateau or a lone peak;
  - **the forward read:** the monthly and the weekly cycles expiring after 2026-10-30, as they become
    available, per arm and per kind. The forward cycles are not in the judged sample.
- **Rival explanations, each with its check:**
  - *A lone corner of a 40-cell grid:* item 46's pass may be the one cell a forty-way search was
    bound to throw up. **Check:** this is a fresh sample, weekly expiries never read, judged on its own
    two-arm Holm; the cell was chosen before any weekly path was fetched.
  - *The same weeks as the monthly read:* a repeat of the same weeks would pass or fail for the same
    reasons. **Check:** only non-monthly weeks, with every week whose trade shares a session with a
    monthly's left out, and the disjointness checked on the calendar.
  - *The hedge doing the work:* a hedged result that vanishes without the hedge is the hedge's
    premium, not the put's. **Check:** the unhedged arm is judged beside it by the same rule.
  - *A crash the sample lacks:* a premium that pays until the index falls. **Check:** the worst cycle
    and `drawdown_range` are shown; 2018, 2020 and 2022 fall inside the time-halves; the peso
    explanation cannot be ruled out from history and is said as a limit.
  - *Costs:* **Check:** net of `core.fees` and, for the hedged arm, the hedge cost; still above zero at
    1.5x costs.
  - *One name carries it:* **Check:** above zero on at least 3 of the 4 names on their own cycles.
  - *Early assignment on the ETF puts:* **Check:** not modelled, so the ETF names are an upper bound,
    as item 46 said; the breadth rule includes SPX, which settles in cash.
- **Minimum detectable effect (B12):** computed in the coverage step, before any P&L is read, as item
  46 does: the per-cycle spread of the realised-variance term (half the entry dollar gamma times the
  squared daily forward moves to expiry) of this leg, `planned_mde` at the pass bar, both ends of the
  two-arm Holm ladder. It reads only the underlying's path and the entry quotes. The unhedged arm's
  own spread is wider by the forward's drift, so its MDE is larger than the one recorded.
- **Declared limits (B11):** only finished cycles count, so no position is open at the window's end.
  A trade whose entry or expiry session is missing from the path is dropped and counted. A crash the
  sample does not hold is not priced. The names are today's choice. The 7-day entry is a calendar rule
  fixed by item 46's pass, not tuned here.
- **Name split (B9):** does not apply: four index names that are one market. The 3-of-4 breadth rule
  stands in for it, as in item 46.
- **Data:** `packages/backtest/scripts/index_put_weekly_item57.py plan|coverage|study`, which loads item 46's script for
  every piece of arithmetic (forward, leg pick, hedge, trade, fees, Newey-West, cell statistics, judge,
  store access) and adds only the weekly calendar, a 10-day path request, the unhedged trade and the
  two-arm judge. `plan` writes the chain-path requests for the weekly expiries and `--through` extends
  them for the forward read; the fetch is a research-queue row; results stay under the backtest data
  directory (`results/research/item57/`).
- **Decides:**
  - **A pass:** a proposal for a paper arm, declared as its own item at a boundary. It first needs a
    home, a module that sells it, chosen by the user. Nothing changes until then.
  - **A fail:** item 46's pass is read as a lone corner, and the variance-premium question closes for
    these tenors.

- **Forward check (declared 2026-11-14, before any paper trade):** the weeklyput paper arm (`unhedged`) is read against this study by `run.py forward-checks`: each settled cycle's equal-weight mean `net_bp` from 2026-11-09, against the backtest's mean per cycle and the spread its own t implies. Collecting until 30 cycles; then kill at z of -2 or below, drift at -1 or below or a paper mean at or under zero, confirm otherwise. A kill is a recommendation, never a config change. Item 77 has since failed this trade under the three bars; the forward check reads whether paper even matches the backtest it was proposed from.

### 58. The closing fly: a 0DTE SPX iron fly sold at 15:55 and held to the settlement

*Source: a review of third-party community backtests on 2026-11-07 (kept local, per the source's
terms; none of its figures enter this repo). One family of tests recurred across symbols, wing
widths, authors and years once its pricing artifacts were removed: a short at-the-money 0DTE fly or
narrow condor entered in the last five minutes and held to the close. Nothing in this plan enters
later than 15:50. The user approved the test on 2026-11-07. Declared here before any of it is run.
No new fetch.*

- **Question:** does selling a 0DTE SPX iron fly (or a condor one strike wide) from the 15:55 quote,
  held to that day's settlement, earn after costs?
- **Where the edge would live:** the **premium**, in one place: the last five minutes of the
  session, including the closing auction. The hypothesis is that the 15:55 at-the-money price carries
  more variance than the five minutes deliver. Not a signal.
- **Look-alikes:** `cherrypick hypotheses --similar` on setup `entry-time`, neutral, `iron-condor`,
  0DTE names item 24 (MEIC's entry slot, 12:00 to 13:30 against 14:00, failed). That item, item 9
  (a 13:45 fly held to settlement, failed) and item 10 (a prior-close pin fly, failed) all read the
  same day's premium hours earlier. Items 19 and 22 entered at 15:50 but held across the night. None
  sold the last five minutes alone, so this is not a retest of a rejected row.
- **Rival explanations, each with its check:**
  - *Fills:* at-the-money 0DTE quotes at 15:55 were several dollars wide in 2022 and are a few
    ticks wide now. **Check:** the verdict is at the working price (halfway from mid to natural);
    mid, mid − $0.05 and natural are reported beside it.
  - *Fees:* four legs and up to two $5 settlement events against a five-minute premium. **Check:**
    still positive at 1.5× costs.
  - *The settlement print:* before 2024-05-13 the store's SPX close is the vendor's last underlying
    print, not the official close. A five-minute trade can be decided by that gap. **Check:** the
    mean on the sessions settled at the official close (`thetadata:index_eod`) must be positive; it
    is a pass check, not a description.
  - *Drift:* **Check:** nets split by the close's direction from the entry spot.
  - *A calm span:* **Check:** both time-halves positive; results by VIX band (the prior session's
    close) and by year.
  - *The tail:* **Check:** the five worst sessions reported with the verdict; the bootstrapped
    drawdown beside a pass.
- **The structure (declared by us, nothing tuned):**
  - SPXW expiring the same day, priced from the **15:55 ET** one-minute quote, spot from the same
    minute's trail.
  - **Arm `fly`:** short the call and the put at the listed strike nearest spot; long the call 10
    points above and the put 10 points below.
  - **Arm `condor`:** short the highest put at or below spot − 1 and the lowest call at or above
    spot + 1; each long 10 points further out.
  - One contract a structure. All four legs must be quoted two-sided; a session missing a leg, the
    entry minute (early closes) or a short strike is skipped and counted, by reason.
  - No stop, no adjustment, nothing closed: the structure settles at that day's SPX close.
  - The two arms are Holm-adjusted together.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`), as items 19 and 22: the
  four-leg open fee and $5 per in-the-money settlement symbol.
- **Measured:** each arm's net per session in dollars at one contract.
- **Window and sample:**
  - **Design:** 2022-05-16 to 2024-12-31, about 650 sessions. Read for the verdict.
  - **Holdout:** 2025-01-01 to 2026-11-06, about 460 sessions, the same rules unchanged. It is read
    **only after a design pass**.
  - Fewer than 100 entered sessions, or fewer than 50 settled at the official close, is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean net per session above zero, with a one-sided t above 2 (one session is one observation);
  - Holm across the two arms;
  - each time-half of the design window positive;
  - still positive at **1.5× costs**;
  - positive on the sessions settled at the official close;
  - then the holdout, with the same checks.
- **Minimum detectable effect (B12):** from the design window's own spread of session nets, recorded
  in the local result before the holdout is read. No comparable past result prices a five-minute
  hold, so none is used to plan this one.
- **Declared limits (B11):**
  - settlement uses `SPX-60s.db`'s `daily_closes`: the official close from 2024-05-13 and the
    vendor's last underlying print before; the two are reported apart and the official set is a
    check;
  - the monthly-expiry label is the calendar's third Friday, so an expiry moved to Thursday by a
    holiday is labelled a plain day;
  - the VIX band uses the prior session's close, known at entry; nothing reflects only today's state.
- **Declared descriptions, never filters:** net by weekday, Friday against the rest, the
  monthly-expiry Friday, the month's last session, VIX band, settlement source, the close's
  direction, year, and how many legs finish in the money. They are hypotheses for a later item,
  not reasons to re-choose this one.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - neighbours: entry at 15:50, 15:53 and 15:57; wings 5, 15 and 20;
  - costs at 1.5× and 2×; the bootstrapped drawdown and losing streak; the largest size inside a
    declared 10% of the account, passed at run time.
- **Data:** no new store. `packages/backtest/scripts/close_fly_item58.py` reads `SPX-60s.db` (the 0DTE chain at one
  minute, its spot trail and the daily closes) and Cboe's VIX history. Results go under the backtest
  data directory only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal for a paper arm, with the robustness report and a fill study on the live
    quote recorder before any size. The structure is cash-settled and defined-risk.
  - **A fail or no verdict:** closes the closing fly as specified. The same structure on QQQ or SPY
    is not pursued: those settle in shares, and the overnight assignment the backtests left out is
    a risk this item cannot price.

### 59. The 45-day IWM condor: 16-delta shorts, 5-delta wings, closed at half its credit or at 21 days

*Source: the same 2026-11-07 review of third-party community backtests as item 58 (kept local; none
of its figures enter this repo). Among tests held 30 to 45 days, a neutral IWM condor recurred with
these strikes and this management. Its versions used five entry filters chosen on the same data,
up to ten overlapping entries, and exits filled at mid. The user approved the test on 2026-11-07.
Declared here before any of the fetched paths are read. The fetch is item 59's
`fetch-chain-paths` row: each IWM standard monthly expiry's daily path from 60 days out.*

- **Question:** does a neutral IWM iron condor sold once a monthly cycle at about 45 days, managed by
  the common half-credit-or-21-days rule, earn after costs, unfiltered?
- **Where the edge would live:** the **premium**: index-ETF implied vol above what the next three to
  four weeks deliver. Not a signal. The source's filters are not used; they were chosen on its data.
- **Look-alikes:** items 14 to 16 and the short-put delta study sold credit spreads on single names
  and funds, one side at a time, and found no strike with an edge after costs. Item 16 also found
  closing at half the credit, else at 21 days, worse than holding on every fund. No row sold a
  two-sided condor on a broad index ETF at this tenor, so this is not a retest of a rejected row. The
  2026-10-20 strangle management test chose this exit among others for 45-day strangles; it compared
  exits on the same trades and did not ask whether the premium earns. Item 53 asks the same of trades
  opened inside 30 days.
  Those results are the prior: the declaration expects a fail and says so.
- **Rival explanations, each with its check:**
  - *Drift:* one side carries it. **Check:** the put and call verticals' gross reported apart.
  - *A calm span:* **Check:** both time-halves positive; results by VIX band (the prior close) and by
    year. The design window holds 2018's February and 2020's March.
  - *The tail:* **Check:** the five worst trades reported with the verdict; the bootstrapped drawdown
    beside a pass.
  - *Fills:* **Check:** the verdict at the working price on both the sale and the buy-back; mid and
    natural reported beside it.
  - *Fees:* **Check:** still positive at 1.5× costs.
  - *End-of-day marks:* the half-credit exit is seen only at a close, never intraday. **Check:** a
    declared limit; it can only delay a target, never invent one.
- **The structure (declared by us, nothing tuned):**
  - Each IWM standard monthly expiry E: the third Friday, or the Thursday before it when that Friday
    is a holiday.
  - Entry at the close of the session nearest **45 calendar days** before E, 42 to 48 days out;
    none, and the cycle is skipped and counted.
  - Forward: put-call parity at r = 0, the median of K + C − P over the three strikes nearest the
    strike where the call's and put's mids are closest. Delta: Black-76 at r = 0 from each strike's
    own mid, as items 14 to 17.
  - Short the out-of-the-money put and call whose |delta| is nearest **0.16**; long the put and call
    further out whose |delta| is nearest **0.05**. One contract. One condor per cycle, so trades do
    not overlap.
  - Sold at the working price (halfway from mid to natural); a non-positive credit is no trade.
- **Exit:** each later session's close marks the buy-back at the same fill. Close on the first
  session whose buy-back costs **half the credit or less**, else on the first session **21 days or
  fewer** from E. A session whose legs do not all price is passed over. A condor that reaches E
  without a priced exit is skipped and counted.
- **Costs:** the suite's tastytrade schedule (`cherrypick.core.fees`), the four-leg open fee and the
  four-leg close fee. The condor is never held to expiry, so there is no settlement or assignment.
- **Measured:** net per trade in dollars at one contract.
- **Window and sample:**
  - **Design:** cycles whose planned entry falls 2016-01-01 to 2021-12-31, about 70 trades. Read for
    the verdict.
  - **Holdout:** 2022-01-01 to 2026-11-06, about 57 trades, the same rules unchanged. Read **only
    after a design pass**.
  - Fewer than 50 trades in a window, or more than 5% of its entries without an exit mark, is no
    verdict.
- **Pass-or-fail rule**, all must hold:
  - mean net per trade above zero, with a one-sided t above 2 (one trade is one observation);
  - each time-half of the design window positive;
  - still positive at **1.5× costs**;
  - then the holdout, with the same checks.
- **Minimum detectable effect (B12):** about 70 trades is a small sample. The planned MDE is computed
  from the design window's own spread and recorded in the local result before the holdout is read. A
  no-verdict or a fail reads as "no edge larger than" that figure.
- **Declared limits (B11):**
  - end-of-day marks only;
  - deltas are modelled from mids, not the vendor's;
  - cycles skipped for a missing entry chain, a missing strike or no exit mark are counted, by
    reason;
  - the VIX band uses the prior session's close; nothing reflects only today's state.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:**
  - neighbours: shorts at 0.12 and 0.20 delta; entry at 40 and 50 days; the target at 40% and 60%;
  - costs at 1.5× and 2×; the bootstrapped drawdown and losing streak; the largest size inside a
    declared 10% of the account, passed at run time.
- **Data:** `packages/backtest/scripts/iwm_condor_item59.py` reads `eod_chains.db` (IWM's chains and the fetched daily
  paths) and Cboe's VIX history. Results go under the backtest data directory only; this plan records
  the verdict.
- **Decides:**
  - **A pass:** a proposal for manage's income list, a neutral index condor beside the put spreads,
    with the robustness report.
  - **A fail or no verdict:** closes the 45-day index condor as specified, beside items 14 to 16.

### 60. FOMC expected-move flies: two short iron flies at the expected move, sold before the 14:00 statement

*Source: the 2026-11-07 review of a third-party community board of live-traded bot rules (kept local;
none of its figures enter this repo). The user approved the test on 2026-11-07. Declared here before
any of it is run. No new fetch; the decision days are item 33's cached copy of the Fed's calendar.*

- **Question:** on scheduled FOMC decision days, do two short iron flies placed at spot ± the expected
  move just before the statement earn after costs?
- **Where the edge would live:** the **event premium**: implied vol bid into the 14:00 release and
  falling after it. The flies sit where the market prices the move to land. Not a signal.
- **Look-alikes:** item 33 (MEIC entering at the statement; it asked about a cost, not a premium),
  the 10-27 review's idea A (a post-release condor, never fetched), item 9 and item 58 (other
  afternoon 0DTE premium). None sold the release itself.
- **The structure (declared by us):**
  - from the **13:50** quote of the same-day SPXW chain; the expected move is the at-the-money
    straddle's mid;
  - two iron flies, centred on the listed strike nearest spot + move and nearest spot − move, each
    with **20-point** wings, one contract each, sold at the working price;
  - each fly is bought back on the first later minute whose working buy-back is **90% of its credit
    or less** (10% decayed); otherwise it settles at the close;
  - costs: the suite's tastytrade schedule, an open fee per fly, a close fee when bought back, $5 per
    in-the-money symbol at settlement.
- **Rivals, each with its check:**
  - *Any afternoon fly earns this:* the same rule on every non-FOMC session is reported as a
    **placebo**, with FOMC's excess over it.
  - *Fills:* the verdict at the working price; mid and natural reported.
  - *One meeting decides it:* the five worst sessions and results by year are reported.
- **Sample:** every decision day from 2022-05-16 to 2026-11-06, about 36. That is too few to split
  into design and holdout, so this is **one whole-sample read**, declared as such. A pass would need a
  forward read on the next meetings before any arm. Fewer than 25 entered sessions is no verdict.
- **Pass-or-fail:** mean net per session above zero with a one-sided t above 2, both time-halves
  positive, positive at 1.5× costs. **Minimum detectable effect:** from the sample's own spread,
  recorded in the result; with about 36 sessions only a large effect can pass.
- **Declared limits:** settlement at `daily_closes` (the official close from 2024-05-13, the vendor's
  last print before); one-minute marks only; nothing reflects today's state.
- **Robustness beside a pass:** wings 10 and 30.
- **Data:** `packages/backtest/scripts/afternoon_0dte_items60_62.py fomc`, `SPX-60s.db`. Results stay local.
- **Decides:** a pass leads to a forward paper read on the next meetings; a fail or no verdict closes
  the FOMC expected-move fly as specified.

### 61. The 13:45 sandwich read on 2025-26 (exploratory, item 9's rule)

*Source: the same 2026-11-07 review. Its live board showed item 9's rule earning over the last twelve
months, against item 9's fail on 2022-24 history. Item 58 showed a late-day 0DTE edge changing between
windows, the other way. The user approved the read on 2026-11-07. Declared here before it is run.*

- **What it is:** item 9's rule, unchanged, read on the window item 9 never scored, **2025-01-01 to
  2026-11-06**. Item 9 failed its design, so this read is **exploratory**: it cannot overturn item 9,
  and it can only motivate a new declared item with a forward read.
- **The rule (item 9's):** from the **13:45** quote, a condor with its shorts at the listed strikes
  nearest spot − 5 and spot + 5 and **5-point** wings, one contract, held to the close. Two arms,
  reported apart: unfiltered, and item 9's filters (prior VIX close below 24, credit at least half
  the width).
- **Reported:** net per session at the working, quarter-of-the-way and mid fills, by year, for both
  arms. The same script's read of 2022-05-16 to 2024-12-31 is reported beside it, so the two windows
  are priced the same way.
- **No verdict is recorded.** The register row stays an observation.
- **Read (2026-11-07), exploratory:** 2025-26 looks like 2022-24.
  - Unfiltered, the rule is about zero at the working price in both windows.
  - With item 9's filters it is positive at the quarter-of-the-way and mid fills in both windows, but
    below the t bar, and 2023 lost.
  - The fills real traders get on SPX condors sit between those two prices, so the filtered rule's
    edge after costs is small and unproven: the same picture item 9 drew. Nothing changed between the
    windows.
  - Local results: `~/.cherrypick/data/backtest/results/research/item61/`.

### 62. Fade to the day's midpoint at 13:45: does SPX close toward it?

*Source: the same 2026-11-07 review. A community rule picks the side of an afternoon broken-wing fly
by whether price at 13:45 is below or above the day's midpoint, betting on reversion. The user
approved the test on 2026-11-07. Declared here before any of it is run.*

- **Question:** at 13:45, does SPX close on the far side of its 13:45 price from the day's
  midpoint, that is, toward the midpoint?
- **Where the edge would live:** a **timing signal**. Only if the signal exists does any structure
  built on it matter, so the signal is tested alone, in index points, with no structure and no costs.
- **Look-alikes:** item 8 (box-edge fades) found intraday continuation, not reversion, on ThetaData
  1-minute SPX. This is a different reference level and a fixed time. Item 8's result is the prior,
  and the declaration expects a fail.
- **The rule:** the midpoint is the mean of the spot trail's high and low from 09:30 to 13:45. The
  signal is +1 when the 13:45 spot is below it and −1 above; on it, no observation. The outcome is
  the signal times (the close − the 13:45 spot), in index points.
- **Windows:** design 2022-05-16 to 2024-12-31 (about 650 sessions); holdout 2025-01-01 to 2026-11-06,
  read only after a design pass. Fewer than 100 observations is no verdict.
- **Pass-or-fail:** mean points above zero with a one-sided t above 2 and both design time-halves
  positive; then the holdout with the same checks.
- **Reported, never filters:** by side of the midpoint, by distance from it (0-5, 5-15, 15+ points),
  by year, by settlement source.
- **Data:** `packages/backtest/scripts/afternoon_0dte_items60_62.py fade`, `SPX-60s.db`. Results stay local.
- **Decides:** a pass leads to a declared structure test (the one-sided fly) and a forward read; a
  fail closes the midpoint fade at 13:45.

### 63. A 7-day time stop on item 59's condor, paired against its own exit

*Source: a 2026-11-07 review of a public scoreboard of traders' posted options trades (kept local;
none of its figures enter this repo). Across its closed trades, those held under a week made money
and those held longer lost it, and the losers had mostly been left to expiry. Most of that is how
exits sort trades: winners are taken early and losers stay open, so a short hold is partly an
outcome, not a cause. This asks whether closing early, decided in advance, would have helped. The
user approved the test on 2026-11-07. Declared before item 59's fetched paths are read; it reads
item 59's fetch and runs through item 59's script.*

- **Question:** on the same entries, does item 59's condor earn more per trade when a condor that has
  not reached half its credit is closed at 7 days, rather than held to 21 days?
- **Where the edge would live:** in **management**, not in a signal. Closing at 7 days gives up most
  of the theta a 45-day condor collects in its third to sixth week, and cuts how long it is exposed
  to a large move. Which effect is larger is the question.
- **Look-alikes:** item 16 found closing at half the credit or at 21 days worse than holding to
  expiry on every fund. The 2026-10-20 strangle management test compared exits on 45-day SPY
  strangles (50% or 21 days stayed the base; stops at 1× and 2× the credit failed across the two
  halves) and had no time stop. No row has tested an early fixed exit on a two-sided index condor.
  The prior is a fail: the scoreboard's pattern is mostly selection, and the strangle test's stops
  failed the same two-halves check this uses.
- **Rival explanations, each with its check:**
  - *Selection, not timing:* the scoreboard's short holds were chosen after the fact. **Check:** the
    stop is fixed in advance and applied to every trade, paired against item 59 on the same entry.
  - *A calm span:* **Check:** the paired difference must be positive in both time-halves; each arm's
    exits by kind and its days held are reported.
  - *A better loser:* the stop could beat item 59 while both lose. **Check:** the stop arm's own mean
    must be positive at 1.5× costs.
  - *The tail:* **Check:** each arm's worst trade reported beside the verdict.
  - *Fills:* **Check:** the verdict at the working price; mid and natural reported beside it.
- **The structure:** item 59's, unchanged: the same cycles, entry session, strikes, working-price
  fill and fees, computed by item 59's script, so the two cannot drift apart.
- **The two arms:**
  - `base`: item 59's exit. The first close at half the credit or less, else the first session 21
    days or fewer from the expiry.
  - `stop7`: the same half-credit target, else the first priced session **7 or more calendar days**
    after entry. With entry 42 to 48 days out, item 59's 21-day exit cannot come first.
- **Costs:** the suite's tastytrade schedule, one four-leg open and one four-leg close in both arms,
  so the comparison carries no difference in fees.
- **Measured:** per cycle, the stop arm's net less the base arm's net, in dollars at one contract,
  over the cycles both arms closed.
- **Window and sample:** item 59's. **Design** 2016-01-01 to 2021-12-31, about 70 pairs; **holdout**
  2022-01-01 to 2026-11-06, read only after a design pass. Fewer than 50 pairs, or more than 5% of
  entries without an exit mark in either arm, is no verdict.
- **Pass-or-fail rule**, all must hold:
  - the paired difference has a mean above zero with a one-sided t above 2 (one cycle is one
    observation);
  - its mean is above zero in each time-half of the design window;
  - the stop arm's own mean net is still positive at **1.5× costs**;
  - then the holdout, with the same checks.
- **Minimum detectable effect (B12):** computed from the design window's paired differences and
  recorded in the local result before the holdout is read.
- **Declared limits (B11):** end-of-day marks only, so the stop and the target are seen only at a
  close; the stop day counts calendar days from the entry session; item 59's limits apply.
- **Name split (B9):** does not apply; one symbol.
- **Robustness report beside a pass (B13), never used to re-choose:** the stop at 5, 10 and 14 days.
- **Data:** `packages/backtest/scripts/iwm_condor_timestop_item63.py`, which loads `packages/backtest/scripts/iwm_condor_item59.py` for
  everything but the exit. Results go under the backtest data directory only.
- **Decides:**
  - **A pass:** a proposal to manage's credit rules for a time stop on index condors, with the
    robustness report, for the user to review. manage gives advice only; nothing is placed.
  - **A fail or no verdict:** records that an early fixed exit does not improve the 45-day index
    condor. manage's 50%-or-21-days rule stands.

### 64. Defined-risk bullish structures on slow large caps, against holding the same delta in shares

*Source: the same 2026-11-07 scoreboard review as item 63 (kept local; none of its figures enter this
repo). One trader's closed call backspreads (long two near-the-money calls, short one a strike up,
60 to 150 days out, held days to weeks) on staples and other slow large caps mostly made money. The
user asked for structures that are defined risk, so they can be held in an IRA, and named two
calendarized versions of a broken-wing butterfly. Broker dry runs on 2026-11-07 (WMT and KMB,
nothing submitted) accepted all four and showed what each holds: the debit for the backspread and for
the spreads with a back-month long, the expiry's maximum loss for the 1-3-2, and for the calendarized
1-3-2 both front credit spreads at full width, about twice the 1-3-2's. Declared before any of the
fetched paths are read.*

- **Question:** do these four structures earn on slow large caps after costs, beyond what the same
  delta in shares would have made over the same days? And does calendarizing the 1-3-2 pay for the
  capital it ties up?
- **Where the edge would live:** the backspread and the spreads-plus-long are bets on direction with
  a cheapened long call; the 1-3-2 sells put premium below the market. The trader's winners came in a
  month the names rallied, so **drift** is the first explanation and the test is built around it.
- **Look-alikes:** items 14 to 16 sold single-name and fund credit spreads one side at a time and found
  no strike with an edge after costs. The bwb module's two-year backtest of its SPX 1-3-2 lost on every
  arm; that was 7-day index flies, not 45-day single names. No row has tested a backspread or a
  calendarized butterfly. The prior is a fail beyond drift.
- **Rival explanations, each with its check:**
  - *Drift:* **Check:** the verdict is on the excess over the structure's entry delta held in shares
    from entry to exit; the raw return and the shares' part are reported beside it.
  - *One name or one year:* **Check:** equal weight across names in each cycle; results by name and
    by year; both time-halves positive.
  - *Five structures, one lucky:* **Check:** Holm at 5% across the five tests.
  - *Fees on many legs:* **Check:** the raw return on capital positive at 1.5× costs.
  - *Fills:* the working price on every leg, open and close.
- **The names (declared, chosen with hindsight):** WMT, KMB, PG, KO, PEP, JNJ, MCD, COST, TJX, CL.
  Each has weekly options and large daily volume today, so each passes the options-tradable label;
  the label is today's, which B11 declares.
- **The cycle:** for each name and each standard monthly expiry F, with B the next monthly, enter on
  the session nearest 45 days before F (42 to 48). K1 is the listed strike nearest F's parity forward.
  Calls step up and puts step down by at least 3% of the forward: K2 and K3 above, P2 and P3 below
  (P1 = K1).
- **The four structures** (+ bought, − sold):
  - **A backspread:** B +2 K1 call, −1 K2 call.
  - **B spreads plus a back-month long:** B +1 K1 call; F −2 K2 call, +2 K3 call.
  - **C 1-3-2:** F +1 P1, −3 P2, +2 P3 puts.
  - **D 1-3-2 calendarized:** B +1 P1, −1 P2 puts (the debit spread); F −2 P2, +2 P3 puts (the two
    credit spreads).
  Every short is covered by a long of the same type expiring no earlier, so each is defined risk.
- **Capital:** what the broker held in the dry runs: the debit for A and B; C's maximum loss at
  expiry; D's two lower widths less the net credit. A structure with no positive capital is no trade.
- **Exit:** the whole structure on the first close whose gross gain reaches **25% of its capital**,
  else on the first session **21 days or fewer before F**. Every leg at the working price. A session
  where a leg does not price is passed over; no priced exit is skipped and counted.
- **Costs:** the suite's tastytrade schedule on every contract, open and close
  (`cherrypick.core.fees`). Nothing is held to expiry.
- **Measured:** per trade, net and excess (net less the shares' part) as a share of capital. One
  observation is one cycle month: the equal-weight mean over the names that entered.
- **The fifth test:** per cycle, D's return on capital less C's, over the names that entered both.
- **Window and sample:** **design** cycles whose planned entry falls 2016-01-01 to 2021-12-31, about
  70 cycles of up to ten names; **holdout** 2022-01-01 to 2026-11-06, read only after a design pass.
  Fewer than 50 cycles, or more than 5% of a structure's entries without an exit mark, is no verdict.
- **Pass-or-fail rule**, per test, all must hold:
  - the mean excess return on capital above zero, one-sided t above 2, and Holm at 5% across the
    five tests;
  - positive in each time-half of the design window;
  - for A to D, the raw return on capital still positive at **1.5× costs**;
  - then the holdout, with the same checks.
- **Minimum detectable effect (B12):** computed per structure from the design window and recorded in
  the local result before the holdout is read.
- **Declared limits (B11):**
  - end-of-day marks only;
  - the shares' part uses F's parity forward as the stock price, so dividends inside the hold are not
    in it;
  - early assignment is not modelled: an in-the-money short call can be assigned before an
    ex-dividend date, which in an IRA is closed for you;
  - the names are today's.
- **Robustness report beside a pass (B13), never used to re-choose:** the step at 2% and 5%; the target
  at 15% and 40%; costs at 2×; by name.
- **Data:** `packages/backtest/scripts/backspread_bwb_item64.py requests` writes the path fetch (ten names, each monthly
  from 2016, from 85 days out); `study` reads `eod_chains.db` and loads item 59's script for the
  chain, forward and delta. Results go under the backtest data directory only.
- **Decides:**
  - **A pass:** that structure, with its robustness report, as a candidate for manage's IRA ideas,
    for the user to review. Advice only.
  - **D beats C:** calendarizing pays for its capital; otherwise the same-month 1-3-2 is the IRA form.
  - **A fail or no verdict:** records that these structures add nothing beyond holding the shares on
    slow large caps.

### 65. The intraday premium map: implied against realised odds of SPX closing near its price, by time of day

*Source: the 2026-11-07 review of third-party research (kept local). It publishes how often SPX
closes within ±0.1-0.5% of its price at each half hour, realised only. The user approved this test
on 2026-11-07. Declared here before any of it is run. No new fetch.*

- **Question:** at each time of day, does the 0DTE chain price the move to the close at the rate it
  happens? Where is the gap largest?
- **What it is:** a **measurement**, not a strategy, so there is no pass test. It maps where any
  intraday premium sits, so that a later declared structure test can be aimed at a time and width
  chosen from it. Items 9, 24, 58, 60 and 61 each tested one afternoon structure; this measures the
  premium under all of them at once.
- **The reading:**
  - Times 10:00 to 15:30 on the half hour, and 15:55. Bands ±0.1%, ±0.2%, ±0.3% and ±0.5% of the
    spot at that minute.
  - The chain's probability of closing above each listed strike comes from out-of-the-money mids
    (the call or put spread over neighbouring strikes, divided by their gap). It is interpolated to
    the band's edges, and the implied probability of closing inside is the difference.
  - Realised is 1 when the close lands inside.
  - The gap is realised minus implied, in percentage points, with its t (one session, one
    observation).
- **Reported:** the full table for 2022-05-16 to 2024-12-31, for 2025-01-01 to 2026-11-06, for the
  whole span, and by year. A gap that keeps its sign in both windows and in most years is the only
  kind a later item may build on.
- **Declared limits:**
  - mids, not fills: a gap is the most a structure could harvest before costs;
  - settlement at `daily_closes` (the official close from 2024-05-13, the vendor's last print before);
  - strike steps of five points make the narrowest band coarse at high index levels; the
    interpolation is linear.
- **Data:** `packages/backtest/scripts/intraday_premium_map_item65.py`, `SPX-60s.db`. Results stay local.
- **Decides:** nothing by itself. A consistent positive gap at one time and width is the input to a
  declared structure test (a fly or condor at that time, at working fills, with a holdout). No
  consistent gap closes the "time of day" lever for 0DTE premium.
- **Read (2026-11-07):**
  - **Everywhere:** the gap is positive at nearly every time and band. The chain overprices the move
    to the close.
  - **13:30 to 14:00:** the only region with one sign in both windows and in every year, 2022 to 2026
    (2023 weakest). That is MEIC's live entry window.
  - **14:30 to 15:30:** strong in 2022-24, mostly faded in 2025-26.
  - **15:55:** the largest gap in both windows, the move item 58 sold; it did not survive real fills.
  - **What it means:** the gaps are at mids. Items 9, 24, 58 and 61 priced structures in these windows
    at working fills and found the premium consumed by costs. So the map adds no new structure test.
    It confirms MEIC's entry time and points at fill quality, not timing, as the lever.
  - The full table (by window and year) is in the local result:
    `~/.cherrypick/data/backtest/results/research/item65/map-2022-05-16-2026-11-06.json`.

### 66. Item 47's mirror: a long straddle across an earnings report when its implied move is below past moves

*Source: the same 2026-11-07 review. A third-party earnings tool ranks long options highest where a
stock's implied move sits below its average past move. Item 47 tested the other side (selling when
implied is above past moves) and failed. The user approved the test on 2026-11-07. Declared here
before any of it is run. No new fetch: item 47's stored chains price it.*

- **Question:** when the front weekly's expected move is below both the mean of the last eight
  reports' moves and the mean of every earlier report's, does buying an at-the-money straddle across
  the report earn after costs?
- **Where the edge would live:** a **selection signal**, the market under-pricing a report's move
  relative to the stock's own history. The rival is that the history is stale: the market knows
  something about this report that past moves do not.
- **Look-alikes:** item 47 (its mirror, failed today); item 31 (the module's paper rule); the
  EM-fly and navigator studies (long flies and spreads around reports, both lost). None bought
  volatility on a cheap-to-history selector.
- **The structure, item 47's in every part but the side:**
  - item 31's events, windows, time-halves, name-halves and paired control sessions; item 47's
    past-move table and expected move (0.85 × the front weekly's at-the-money straddle mid over the
    close);
  - **cheap**: with at least four earlier reports, the expected move below both past means;
  - **the straddle:** the first standard monthly at least 14 days out, the strike nearest the entry
    close with both sides two-sided. It is **bought** at the entry session's close at mid plus the
    suite's slippage and **sold** at the reaction session's close at mid less it. Fees are a two-leg
    open and a two-leg close.
  - **This is a monthly straddle**, not the front weekly. Only the monthly's exit chains are stored
    (item 47's fetch), and a monthly carries more time value through the report than a weekly. That
    is declared as a departure from the source, which used several expiries.
  - A leg without a two-sided exit quote is sold at intrinsic less its entry spread, and counted.
- **Measured:** net in basis points of the stock's notional (100 × the entry close); the control is
  the same straddle on the control session.
- **Pass-or-fail rule:** item 47's rule for its selected arm, applied to `cheap`:
  - at least 150 design trades;
  - net t above 2 and paired-difference t above 2 (clustered by entry session);
  - net positive in each time-half and each name-half;
  - positive at the stress (1.5× fees, a quarter of the spread);
  - positive without the best five;
  - above the other events' mean;
  - then the holdout's net and pair both positive (at least 100 trades).
- **Declared limits:** item 47's, plus the monthly expiry above.
- **Data:** `packages/backtest/scripts/earnings_straddle_item66.py` (imports item 47's script), `eod_chains.db`, Dolt
  bars. Results stay local.
- **Decides:** a pass leads to a proposal for the earnings module (a long-vol arm, paper first); a
  fail closes implied-against-past moves as a selector in both directions.

### 67. The earnings module's rule with paper's spread screen: does what paper actually trades earn after costs?

*Source: the user, 2026-11-07 ("yes"), after a local look at the paper ledger against item 31's
screen. Item 31 replayed the earnings module's paper rule on end-of-day chains and failed every arm.
Its screen, though, would not have admitted most of what paper trades, almost all for spreads: the
study's own point-in-time cap on the at-the-money spread, and the module's own ceiling on it, applied
to end-of-day quotes that run wider than the intraday quotes paper's live screen reads. So item 31's
verdict covers the tight-spread subset, and the wider-spread trades paper actually takes were never
judged historically. Declared here before the study is run; no chain is fetched for it.*

- **Question:** does the earnings module's rule, with paper's spread screen in place of item 31's, earn
  more than zero after the suite's costs, and more than the same structure on an ordinary session, on
  the trades paper actually takes?
- **Where the edge would live:** the same **risk premium** as item 31, the options' implied move into
  a report exceeding the move that follows. The added claim is that it is there on the wider-spread
  names too. What would falsify it: the mean net on capital at risk is zero or negative after costs, or
  the control earns as much.
- **Look-alikes, said out loud:** item 31 above all (the same replay, the same events, the same
  control, the same rule; `cherrypick hypotheses --similar` on setup `earnings-premium` and structure
  `iron-fly` names it, failed, and no row for `iron-condor`); item 47 (a monthly strangle across a
  report, failed) and item 52 (diagonals across a report, failed) are other structures on the same
  events. This item changes one thing about item 31, the screen, so it is a retest of item 31's rule on
  the events item 31 did not admit, and the admitted half is expected to reproduce item 31.
- **The replay is item 31's `Study`, unchanged except two spread checks:**
  - `pit_spread`, the study's cap on the at-the-money spread, is dropped;
  - the module's `bid_ask_spread_too_wide` criterion is not applied (each strategy's
    `max_bid_ask_spread_pct` is set to infinity in a copy of item 31's config, the key being read in one
    place, the module's liquidity gate; a name with no measurable spread at all stays out);
  - every other criterion is item 31's: the point-in-time dollar-volume check, the price, term
    structure, expected move, delta, expiry and volume criteria, the sizing and the management.
- **Costs are item 31's:** 12.5% of the end-of-day spread from mid on each side, with fees on both.
  That if anything overcharges the wider names, since closing spreads are wider than the intraday ones
  paper pays.
- **Arms:** the same three strategies, `iron_fly`, `iron_condor` and `directional_credit_spread`,
  **ungated only**: G1 and G2 are item 31's, and they failed. Holm across three arms. The paired
  control is item 31's exactly (the same structure on the same name, four weeks away, no report).
- **Pass-or-fail rule, item 31's per arm, all must hold:**
  - at least 150 paired design trades;
  - the mean net share of capital at risk above zero with a one-sided date-clustered t above 2, under
    Holm;
  - the mean paired difference above zero with t above 2, under Holm;
  - positive in each time-half and each name-half;
  - positive at item 31's stress (1.5x fees, 25% of the spread) and with the best five trades removed;
  - then the holdout's mean net and paired difference both above zero, with at least 100 trades.
- **Reported, never judged:** each arm split by item 31's admission, the events item 31 admitted (the
  half that reproduces item 31) against the events only this screen admits; and by terciles of the
  at-the-money spread. Item 31's reported readings ride beside, as it reports them.
- **Rival explanations, each with its check:**
  - *Ordinary overnight theta:* the paired control; net positive with the pair not positive is "pays,
    not for the report", not a pass.
  - *Hindsight:* item 31 read the windows' admitted subset and a local diagnostic read the paper
    period; the newly admitted wider-spread events were never read. **Check:** said as a limit. The
    clean check is reports after 2026-11-06, read once 100 trades per arm are stored, and a proposal
    waits for it.
  - *Costs on the wide names:* the end-of-day spread haircut overstates the intraday spread. **Check:**
    positive at item 31's stress; the tercile split shows whether the widest third carries or sinks an
    arm.
  - *The screen difference is a data artefact:* end-of-day quotes run wider than intraday ones, so the
    newly admitted events may not be the events paper takes. **Check:** the reported admission split;
    the admitted half must reproduce item 31.
  - *A few names:* **Check:** both name-halves; no name over item 31's share cap; the top five names
    removed and reported.
  - *One era:* **Check:** both time-halves, then the holdout.
- **Minimum detectable effect (B12):** computed before any of this study's P&L, by the script's `mde`
  step, from item 31's per-trade spread of the same arm (read only) at the declared minimum of 150
  design trades; the larger real sample makes it an upper bound. A no-verdict result then reads "no
  edge larger than X". Unpaired, as item 31's.
- **Declared limits (B11):** item 31's, all of them: the end-of-day basis, today's liquid list
  (hindsight, reported apart), the open interest and option volume floors not reproduced, the weekly
  Friday front expiry, no early assignment, a position open at a name's last bar settled at the last
  close, stale marks counted. The number of trades empty chains removed is counted in the result file.
  The newly admitted events were never read before this run.
- **Name split (B9):** applies, as item 31's.
- **Data:** `packages/backtest/scripts/earnings_paper_screen_item67.py mde|study|report`, which loads item 31's script for
  every piece of arithmetic and adds only the two removed checks, the admission split, the three-arm
  Holm and the report. It reads item 31's event list, calendar and trades from
  `results/research/item31/` (read only). **No chain fetch is needed:** item 31's request plan covered
  every event whether or not it was admitted. Results stay under the backtest data directory
  (`results/research/item67/`).
- **Decides:**
  - **A pass:** the module's live spread screen stands as it is, the passing strategy's paper arm is
    read on the next season, and a proposal follows at a declared boundary.
  - **A fail:** the module's paper arm for that strategy is the same losing rule item 31 found, now with
    the trades paper takes, and the redesign or retirement question returns to the user.

### 68. MEIC's live rule on QQQ and NDX: a second symbol for the live loop

*Source: the user, 2026-11-07, planning a live MEIC loop that trades more than one symbol: "lets
backtest qqq and ndx", choosing each symbol's SPX-equivalent wing and the width its config gives it
today, in the queue's normal order. MEIC paper ran QQQ and NDX for a few July 2026 sessions under other
arms and retired them without a reading; no backtest has run either. Declared here before any of it is
run.*

- **Question:** does the rule live trades on SPX, `pm-200` entering once a day 14:00–14:30, earn after
  costs on QQQ or NDX, so that a second symbol would add to the live loop rather than dilute it?
- **Where the edge would live:** **premium**, the same claim as SPX's: a 16-delta 0DTE condor is paid
  more than the moves that reach its shorts. The question is whether the payment survives a different
  chain's spreads, strike spacing and, for QQQ, physical settlement.
- **Look-alikes:** item 23 (the same rule on SPX, whose `live-1400` runs are this item's SPX reference);
  items 43 and 50 (width on SPX); item 59 (an IWM condor at 45 days, a different rule).
- **Rival explanations, each with its check:**
  - *The width, not the symbol:* a 10-point NDX wing is a far narrower structure, relative to price,
    than SPX's 10. **Check:** each symbol runs at its SPX-equivalent width (10 points scaled by price:
    QQQ 1, NDX 40) and at today's config width (QQQ 5, NDX 10); each is judged on its own.
  - *Costs on a wider market:* NDX's 0DTE spreads are wider than SPX's in points and as a share of
    credit. **Check:** the verdict fill is the module's own (an eighth of each leg's spread from mid);
    the convention's stress, halfway from mid to the natural fill, is reported beside it in the design
    window; the arm's net must stay positive at 1.5× fees.
  - *Physical settlement:* QQQ is American-style and physically settled, so a side held into the close
    risks assignment. **Check:** the replay runs paper's own rule (QQQ force-closed from 15:30 with its
    modelled exit friction and pin penalty); entries still open at the session's end are counted and
    reported per arm, and any such entry is a fault, not a settlement.
  - *Paying more by risking more:* **Check:** net over buying power reported beside SPX `live-1400`'s
    over the same sessions.
  - *The store's strike window:* **Check:** a coverage step first reports each symbol's sessions, its
    strike spacing near spot and the share of hourly 16-delta shorts whose wing is quoted.
  - *A calm span:* **Check:** positive in both time-halves.
  - *Searching a grid:* **Check:** Holm across the four arms; the arms are fixed here.
- **The structure:**
  - Each arm is item 23's `live-1400`: the registry's `pm-200` (16 delta, per-side stop at 2× the whole
    credit, 30-minute spacing, its credit floor and call-delta ceilings) with entries 14:00–14:30, so one
    condor a session. `symbols` is set to the one symbol and `wing_width_points` to the arm's width.
  - **Judged:** `q1` and `q5` on QQQ, `n40` and `n10` on NDX.
  - **Reported, never judged:** each arm's stress-fill twin (design window only); `control`, which the
    runner requires, pointed at the symbol; SPX `live-1400` from item 23's recorded runs.
  - The VIX inputs stay VIX's: the delta band and the IV-rank proxy read the market's volatility, not
    VXN or the ETF's own. A declared limit, not a tuning.
- **Costs:** MEIC paper's own model: fees from `core.fees` per symbol, the module's slippage share,
  stops filled under the replay's fill model; NDX cash-settled at the store's close; QQQ closed before
  the bell as paper closes it.
- **Measured:** each session's summed net per arm, in dollars at one condor; each session's buying power
  per arm from the run's ledgers; the correlation of each arm's session nets with SPX `live-1400`'s.
- **Window and sample:** the backtest's own windows over each symbol's wide 60 s vendor store
  (`QQQ-60s-wide.db`, `NDX-60s-wide.db`, 40 strikes each side).
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after the
    design whatever it shows. It counts toward a pass only after a design pass.
  - Only sessions with a same-day expiry exist for a symbol, so the early part of each window holds
    fewer sessions than SPX's.
  - Neither symbol has run on either window under this rule, so both are out of sample.
  - **Both runs are provisional, and stay so:** MEIC validation has not unlocked, and these symbols
    cannot unlock at all, since there is no paper record of them to validate against. The holdout
    spends once per arm through `unvalidated_holdout`.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - the arm's own mean session net above zero with a one-sided t above 2 (a session with no entry counts
    at zero);
  - Holm across the four arms;
  - positive in each time-half of the window;
  - still positive at **1.5× fees**;
  - then the holdout: mean above zero with a one-sided t above 2.
- **Declared limits (B11):** 60 s ticks; VIX stands in for each symbol's own volatility; strikes beyond
  the stored 40 do not exist here; a stop fills under the fill model, not a recorded fill; QQQ's
  exit friction is paper's model, never a measured assignment; the settlement print for NDX is the
  store's close.
- **Name split (B9):** does not apply; each symbol is judged on its own.
- **Data:** two new stores, declared in `stores.STORES` and fetched by the research queue's
  `fetch-sessions` with `dataset` QQQ and NDX (`store_tag` wide). `packages/backtest/scripts/meic_symbols_item68.py --step
  coverage`, then `--step study --window design|holdout`, builds a scratch MEIC arm registry per symbol
  from the machine's and runs `cherrypick.backtest.runner`. Results go under the backtest data directory
  only; this plan records the verdict.
- **Decides:**
  - **A pass:** a proposal to add that symbol to a multi-symbol live loop at a declared boundary, once
    the loop exists and MEIC validation has unlocked on SPX, with the symbol's own Gate 0 attestation
    and kill criteria derived from its run. For QQQ, only after the physical-settlement work (escalated
    closes before the bell, a held-into-expiry state, an assignment reconcile).
  - **A fail:** the symbol is not added; MEIC live stays on SPX alone.
  - Either way the correlation and the net over buying power beside SPX are read with the verdict:
    they say whether a passing symbol adds to SPX or repeats it.
- **Amendment, 2026-11-13, before any P&L was read: NDX is dropped.** The NDX fetch stored only the
  sessions from 2026-05-08 and was refused `no_data` on every earlier one, so NDX has no session in the
  design window or the holdout. Checked by hand on the vendor's second environment (counts only): NDXP's
  daily expiries are listed and its end-of-day and minute quotes exist before that date, but its minute
  greeks, which carry the index's price, start on 2026-05-08 on this subscription. The judged arms are
  `q1` and `q5`; Holm runs across those two. Everything else stands as declared. NDX could return as its
  own item on a store built from quotes alone (the index level from put-call parity, deltas computed),
  declared before it is fetched.

### 69. Item 57's unhedged arm in paper: does a close-of-session fill track the replay?

*Source: the user, 2026-11-08 ("let's make an experimental paper module and console page for the
unhedged arm"), after item 57's pass. Item 57's pass branch is a paper arm in a home the user
chooses; the user chose a new module, `packages/weeklyput`, on all four names and the weekly
expiries only, as judged. Declared here before the module's first entry.*

- **Question:** does the paper arm, selling item 57's put in the last minutes of the entry session
  off the stream cache, reproduce what item 57's replay books for the same trades from end-of-day
  quotes, closely enough that the replay's verdict describes what the arm actually does?
- **Where the edge would live:** item 57's, a **risk premium** (buyers pay above expected variance
  for protection against the index falling). This item does not test it again. It tests
  **execution**: the fill, the stream window, the settlement print.
- **Look-alikes:** item 57 (the rule and its verdict, unchanged here); item 39 (contango's declared
  test of a paper rule against its replay, the same shape).
- **The arm:** `packages/weeklyput`, arm `unhedged`, item 57's rule exactly: the calendar, the
  entry session, the leg, one contract a name, fills at mid with `core.fees`' slippage and fees,
  held to expiry. Two things paper must add, each declared now: the entry window (15:45 to 15:55,
  nothing after it) and the settlement print (the posted close in `stream_summary`, not the expiry
  forward). A 10-delta put the quoted puts do not bracket is refused.
- **Measured:** per paper trade, against item 57's `trade_pair` on the same name and expiry from the
  chain-path store (`scripts/weeklyput_item69.py track`): whether both picked the same strike, the
  credit gap in dollars and the net gap in bp of notional; per cycle, both equal-weight means. The
  forward per-cycle net is reported beside.
- **Sample:** every finished paper cycle from the module's first entry. Read at **40 finished
  cycles** (about a year of non-monthly weeklies). Fewer than 30 replayed trades is no verdict.
- **Pass-or-fail rule**, all must hold:
  - the mean net gap (paper minus replay, bp) is no worse than minus the replay's own mean cost in
    bp: paper does not lose a second set of costs to execution;
  - paper and the replay pick the same strike on at least 80% of the replayed trades;
  - names missed (the window closed unentered) are under 10% of the name-cycles.
- **Reported beside, never judged:** the forward mean, worst cycle and drawdown range per cycle;
  the share of ETF trades flagged assignment-exposed; refusals by reason; the forward read below
  item 57's 80-cycle bar is not a verdict on the premium.
- **Rival explanations, each with its check:**
  - *A close-of-session quote is not an end-of-day quote:* the last fifteen minutes can move.
    **Check:** the credit and net gaps per trade, and the same-strike share.
  - *The stream window misses the 10-delta strike:* **Check:** `delta_not_bracketed` refusals and
    missed names reported; the band is 1.5% to 12% under spot, which holds a 10-delta 7-day put up
    to an implied vol of about 65% (March 2020 went past it, so such a week is refused, never
    filled with the wrong strike).
  - *The settlement print:* the posted close against the expiry forward. **Check:** the per-trade
    net gap includes it; the cash name (SPX) is read beside the ETFs.
  - *Early assignment:* **Check:** assignment-exposed flags counted; the ETF names stay an upper
    bound, as item 57 said.
  - *A calm forward year:* **Check:** this item judges tracking, not the mean; the forward mean is
    reported only.
- **Declared limits (B11):** one contract a name; no share carried past the expiry session (an
  assigned ETF put is booked as sold at the same close, the study's convention); a real assignment
  over a weekend is not in the number.
- **Data:** the module's ledger, read-only; the chain-path store extended by
  `packages/backtest/scripts/index_put_weekly_item57.py plan --through DATE` and a research-queue fetch; results under
  the backtest data directory (`results/research/item69/`).
- **Decides:**
  - **A pass:** the replay describes the arm. Nothing goes live from this item: a live proposal
    needs item 57's forward read past 80 cycles and the assignment work calendars' prerequisites
    name (detecting and disposing of an early assignment, an ex-dividend decision).
  - **A fail:** the fill or the print costs more than the replay assumed; item 57 is re-read at the
    measured gap as a replay correction, and the module stays paper.

### 70. The dividend-yield put: a cash-secured put at the strike where a cheap payer's dividend yields its usual rate

*Source: the user, 2026-11-10 ("add as a research item, then we'll decide if a trading module is
worth the effort"), after a review of the options educator's free episode on dividend investing
with options (https://youtu.be/RKjYmfrj95E). Declared before any option quote was read; the screen
inputs (bars, dividends, statements) were read to place the target, as the target paragraph says.*

- **Question:** on dividend payers screened the educator's way (high trailing yield, payout under
  100%, positive earnings, a low P/E), does a cash-secured put sold at the strike where the forward
  dividend would yield the name's usual rate earn more, after costs and net of the market exposure
  it carries, than our short-put list's 16-delta put on the same names and months?
- **Where the edge would live:** a **valuation anchor**: a payer's yield reverts toward its own
  norm, so a stock bought at that yield is cheap, and the put's premium is paid on top. Against it,
  dividends are already in the put's price (the forward is lower by them), and a yield well above
  its norm is often the market expecting a cut.
- **Look-alikes:** the 2026-10-19 short-put delta sweep (16-delta, 45-60 days, closed at half
  credit, the best of the strike rules and near zero; this item's base); the income screen tests
  (IV/RV and momentum select no edge); item 25 (the skate put's expiry; its replay machinery is
  reused here); item 49 (a cash-secured put by a different entry rule, failed).
  `cherrypick hypotheses` lists no rejected row with this setup.
- **The screen**, on the first trading day of each month, over the liquidity verdict's tradable
  names, each read as of that day: trailing dividend (ex-dates in the 365 days to it) above zero;
  earnings per share from the latest annual statement whose period ended 90 or more days before,
  above zero; payout (trailing dividend over earnings per share) under 100%; a P/E at or under the
  median of the names passing so far; a split since that statement's period end makes the name
  unknown. The 30 highest trailing yields make the month's list; a name may enter only in a month
  it is listed.
- **The target:** the forward dividend (the latest payment at the trailing year's count) over the
  name's own usual yield, the median trailing yield on the first trading day of each of the 60
  months before, months whose trailing year holds a split skipped, 36 or more needed. The
  educator's own rule (a bill yield plus a premium for the stock's risk, his example 5% to 6.5%)
  was read on the screen inputs first: at 2025-26's bill rates it put the median listed name's
  target 57% under its close, where no put is bid, and at 2022's at or over the close on 80% of
  listings, so it is not declared. The declared target sits at or over the close on 56% (design)
  and 65% (holdout) of listings, where `y-strike` sells the put at the money: a high-yield screen
  picks names above their usual yield.
- **The arms**, one position a name at a time on the 45-60 day standard monthly, entered on a
  listed day while flat:
  - `y-strike`: the highest listed put at or under the lower of the target and the close, held to
    expiry; no lower strike is tried when it fails the spread bar.
  - `y-net`: the highest listed put at or under the close whose strike less its working credit is
    at or under the target (the educator's "84 put at $1 gets me in at 83"), the first passing the
    spread bar going down, held to expiry.
  - `d16-tp50` (the base): the listed put nearest -0.16 delta, bought back at half the credit.
  - `d16-hold` (reported, never judged): the same put held, to separate the strike from the exit.
  No earnings refusal (the strategy holds through reports, and every arm crosses the same ones); a
  span holding a split is refused; a leg must pass `core.legbars`' spread bar.
- **Measured:** per name and arm, edge = net less the delta-equivalent stock position over each
  trade, **its dividends with an ex-date in the trade included** (without them a put on a payer
  looks better than it is by the dividend the stock drops by), as a percentage of the mean capital
  (strike x 100) per year the name was listed. Fills at mid conceding a quarter of the bid-ask, real
  fees, $5 settlement; 3/8 of the spread as the stress. An assigned put is booked at its intrinsic
  value at the expiry close.
- **Windows:** design, entries 2025-09-01 to 2026-08-31 (run end 2026-10-16); holdout, entries
  2022 (run end 2023-02-17), a falling year, when a yield screen's names are tested.
- **Pass-or-fail rule**, per judged arm (`y-strike`, `y-net`) against `d16-tp50`, all must hold:
  - design: the per-name paired difference's mean above zero with a one-sided t above 2, Holm
    across the two arms; positive on more than half the names; the arm's own median edge above
    zero, and at the 3/8 stress;
  - holdout: the paired mean and the arm's own median edge above zero.
  - Under 20 traded names or 150 trades in an arm, or the base, in a window is no verdict.
- **Reported beside, never judged:** `d16-hold`; each arm's refusals by reason; how far under the
  close each strike sat; assignments; the listed names per month.
- **Rival explanations, each with its check:**
  - *The at-the-money put is just more market exposure:* **Check:** the edge takes off the
    delta-equivalent stock, dividends included; raw net is not the measure.
  - *The half-credit exit, not the strike, separates the arms:* **Check:** `d16-hold` beside.
  - *Dividends are already priced:* **Check:** the measure's dividend term; the forward in each
    slice carries the dividends due before expiry.
  - *Survivorship:* the pool is today's tradable verdict, so names that cut and fell out are
    missing, which flatters a yield screen. **Check:** stated as a limit; a pass is read as an upper
    bound and the holdout's falling year is the stricter half.
  - *A yield well above its norm prices a cut:* **Check:** assignments and the stock's move after
    them are reported per name.
- **Declared limits (B11):** one contract a name; annual statements only (no quarterly earnings);
  a special dividend counts in the trailing and forward figures; early assignment not modelled; a
  share held after assignment is not carried (the study's convention, as item 69's).
- **Data:** the liquidity verdict, history.db (bars, splits, reconciled dividends), fundamentals.db
  (`statements_annual`), and the chain-path store for the listed names' monthlies, fetched from
  `packages/backtest/scripts/dividend_put_item70.py requests`' file; results under the backtest
  data directory (`results/research/item70/`).
- **Decides:**
  - **A pass:** a proposal for a dividend-put screen on the Screeners page and, if the user wants
    one, a paper arm; nothing goes live from this item.
  - **A fail:** the yield anchor adds nothing over the 16-delta rule; the short-put list keeps its
    rule and no dividend screen is built.

### 71. A LEAPS call as leverage: the call held, against the same dollars in a daily-reset fund or a financed delta

*Source: the user, 2026-11-10, after a research review of LEAPS: "the leverage and capital efficiency
is the point of the strategy. I don't have enough capital to purchase hundreds and hundreds of shares
of most tickers." So the call is judged against what the same dollars buy in the same account, not
against the shares its delta stands for. The user chose the rival (a fund at the call's leverage, the
same dollars) and the four deep variants, then the two out-of-the-money arms when the fund was shown
not to reach their leverage. **Look-alikes, said out loud.** Item 36 holds the same year-long long and
reports it alone (`long-alone`, `long-alone-nostop`) against its short-call arms, never against
another way to hold the leverage; it is no verdict on coverage. Item 64 judges defined-risk bullish
structures against the entry delta in shares (this item's `financed` rival without the loan). The
2026-10-04 shield study priced a held year-long long off a model. **Seen before declaring:** item 36's
results file, including its `long-alone` rows, which are this item's `c90-45` call before any rival
(licensed: the figures stay in the local result); and the fund check below on public bars. No rival of
any arm has been computed on a quoted chain.*

- **Question:** for a trader whose capital is the constraint, is a long-dated call the cheaper way to
  hold leverage? Per dollar of debit, does the call held earn more, after costs, than the same dollars
  in a fund that resets to the call's leverage every day, or (for the out-of-the-money calls) than the
  same delta in shares financed at the bill rate?
- **Where the edge would live:** **two prices of leverage.** A deep call charges its leverage as time
  value: the implied financing in the strike and a bought put below it, with no dividend. A daily-reset
  fund charges it as volatility decay (about L(L-1)σ²/2 a year), its fee and its swap spread, and pays
  the dividend. The call's leverage drifts with its delta and its loss stops at the debit; the fund's
  is fixed and has no floor but zero. Against the call: wide year-long quotes, paid at every roll, and
  the variance premium is small at long maturities (Dew-Becker, Giglio, Le and Rodriguez, 2017), so the
  call buys little that is cheap.
- **Symbols and windows:** item 36's: XSP replayed on SPY, QQQ, IWM, GLD, SLV and SMH judged; AMZN,
  TSLA, AMD, NVDA and PLTR reported (chosen for being popular now, so a hindsight sample). Design
  2016-01-01 to 2021-12-31 (halves 2016-18 and 2019-21), holdout 2022-01-01 to 2026-10-23, read once
  and only for an arm that passes the design.
- **The arms**, one call at a time per symbol, entered the session after the last one closed, the strike
  the listed call whose delta (solved from the mid at no rate and no yield, the broker's convention) is
  nearest the target, the higher strike on a tie, refused when its quote fails pmcc's long spread bar:
  - `c90-45`: 0.90 delta, pmcc's year-long expiry (the listed standard monthly nearest 360 DTE in
    240-540), closed at 45 DTE;
  - `c80-45`: 0.80 delta, the same expiry and close;
  - `c90-120`: 0.90 delta, the same expiry, closed at 120 DTE (before theta speeds up; more rolls);
  - `c90-2y`: 0.90 delta, the listed standard monthly nearest 730 DTE in 540-900, closed at 45 DTE;
  - `c50-45` and `c30-45`: 0.50 and 0.30 delta, the year-long expiry, closed at 45 DTE.
  The expiry is drawn from what the vendor listed on the month's first session (item 36's probes for
  the year-long band; this item's own for the 2-year band). A close unquoted is retried next session;
  a call held to expiry settles at intrinsic with the $5 event. No stop: the debit is the stop.
- **The rivals**, each started every cycle with the call's own debit:
  - `fund` (judged for the four deep arms): a daily-reset fund at the call's entry leverage (delta x
    spot / price), on the underlying's total return, financed at the 3-month bill plus a spread, less a
    0.95% fee, 0.02% of its value paid each way at entry and exit.
  - `financed` (judged for `c50-45` and `c30-45`, whose 5-10x leverage no daily-reset fund survives):
    the entry delta in shares, the debit as the margin and the rest borrowed at the bill rate, held
    static for the cycle, dividends received.
  - `shares` (reported only): the debit in shares, unlevered.
- **The fund guard (public bars, gating):** the spread is fitted on 2011-2015, before either window,
  to six real funds (SSO and UPRO on SPY, QLD and TQQQ on QQQ, UWM and TNA on IWM); a session where a
  real fund sits more than 20 points from its multiple of the underlying is a split or a bad print the
  files miss and is left out, counted. The three 2x funds must track the model within 1.5 points a
  year in the design window. The 3x funds tracked with 2 to 3.5 points of noise of either sign, so they
  gate through a handicap instead: a fund-rival arm must beat the fund credited with the model's largest
  shortfall against any of the six in the design window. Read on 2026-11-10 (public data): spread
  +0.55% over bills; design gaps SSO +0.4, QLD +0.8, UWM -0.8, UPRO +2.2, TQQQ +3.5, TNA -2.8 points;
  handicap 2.8 points a year. UGL and AGQ (gold and silver at 2x) are reported.
- **Measured:** per symbol, arm and week, the call's marked return on the debit less costs, minus the
  rival's on the same debit, on the weeks the call was held at the previous Friday close and quoted at
  both; the pooled equal-weight mean of the per-symbol means, as a percentage a year. Costs are pmcc's
  fees and slippage over `tastytrade_costs`, in their own columns; 1.5x costs scales the call's fees and
  slippage and the fund's trading cost. A cycle that holds a split is dropped and its weeks excluded,
  for the call and every rival.
- **Pass-or-fail rule**, per arm against its judged rival:
  - design, all of: pooled mean above zero and above the handicap (fund-rival arms); its
    stationary-bootstrap one-sided 95% lower bound above zero (block 8, 20,000 draws, seed 71), Holm
    at 5% across the six arms on the bootstrap p; ahead on two thirds of judged funds; above zero in
    each half; above zero at 1.5x costs; above zero with the best year removed;
  - holdout, all of: pooled mean above zero and above the handicap; ahead on two thirds of judged
    funds; above zero at 1.5x costs;
  - a fund is judged in a window with 4 entries (3 for `c90-2y`), 120 priced weeks in the design or 90
    in the holdout, and no more than 20% of weeks missing (a held call unquoted, or flat after a data
    refusal); fewer than 4 judged funds is no verdict. The guards (fund, accounting, SPY's put-call
    parity) must hold, or every arm is no verdict.
- **Reported beside, never judged:** every rival for every arm and symbol, both windows; each one's
  drawdown on the debit; the median entry leverage; the median financing rate implied by the call and
  put at the call's strike, less the bill (indicative: parity is an inequality for American options);
  results by year; refusals and counts; the stocks.
- **Rival explanations, each with its check:**
  - *A bull market flatters any leverage:* **Check:** every rival carries the same leverage on the same
    dollars, so drift alone moves both sides; the halves and the 2022 holdout.
  - *The fund model is wrong:* **Check:** the fund guard on real funds, the 2x gate and the 3x
    handicap.
  - *The call's capped loss is what wins, in one crash:* **Check:** best year removed; drawdowns and
    the per-year table.
  - *Costs:* **Check:** 1.5x costs; costs in their own columns.
  - *One lucky arm of six:* **Check:** Holm across the six.
  - *Hindsight names:* **Check:** the stocks are reported, never judged.
- **Declared limits (B11):** one contract a symbol; the fund is a model, not a traded price; the
  financed rival borrows at the bill rate, which no retail account does (a margin account pays more;
  an IRA cannot borrow), so it flatters that rival; early exercise is not modelled; XSP's tax treatment
  and the 2-year arm's long-term gains are not in the measure.
- **Data:** the chain-path store (item 36's paths answer the four year-long arms; the 2-year listing
  probes and the `c90-120` and `c90-2y` paths are fetched from this script's `listing` and `plan`
  files), history.db (bars, splits, reconciled dividends, the leveraged funds' bars), Treasury's
  3-month curve files from 2011; results under the backtest data directory
  (`results/research/item71/`).
- **Decides:**
  - **A pass:** the call is the cheaper leverage on those funds for an account that cannot borrow,
    and it names the long for the follow-up below. Nothing goes live from this item.
  - **A fail:** a leveraged fund (or, out of the money, a financed delta) holds the same exposure for
    less; LEAPS are not proposed as stock replacement.
  - **Next either way:** the user asked (2026-11-10) for a study of selling calls or puts against the
    LEAPS once this one is done. Calls are item 36's arms on the chosen long; a put against a call is
    a levered synthetic long, so in an IRA it is a put spread.

### 72. MEIC's live rule on XSP: no stop, or a stop at 1x, 1.5x or 2x the credit, at four wing widths

*Source: the user, 2026-11-11, putting MEIC live on a second broker login: XSP, a tenth of SPX, in a small
margin account. Its kill criteria stand in as main's SPX criteria scaled by a tenth until they are
derived from an XSP replay, and the user asked for that replay to "test a no stop and 1x stop against
the 2x stop at various wing widths", adding 1.5x, widths 1 to 4. No backtest has run on XSP, and MEIC
paper has no XSP record under this rule. Declared here before any of it is run.*

- **Question:** on XSP, does the rule live trades (`pm-200` entering once a day 14:00–14:30, a per-side
  stop at 2× the whole credit, 1-point wings) earn after costs; and does any other stop rule or width
  beat it, session for session, without risking more per dollar earned?
- **Where the edge would live:** **premium**, SPX's claim on a tenth of the index: a 16-delta 0DTE condor
  is paid more than the moves that reach its shorts. XSP pays the same fee per contract on a tenth of the
  premium, so the costs are the first thing the claim must survive. The stop and the width decide how
  much of a move the condor pays for: a tight stop pays often and small, no stop pays rarely and up to
  the wing.
- **Look-alikes:** item 23 (the same rule on SPX); items 43 and 50 (width on SPX, gates off and on);
  item 7 and the 10-18 condor study item 23 cites (stop mechanics on SPX); item 68 (the same rule on QQQ
  and NDX).
- **Rival explanations, each with its check:**
  - *The costs on a tenth of the premium:* **Check:** the verdict fill is the module's own (an eighth of
    each leg's spread from mid) with XSP's fees from `core.fees`; the reference's stress fill, halfway to
    the natural fill, is reported beside it in the design window; every judged arm's own net must stay
    positive at 1.5× fees.
  - *Paying more by risking more:* a wider wing earns more credit on more buying power. **Check:** a
    wider challenger's net over buying power must be at least the reference's over the same sessions.
  - *A tight stop priced at its trigger:* **Check:** the stop rests at the broker as live's does (a
    stop-limit, its limit a tenth of the trigger above, filled under the replay's own resting-stop model
    at the tick); the share of entries with a side stopped is reported per arm.
  - *The store's strike window:* **Check:** a coverage step first reports the sessions, the strike
    spacing near spot and the share of hourly 16-delta shorts whose wing is quoted at each width.
  - *A calm span:* **Check:** positive in both time-halves (the reference's net, each challenger's
    difference).
  - *Searching a grid:* **Check:** Holm across the fifteen challengers; the grid is fixed here.
- **The structure:**
  - Each arm is item 23's `live-1400` on XSP: the registry's `pm-200` (16 delta, 30-minute spacing, its
    credit floor and call-delta ceilings) with entries 14:00–14:30, so one condor a session, `symbols`
    set to XSP and `wing_width_points` to 1, 2, 3 or 4 points.
  - Its stop is one of: **none** (`per_side_stop_management` off, held to the close), **1×**, **1.5×**
    or **2×** the whole credit per side, each resting at the broker (`stop_resting`).
  - **The reference:** `s20-w1`, the rule live trades. **Judged against it:** the other fifteen
    (`none-w1` … `s15-w4`).
  - **Reported, never judged:** the reference's stress-fill twin (design window only); `control`, which
    the runner requires, pointed at XSP.
  - The credit floor is a share of the width, so it refuses more of the wider condors. That is the rule
    as live has it, not a tuning.
- **Costs:** MEIC paper's own model: fees from `core.fees` for XSP, the module's slippage share, stops
  under the resting-stop model, the rest settled at the store's close.
- **Measured:** each session's summed net per arm, in dollars at one condor; each session's buying power
  per arm from the run's ledgers; per arm, the share of entries with a side stopped.
- **Sizing, reported:** each arm against a capital given at run time (the account it would trade in;
  the figure stays in the local queue row, never here): its worst session and its 99th-percentile
  drawdown over 100 sessions (the bootstrap the kill criteria use), each as a share of the capital, and
  the most whole condors that drawdown allows within 30% of it. Description only: it moves no verdict
  and writes no config.
- **Window and sample:** the backtest's own windows over XSP's wide 60 s vendor store
  (`XSP-60s-wide.db`, 40 strikes each side).
  - **Design:** 2022-05-16 to 2025-06-30. **Holdout:** 2025-07-01 to 2026-10-12, run straight after the
    design whatever it shows. It counts toward a pass only after a design pass.
  - Only sessions with a same-day XSP expiry exist, so the early part of the design window holds fewer
    sessions than SPX's.
  - Neither window has run on XSP under any rule, so both are out of sample.
  - **Both runs are provisional, and stay so:** MEIC validation has not unlocked, and XSP cannot
    unlock it, since nothing records XSP to validate against. The holdout spends once per arm through
    `unvalidated_holdout`.
  - Fewer than 100 sessions in a window is no verdict.
- **Pass-or-fail rule:**
  - **The reference:** its own mean session net above zero with a one-sided t above 2 (a session with
    no entry counts at zero), positive in each time-half, still positive at 1.5× fees; then the
    holdout: mean above zero with a one-sided t above 2.
  - **Each challenger**, paired with the reference session by session: the mean difference above zero
    with a one-sided t above 2; Holm across the fifteen; the difference positive in each time-half; the
    challenger's own net still positive at 1.5× fees; wider than one point, its net over buying power at
    least the reference's over the same sessions; then the holdout: the paired mean above zero with a
    one-sided t above 2.
- **Declared limits (B11):** 60 s ticks; a resting stop fills under the replay's model, not a recorded
  fill; strikes beyond the stored 40 do not exist here; the settlement print is the store's close.
- **Name split (B9):** does not apply; one symbol.
- **Data:** one new store, declared in `stores.STORES` and fetched by the research queue's
  `fetch-sessions` with `dataset` XSP (`store_tag` wide). `packages/backtest/scripts/meic_xsp_item72.py --step
  coverage`, then `--step study --window design|holdout --capital C`, builds a scratch MEIC arm registry
  from the machine's and runs `cherrypick.backtest.runner`. Results go under the backtest data directory
  only; this plan records the verdict.
- **Kill criteria:** `--step kill`, after both windows, derives the reference's kill criteria from its own
  trades across both (`core.killcriteria`, as main's were derived from SPX's), written under the
  backtest data directory as a block in the live config's shape. A person puts it in the config; the
  script never does.
- **Decides:**
  - **The reference fails:** the rule does not earn on XSP after costs; the proposal is to stop the
    XSP account's entries.
  - **The reference passes, no challenger does:** live stays at a 2× stop on 1-point wings, with the
    derived kill criteria in place of the scaled ones.
  - **A challenger passes:** a proposal to move the XSP account to it at a declared boundary, read with
    its sizing: a setting the account cannot carry within its own limits is not proposed, whatever it
    earns.

### 73. More condors in MEIC's live window: one, two and three a session between 14:00 and 14:30

*Source: the user, 2026-11-12, after reading the `bp-10k` paper arm and two videos that stop only the
short leg: the aim is "to possibly allow more 2pm-230pm trades". Live opens one condor a session in that
window. Before any change to the stop, the first question is whether a second or third condor there earns
its own keep, or is the same afternoon's risk taken again. Declared here before any of it is run.*

- **Question:** on the rule live trades (`pm-200` entering 14:00–14:30, a per-side stop at 2× the whole
  credit resting at the broker, 10 wide), does a second condor ten minutes after the first earn after
  costs, and does a third, without more drawdown per dollar earned than one condor a session carries?
- **Where the edge would live:** **premium**, the same claim the first condor makes: a 16-delta 0DTE
  condor is paid more than the moves that reach its shorts. A later entry in the same half hour sells the
  same afternoon again, on less time and usually the same strikes. If the claim holds per condor, more
  condors earn more; but they settle against one closing print, so their losses arrive together.
- **Look-alikes:** item 24 (the entry slot, one condor a session: 14:00 stays); item 48 (live's stop, one
  condor a session: 2.0× stays); the 2026-10-19 one-a-day read of `pm-200`'s ledgers, which picked 14:00
  as the best half hour; the `bp-*` paper arms, which stack condors through the whole day under a
  buying-power cap.
- **Rival explanations, each with its check:**
  - *The same trade twice:* condors minutes apart on the same strikes are close to one larger position.
    **Check:** each larger arm's mean session net over its 99th-percentile 100-session drawdown must be at
    least the smaller arm's, with the drawdown bootstrapped from whole sessions, since resampling single
    trades would break up the days they lose together. The correlation of each increment with the smaller
    arm's session net is reported.
  - *Fees:* each extra condor pays its own. **Check:** the increment still positive at 1.5× its own fees.
  - *A calm span:* **Check:** the increment positive in each time-half.
  - *An entry that changes another:* **Check:** none can here (no overlap rule, no buying-power or
    concurrency cap that binds), so each larger arm's first entries are the smaller arm's; the share of
    sessions where that holds is reported.
- **The structure:**
  - Each arm is the registry's `pm-200` (16 delta, 10 wide, its credit floor and call-delta ceilings, a
    per-side stop at 2× the whole credit) with entries 14:00–14:30 and the stop resting at the broker as
    live's does (`stop_resting`, its limit a tenth of the trigger above).
  - `n1`, `n2`, `n3`: at most one, two or three condors a session (`daily_ic_trade_target`, a hard cap
    under `stagger_entries`), at least ten minutes apart. A session whose credit floor refuses the early
    ticks takes fewer. `pm-200` blocks no overlap, so a later condor may sit on the first one's strikes.
  - `n1` is live's rule. **Judged:** the `second` increment (`n2 − n1`, session by session, the second
    condor's net) and the `third` (`n3 − n2`).
  - **Reported, never judged:** each arm's own net, t, halves, worst session and drawdown; each session's
    buying power summed over its condors, median and largest; per arm the share of entries with a side
    stopped; `control`, which the runner requires.
- **Costs:** MEIC paper's own model: fees from `core.fees`, the module's slippage share, stops under the
  resting-stop model, the rest settled at the store's close.
- **Measured:** each session's summed net per arm, in dollars at one contract a condor.
- **Window and sample:** the design window only, 2022-05-16 to 2025-06-30, over the 60 s vendor store
  (`SPX-60s.db`). This window's holdout dates were read through `pm-200` and `pm-200-1400` on 2026-10-19
  (this plan's exception), so evidence past the design has to come from sessions after 2026-10-12. The run
  is provisional: MEIC validation has not unlocked. Fewer than 100 sessions is no verdict.
- **Pass-or-fail rule**, per increment, all must hold, one session one observation (a session with no
  extra condor counts at zero):
  - the mean above zero with a one-sided t above 2. No Holm step: on 100 sessions or more, t above 2 is
    a one-sided p below 0.024, under Holm's strictest bar for two tests, so it could never bind;
  - positive in each time-half;
  - still positive at **1.5× the increment's own fees**;
  - the larger arm's mean session net over its 99th-percentile drawdown at least the smaller arm's.
  - The proposed count is the largest k whose every increment up to k passes: a third condor that passes
    counts for nothing when the second did not.
- **Declared limits (B11):** 60 s ticks; each entry at the first tick that clears after its spacing; a
  resting stop fills under the replay's model, not a recorded fill; one contract a condor, so a larger
  live quantity is not modelled; the settlement print is the store's close.
- **Name split (B9):** does not apply; one symbol.
- **Data:** no new store. `packages/backtest/scripts/meic_1400_stack_item73.py --window design` builds a
  scratch MEIC arm registry from the machine's and runs `cherrypick.backtest.runner`. Results go under the
  backtest data directory only; this plan records the verdict.
- **Decides:**
  - **A pass at k:** a proposal to run `n<k>` as a paper arm beside live's rule, read on sessions after
    2026-10-12, before any change to live's `max_structures_per_day` or its buying-power cap. The
    short-leg-only stop the videos describe is the next question on that stacked book, declared as its
    own item.
  - **A fail:** live stays at one condor a session; more entries in the window are closed as a lever, and
    the short-leg-only stop is not pursued for that purpose.
- **Forward check (declared 2026-11-14, before any paper trade):** `pm1400-n3` is read against this study's `n3` by `run.py forward-checks`: its net per session from 2026-11-16, against the replay's mean session net and the spread its own t implies, `pm1400-n1` counted beside it. Collecting until 40 sessions; then kill at z of -2 or below, drift at -1 or below or a paper mean at or under zero, confirm otherwise. The increment over `pm1400-n1` is judged on the three bars when the forward read is done; nothing changes live before then.

### 74. The super bull as leverage: against the same delta financed on the same capital

*Source: the user, 2026-11-13, on a super bull they hold with its long call a monthly later (manage
names it `super bull (diagonal)` from #1043). Its first framing judged it against shares of the same
delta; the user corrected that, as for item 71: capital efficiency is the point, so the rival is what
the same capital buys. **Seen before declaring:** items 14 to 16 (single-name and fund put spreads
lost after costs at every short delta) and the literature on single-stock skew. No chain of this
item's names has been read for it.*

- **Question:** for a trader whose capital is the constraint, does a super bull, a short put spread
  financing a long call spread, earn more per dollar of capital than the same delta held on that
  capital and financed at the bill? On one expiry, and with the long call a monthly later?
- **Where the edge would live:** three candidates. **Drift** (long delta), which the rival shares, so
  the test is built around removing it. **Put skew**: the short puts are sold at a richer implied
  volatility than the calls are bought. **Term structure**, for the diagonal: the later long call keeps
  value past the front expiry. Items 14 to 16 found no edge in the short put half on its own, and
  steep single-stock put skew is known to forecast underperformance, so the prior is a fail beyond
  leverage.
- **Look-alikes:** item 64 tests a backspread and butterflies against delta-matched shares (declared,
  not run); item 71 tests a long call as leverage against a fund or a financed delta. No row has
  tested a super bull.
- **Rival explanations, each with its check:**
  - *A bull market flatters any leverage:* **Check:** the verdict is on the excess over `financed`,
    which holds the same delta on the same capital; both design halves; the 2022 holdout.
  - *One name or one year:* **Check:** equal weight across names in each cycle; results by name and by
    year.
  - *Four arms, one lucky:* **Check:** Holm at 5% across the four.
  - *Costs on four legs:* **Check:** net and excess still positive at 1.5x costs.
  - *Fills:* the working price on every leg, open and close.
- **The names (declared, chosen with hindsight):** SPY, QQQ, IWM; AAPL, MSFT, AMZN, GOOGL, META, NVDA,
  JPM, BAC, XOM, CVX, UNH, JNJ, PG, KO, WMT, HD, COST, V, DIS, CAT. Each has weekly options and deep
  monthly books today; the label is today's, which B11 declares. Hindsight flatters the raw return
  more than the excess, since the rival holds the same names.
- **The cycle:** for each name and each standard monthly expiry F, with B the next monthly, enter on
  the session nearest 35 days before F (28 to 42) and, separately, nearest 52 (45 to 60). Strikes by
  |delta| (Black-76 at r = 0 off each leg's mid and its chain's parity forward): F's short put nearest
  0.30 and long put nearest 0.20 below it; the long call nearest 0.20, in F (`A`) or in B (`B`); F's
  short call nearest 0.10 above the long call. One contract each.
- **The four arms:** A35, B35, A52, B52.
- **Capital:** the put spread's width less the net credit (plus the net debit): the expiry's maximum
  loss for A, and for B the same with the long call counted at nothing, which is what an IRA holds. A
  trade is kept only when its net premium is under a quarter of its capital (manage's directional
  test).
- **Exit, manage's directional rules as live from 2026-11-13:** the whole structure on the first close
  whose gross gain reaches the lesser of half the max gain (the call spread's width plus the net
  credit; B's long at intrinsic only) and 1x the capital; or whose gross loss reaches half the capital;
  else 3 days or fewer before F. No time exit. A long with no bid on the close is left to expire at
  nothing; a short is always bought back. A session where a leg does not price is passed over.
- **Costs:** the suite's tastytrade schedule on every contract, open and close (`cherrypick.core.fees`).
- **The rival, `financed`:** the structure's entry delta in shares, held on the same capital with the
  rest borrowed at the 3-month bill, over the same days: the delta times the change in F's parity
  forward (which carries the borrowing and the dividend), plus the capital's own interest at the bill.
  `shares` (the delta without the financing) is reported only.
- **Measured:** per trade, net and excess (net less `financed`) as a share of capital. One observation
  is one cycle month: the equal-weight mean over the names that entered.
- **Window and sample:** **design** entries 2016-01-01 to 2021-12-31; **holdout** entries 2022-01-01 to
  the front expiry of 2026-11-20, read only after a design pass. Fewer than 50 cycles, or more than 5%
  of an arm's entries without an exit mark, is no verdict.
- **Pass-or-fail rule**, per arm, all must hold:
  - mean net return on capital above zero, with its stationary-bootstrap one-sided 95% lower bound
    above zero (mean block 3 cycles, 20,000 draws, seed 74);
  - mean excess return on capital above zero, with its lower bound above zero, and Holm at 5% across
    the four arms on the bootstrap p;
  - excess positive in each time-half of the design window;
  - net and excess still positive at **1.5x costs**;
  - then the holdout, with the same checks.
- **Minimum detectable effect (B12):** computed per arm from the design window and recorded in the
  local result before the holdout is read.
- **Declared limits (B11):** end-of-day marks only; deltas at r = 0; the forward of F stands in for
  the stock in the rival and B's leg delta is taken against B's own forward; early assignment is not
  modelled; the rival borrows at the bill, which no retail account does (an IRA cannot borrow at
  all), so it flatters the rival; the names are today's.
- **Reported, never judged (B13):** the put spread alone and the call side alone per dollar of their
  own capital (the fees split evenly), which says whether financing the calls with the puts beats the
  calls alone; `shares`; `hold` (the 3-day close alone); B less A per cycle; entry put skew (the
  0.25-delta put's implied volatility less the call's) in terciles within each cycle, Holm across the
  three, which decides nothing and would need its own declared test.
- **Data:** `packages/backtest/scripts/super_bull_item74.py requests` writes the path fetch (each
  name's monthlies from 2016, from 100 days out, 3,036 paths on 2026-11-13); `study` reads
  `eod_chains.db` and the Treasury curve files, and loads item 59's script for the chain, forward and
  delta. Results go under the backtest data directory only (`results/research/item74/`).
- **Decides:**
  - **A pass:** that arm is the cheaper leverage on these names after costs; it goes to manage's ideas
    with its robustness report, for the user to review. Advice only.
  - **A fail or no verdict:** a super bull is a directional bet that adds nothing over the same
    leverage held plainly; manage keeps judging it as directional, sized to the per-trade budget, and
    no income label is given it.
### 75. A third-party portfolio of eight short-dated option rules, read over all history at once

*Source: the user, 2026-11-13. A third-party portfolio publishes eight rule sets (settings and a bot
decision tree for each) at two sizes; the user chose the larger and approved a paper reproduction plus a
backtest of all eight over every session the data allows. **The user chose no design/holdout split:**
the verdict is read over the whole history in one pass. This declares the rules and the pass bar before
any of it is run. More rules from the same source are expected, so the engine is configuration: a new
rule is a new arm entry, and a new entry is declared as its own item or as an amendment here before it
is read.*

- **Question:** does each of the eight rules, as a trader would run it (the bot's decision tree, not
  only the stated backtest settings), earn after the suite's costs and fill model on the SPX and GLD
  history we can reconstruct, and does the portfolio of the eight earn more than its drawdown?
- **Where the edge would live:** three claims, one per family. **Premium** in the four short-premium
  SPX arms (an 0DTE iron fly at the prior close, a 0DTE iron condor, a 0DTE put spread, an opening-range
  put spread): the chain overprices the move to the close. **Gamma pin** in the 1DTE iron fly at the
  largest absolute-GEX strike. **Drift or reversion** in the three long-premium arms (a 20-day and a
  1DTE GLD call spread, a 0DTE long put): bought convexity with a filter that picks the day.
- **Look-alikes already in the register:** item 9 (the 13:45 condor with a trend gate: failed); item 10
  (a fly pinned to the prior close: failed); item 11 (the 1DTE GEX-strike fly: retired unrun, no store
  held its entry); item 12 (GEX levels as a gate: failed); items 14 to 16 (credit spreads: no edge after
  costs at any short delta); item 58 (the closing fly: failed); item 60 (event-gated flies: failed); item
  61 (the 13:45 condor read on 2025-26: observation); item 65 (the intraday premium map). This item
  retests none of them as such: it tests the third party's whole rule, filters and sizing included. A
  pass here would contradict items 9, 10 and 12 on the arms that resemble them, and says so.
- **Rival explanations, each with its check:**
  - *Costs:* **Check:** every verdict is at the suite's slippage model; the stress and mid are reported.
  - *One year or one regime:* **Check:** the pass needs both time-halves; each calendar year is reported.
  - *Filters fitted to the sample (the source tuned them on its own history):* **Check:** the sessions
    from 2022-05 to 2023-06 precede the source's own tested window, which starts 2023-07; they are
    reported as their own descriptive row. They are not a holdout (the user chose none) and judge
    nothing.
  - *Eight arms, one lucky:* **Check:** Holm at 5% across the eight on the bootstrap p.
  - *Bot versus backtest settings:* the bot's tree adds rules the stated settings omit (the 13:00 put
    spread only when the opening-range arm holds nothing that day; the 1DTE fly skips a PMI release
    through its expiry). **Check:** where feasible both variants run; the bot's tree is the verdict
    variant and the other is reported.
- **The arms** (names are ours; each is one config entry in `cherrypick.ensemble`):
  - `iron-fly-1000`: SPX 0DTE iron fly, 10:00, Mon/Wed/Fri, short strikes one cent above the previous
    close, 10-point wings, up to $250 of risk; skipped on PMI and sentiment release days; entered only
    with the day's move within +/-1.1 standard deviations, expected move at least 0.3%, mid at most
    9.65, bid/ask at most $2.00.
  - `iron-condor-1345`: SPX 0DTE iron condor, 13:45, Mon/Tue/Thu/Fri, short put 5 points below spot,
    short call 10 above that put, 5-point wings, 2 contracts; VIX below 20, spot above its 10-day EMA,
    reward/risk at least 95%.
  - `put-spread-1300`: SPX 0DTE put spread, 13:00, Mon/Tue/Fri, short put at least 0.05% below spot,
    10 wide, 2 contracts; skipped on a services PMI day and on days the opening-range arm holds a
    position; change within -0.5 to +2 SD, intraday RSI(14) below 70, Stoch(14,3,3) above 50, GEX ratio
    over the 50 nearest strikes above 0.
  - `iron-fly-1dte-1330`: SPX iron fly to the next market day, 13:30, every weekday, short strikes at
    the largest absolute-GEX strike of the 6 nearest, wings 0.5% or the nearest listed beyond, the call
    wing matched to the put wing, 1 contract, up to 2 open; skipped when a PMI release falls from today
    through the expiry; gap at least -0.75%, spot above its 30-day SMA, the 20-nearest max-GEX strike
    within 0.5% of spot on each side, reward/risk at least 200%; closed at a 15% profit or an index
    touch of -0.5%.
  - `gld-call-spread-20d`: GLD call spread about 20 days out, 12:30, long 0.30 delta, short 15 dollars
    above, 2 contracts, reward/risk at least 450%, one entry per 14 calendar days, up to 2 open, closed
    an hour before expiry.
  - `long-put-1030`: SPX 0DTE long put at -0.10 delta or nearer to zero, 10:30, Wed/Thu, up to $300;
    skipped on CPI and monthly-expiry days; VIX change at most 0% and index change at least 0% from
    the previous close.
  - `gld-call-spread-1dte`: GLD call spread to the next market day, 12:20, long 0.50 delta, short 10
    dollars above, 3 contracts, reward/risk at least 200%, change 0% to 0.7%, up to 2 open; skipped
    from today through expiry on FOMC, CPI and quarter end; closed 15 minutes before expiry.
  - `orb-put-spread`: SPX 0DTE put spread, entered on the first break above the 60-minute opening
    high, no later than 13:00, Mon/Tue/Fri, short -0.35 delta, 20 wide, 1 contract; skipped on FOMC,
    month-end and first-weekly days; mid at least 0.15, bid/ask at most $2.00, GEX ratio over 16 and
    over 2 nearest strikes at least -1.5, put GEX over the 4 strikes above at most -90 million; stopped
    on a spot touch 10 points below entry.
  - Sizes are the source's larger set, taken as stated; "up to $X" sizes to the largest whole contract
    count whose maximum loss stays within $X, minimum one.
- **Costs and fills:** fees from `cherrypick.core.fees`; the **verdict fill** is the suite's slippage
  model (`fees.slippage_dollars`); halfway from mid to the natural fill is the **stress**; mid is
  context. The source's stated slippage ($0.03 to $0.05 a structure) is reported beside them.
- **Window and sample:** every session the stores hold, from 2022-05-16 for the SPX arms to the last
  stored session, **one pass, no design/holdout split** (declared by the user). Fewer than 100 entered
  sessions in an arm is no verdict for it. GLD arms run from the first session whose intraday chain is
  stored.
- **Pass-or-fail rule**, per arm, all must hold (one entered session one observation, net at the
  verdict fill, dollars at the source's sizes):
  - mean net above zero with a one-sided stationary-bootstrap 95% lower bound above zero (mean block 5
    sessions, 20,000 draws, seed 75), and Holm at 5% across the eight on the bootstrap p;
  - net positive in each time-half of the whole history;
  - net at or above zero at the **stress fill**;
  - net still positive at 1.5x fees.
  - The **portfolio** (all eight stacked, as sized) passes when its net is positive at the verdict and
    stress fills and its 99th-percentile 100-session drawdown (whole-session bootstrap) is smaller than
    its mean session net times 100.
- **Minimum detectable effect (B12):** computed per arm from the stored sample and recorded in the
  local result file.
- **Name split (B9):** does not apply; two symbols, each with its own arms.
- **Declared limits (B11):** the history is read once, so a pass is a fact about these sessions and
  not a holdout-confirmed edge; the paper arms, read forward from the day they run, are the only fresh
  evidence. 60 s quotes; entries at the first minute at or after the entry time; an opening-range break
  at the first minute whose high exceeds the opening high; spot-touch stops are checked per minute; GEX
  is the profile of the stored chain; delta is the vendor's. An event date that cannot be rebuilt for a
  period runs without that gate for the period, and the row says so. The GLD chains are fetched
  intraday only for the sessions the entry filters can pass; a session not fetched counts as not
  entered. A position open at the last stored session is settled at that close.
- **Readings fixed before the run** (the source's text left each open; `packages/ensemble/CLAUDE.md`
  holds them in full):
  - the standard-deviation move is the move from the previous close over one day's sigma taken from the
    previous close's VIX;
  - the GEX ratio is (call gex + put gex) divided by the smaller of call gex and the absolute put gex over
    the window of strikes; a window the store cannot fill (the 60 s store keeps 20 strikes each side, the
    50-strike window asks for 100) is capped at the strikes it holds;
  - intraday RSI(14) and Stoch(14,3,3) read completed five-minute bars; reward/risk is read at the
    structure's mid; "up to $X" sizes to the largest whole count within X and never fewer than one;
  - a strike "just above the previous close" is the listed strike nearest it; the opening-range arm
    evaluates once, at the first minute above the range's high;
  - the first-weekly, month-end, quarter-end, options-expiry and PMI days are computed from the calendar
    (PMI as the first and third trading days of the month); sentiment releases are the second and fourth
    Fridays unless the suite's own record has the date; CPI dates are known only where the suite's FRED
    history reaches, and an arm runs without that gate where it does not, the row counting those
    sessions;
  - a sold leg needs a bid: a structure without one is skipped and counted, which may remove most of the
    1DTE GLD spread's days;
  - a position expiring today stops counting toward an arm's open limit at that day's open; the SPX
    day-before-expiry fly is marked on the fetched five-minute bars on day one (a touch is tested on the
    one-minute spot and closes on the latest bar) and on the one-minute store on day two.
- **Reported, never judged (B13):** per arm and combined: the scorecard, the neighbours of each declared
  threshold (plateau or lone peak), the result at 1.5x and 2x costs, `drawdown_range`, each calendar
  year, and the descriptive 2022-05 to 2023-06 row; each arm with its filters off (what the gates
  contribute); the bot-tree and stated-settings variants side by side.
- **Data:** no rule enters beyond this section. The SPX store exists (`SPX-60s.db`); the SPX 1DTE
  chains across two sessions and GLD's intraday chains are fetched by the research queue first; public
  event dates are rebuilt by a committed script into `~/.cherrypick`. Scripts are
  `packages/backtest/scripts/ensemble_item75.py` over `cherrypick.ensemble`. Results go under the
  backtest data directory only (`results/research/item75/`); this plan records the verdict.
- **Decides:**
  - **A pass for an arm:** that arm is built as a paper arm in the ensemble module and read forward
    before any live consideration, and the failed look-alike items above are annotated.
  - **A fail:** the arm is not built; if all fail, the module stays scaffolded and disabled for the
    additional rules expected.

### 76. The ladder's stuck lots: covered calls sold after day 18, at three strike rules

*Source: the user, 2026-11-13. The Discord group posted its method: a lot not sold at +4% within 18
days moves to their "trade hospital", where they sell calls against it until it recovers. Their sheet
shows calls about 5% over the lot's cost, one to five months out. The user asked to adjust the strike
to recover premium, and chose three strike rules, judged together. Declared after items 26 (failed),
27 (`decay` passed) and 29 (options in place of the lot failed on crossing costs). No option quote
for this question has been read.*

- **Question:** once a ladder lot has been open 18 days, does selling covered calls against it until
  it is called away or recovers make more than holding it for its +4% target, after the calls'
  costs?
- **Where the edge would live:** in **premium**, not a signal. A leveraged fund's calls are rich, and
  a stuck lot is mostly waiting. Against that: a call caps the sharp rebound that is a stuck lot's
  way out, and a lot far under its cost earns little for a call at or over its cost. Item 29 found
  the options' crossing costs decide this kind of question.
- **Names:** SOXL and TQQQ, item 29's, whose chains the subscription serves from 2016.
- **The lots:** item 26's `once` at a cap of 3 lots a name, **100 shares a lot** (a call covers 100):
  a lot at 93% of the previous close, filled on daily bars as item 26 fills them, item 26's 0.05% a
  side on shares. Every arm, the baseline included, judges **the same lots**: the lots `once-3`
  opens with the baseline's exits, so a call arm's longer or shorter hold never changes which lots
  exist.
- **The hospital:** a lot still open at the close of the first session 18 or more calendar days
  after its buy session enters the hospital at that close. Before that, every arm treats it as item
  26 does.
- **The call:** one contract a lot, sold at the hospital close and again at each expiry that does
  not end the lot. The expiry 35 to 60 calendar days out nearest 45 (the earlier on a tie); none, and
  the lot waits for the next session that has one, counted. Held to its expiry, never bought back
  early.
- **The strike rules,** read at the sale's close C, the lot's cost P per share and the premium
  already banked on the lot B per share, among strikes quoted on both sides:
  - **`breakeven`:** the lowest strike K with K + B + (this call's bid) >= P. A call-away then never
    realises a loss. When no listed strike qualifies, the highest listed strike, counted.
  - **`delta30`:** the strike whose delta is nearest 0.30 (Black-Scholes from its mid, the 3-month
    bill rate, no dividend, calendar days), the lower on a tie. It may sit under P.
  - **`cost5`:** the lowest strike at or above 1.05 P, the group's practice; none listed, the
    highest, counted.
- **At each expiry:** a close at or over K assigns the call: the shares go at K and the lot ends. A
  close under K lets it expire; the lot then ends if that close is at or over 104% of P (sold at the
  close), and otherwise sells the next call at that close.
- **The baseline, `hold`:** the same lot with no call, held to its +4% target as item 26 exits it.
  **Reported beside, unjudged:** item 27's `decay` on the same lots.
- **Measured,** per hospital lot: the arm's whole-lot net (shares, premiums, fees, assignment) less
  `hold`'s, in dollars per 100 shares. A lot open at the window's end is marked at that close, its
  open call at the ask. Reported beside: the days each arm spends in the hospital, capital-days,
  premium banked, how many lots end below cost (a realised loss, possible only under `delta30`), the
  rebound given up (lots where `hold` sold above the strike that capped the arm), and the worst lot.
- **Costs:** calls sold at the bid (the natural); mid reported. The suite's tastytrade schedule
  (`cherrypick.core.fees`): $1.00 a contract to open, exchange and regulatory fees on every
  contract, the broker's assignment fee on an assignment, nothing to let a call expire. Shares pay
  item 26's 0.05% a side.
- **Windows:**
  - **Design:** 2016-05-02 to 2024-12-31 (lots bought in it; a lot is followed to its end or the
    window's).
  - **Holdout:** 2025-01-02 to the last session the bars hold when `plan` runs, recorded in the plan
    file, counting only after a design pass.
  - Fewer than 30 hospital lots across both names in the design window is no verdict; a holdout with
    fewer than 10 is read and reported, and the verdict is then provisional.
- **Pass-or-fail rule,** per arm, all must hold:
  - in the design window, the mean paired difference above zero with a one-sided t above 2, one lot
    one observation, Holm across the 3;
  - positive in each time-half of the design window and on each name;
  - still positive with option fees at 1.5x and every call sold $0.05 under the bid;
  - then the holdout's mean paired difference above zero.
- **Rival explanations, each with its check:**
  - *A bull market lifting every stuck lot:* each arm is paired with `hold` on the same lot, whose
    drift is in both.
  - *Costs read too kindly:* the verdict is at the bid; mid is reported only.
  - *One volatility regime:* the design holds 2018, 2020 and 2022's falls, and both halves must
    agree.
  - *One name:* positive on each of the two.
  - *Premium bought with locked-in losses:* the realised-loss count and the rebound given up are
    reported for every arm.
  - *Three arms, one lucky:* Holm across the three.
- **Minimum detectable effect (B12):** from the design window's own spread of paired differences,
  recorded in the local result before the holdout is read.
- **Declared limits (B11):** end-of-day quotes only, so a call is sold at the close and assignment is
  read at the expiry's close. Early assignment is not modelled; the funds' small distributions are
  ignored. Black-Scholes deltas, not the vendor's. The call is never managed before its expiry. A
  split ex-date inside a call's life closes the call at the session before at its ask and sells a new
  one at the ex-date session's close, on the post-split chain; the shares follow the split.
- **Settled with the replay, before the history was fetched (2026-11-13):**
  - The bars are the technicals history's raw daily bars. The ladder's fills and ratios read them
    split-adjusted; strikes are read against the day's raw close, and the lot's cost P and the banked
    premium B are restated on each sale's own basis.
  - A window's ladder starts fresh at its first session. A lot sold by the baseline in the hospital
    session itself was not open at that close and is no hospital lot; a hospital session after the
    window's last does not count.
  - B is the premium received at the bid, gross of fees, less the buy-back of any call closed at a
    split or at the window's end.
  - A lot waiting for an expiry (none in range, no chain for the sale's close, or no strike the rule
    can pick, `delta30` with no delta among them) has no target and no exit, and the next session is
    tried. Each waiting session is counted. A call is not sold on the session before a split's
    ex-date; the old call, closed there at the ask, is replaced on the ex-date session's close, on the
    new basis, because the vendor's chain for the session before is on the old basis and a call sold
    there would meet the same split again.
  - After a split the call covers the lot's shares as a fractional number of contracts, and its
    premium and fees follow that number pro rata.
  - An expiry that falls on a non-session ends at the last session before it, and one past the
    window's last session is not reached: the call is marked at the window's end.
  - A lot marked at the window's end pays no exit cost on the shares, as item 26 marks; its open call
    is bought back at the ask with the closing fee. A call with no two-sided quote at a mark is read
    at its last earlier quote in the call's life, else at intrinsic value; both are counted.
  - The assignment fee is the schedule's $5 an assignment. The shares go at the strike and pay item
    26's 0.05%, with no further share-disposal charge.
  - The stress takes the options' fees at 1.5x and every call sold $0.05 under the bid, and any call
    bought back $0.05 over the ask. It reprices the natural's path; it does not re-pick strikes.
  - "Ends below cost" counts an assignment where the strike plus every premium banked is under the
    lot's cost. The time-halves split the lots by their buy session.
  - `decay` is item 27's exit schedule (104% to day 30, breakeven after costs to day 120, 95% of cost
    after) filled as item 27 fills, on the same lots from the session after the buy, with no calls.
  - `plan` records the earlier of the two names' last sessions as the holdout's end; a re-plan keeps
    the recorded end.
- **Data:** ThetaData Options Standard end-of-day chains for SOXL and TQQQ, as daily paths from each
  sale to its expiry, fetched by a research-queue `fetch-chain-paths` row into the backtest store.
  Expiries come from item 29's listing. The replay is `packages/backtest/scripts/share_ladder_item76.py`,
  run as `item76/plan`, `item76/fetch-chains` and `item76/study`. The paths are known from the share
  closes alone: under every strike rule a lot has ended by the first call expiry whose close is at or
  over 104% of its cost (a close that high either assigns the call or lets it expire and sells the
  shares), so `plan` lists each hospital lot's chain of expiries up to that one or the window's end.
  Results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item76/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the passing strike rule becomes a hospital arm in the `ladder` module, paper first,
    at 100-share lots; the lot size is the user's call.
  - **A fail or no verdict:** the module keeps counting the hospital and sells no calls.

### 77. Item 57's weekly index put under the three bars: the bill on its buying power, its tail, and its delta

Declared 2026-11-14, before any of it is computed. **A retest of item 57, said out loud:** the same
trades on the same weekly expiries, judged on the three bars every new study now meets (the
declaration template). Item 57 passed on mean net in bp of the forward notional; that measure cannot
see the capital a short put holds or the shape of its losses, and a short 10-delta put held to expiry
is the textbook tail trade. It runs in paper today as `packages/weeklyput` (item 69).

- **Question:** does item 57's unhedged 10-delta put earn more than the bill on the buying power it
  holds, earn back a bad year within a year, and earn more than its own delta would have?
- **The trades:** item 57's unhedged arm exactly as item 57 built them (`trade_pair` over its chain-path
  store): SPX, SPY, QQQ and IWM, the put nearest 10 delta sold 7 days before each non-monthly weekly
  expiry in item 57's sample, held to expiry, item 46's costs and settlement. Nothing is re-chosen.
- **Measured:** each trade's return on its buying power; per cycle, the equal-weight mean over the
  names present; one cycle one observation (SPX's notional is ten times SPY's, so dollars would read
  SPX alone).
- **Two buying-power models, both judged:**
  - `cash`: cash-secured, the strike x 100 less the premium (an IRA's hold);
  - `margin`: Reg T on a naked put, the larger of a share of the underlying less the put's
    out-of-the-money amount and 10% of the strike, plus the premium; the share is 15% on SPX (a
    broad-based index option) and 20% on SPY, QQQ and IWM. The entry forward stands in for the spot.
- **The three bars** (`cherrypick.backtest.study.checks`), per model, all must hold:
  - **capital:** the cycle's return less the 3-month bill (the curve's last reading before the entry
    session) over the trade's days, mean above zero with a one-sided t of 2 or more;
  - **tail:** the 99th-percentile drawdown over one year of cycles (a stationary bootstrap of the
    cycles in time order, 10,000 draws, seed 77) under one year of mean return, a year being the
    sample's own cycles a year;
  - **delta:** the cycle's return less its entry delta financed on the same buying power (the forward's
    move on the short put's entry delta, plus the bill on the capital), mean above zero with a
    one-sided t of 2 or more.
  - Fewer than 80 cycles (item 46's floor) is no verdict. No Holm step: at a t of 2 on 80 cycles or
    more a passing p is under 0.024, below Holm's strictest bar for two models, so it could never bind.
- **Windows:** item 57's whole sample, read once. It was read by item 57, so the verdict is
  **provisional by declaration**; the cycles after 2026-10-30, item 57's forward read, are the fresh
  evidence and are reported beside it.
- **Reported, never judged:** item 57's hedged arm under both models and the three bars; the mean
  excess over the bill in each half of the sample (split 2021-06-01, item 57's) and on each name; the
  forward cycles; the same-capital rival a short-premium book would pick instead, a put credit spread
  at the same buying power, is a further item if this one fails on the tail.
- **Rival explanations, each with its check:**
  - *The premium is real but the capital earns more in bills:* the capital bar.
  - *The sample lacks the crash that would sink it:* the tail bar reads the sample's own losses only;
    2018, 2020 and 2022 are in it, and the halves are reported.
  - *The return is the index's drift on a long delta:* the delta bar.
  - *The margin model flatters it:* the cash model is judged beside it.
- **Data:** item 57's chain-path store; nothing is fetched. The script is
  `packages/backtest/scripts/index_put_tail_item77.py study`, run as `item77/study`. Results are derived
  from licensed data, so they stay under `~/.cherrypick/data/backtest/results/research/item77/`, and
  this plan records the verdict without figures.
- **Decides:**
  - **A pass under a model:** the weeklyput paper arm keeps running, and its console page reads its
    trades on that model's buying power and the three bars; a size for any later live proposal comes
    from that model's tail bar.
  - **A fail on the tail bar:** the weeklyput arm is a tail-risk trade on this evidence. Whether it keeps
    running in paper is the user's call; the defined-risk version (a put credit spread at the same
    buying power) is the next item, declared before it runs.
  - **A fail on the capital or delta bar only:** the premium does not pay for the capital it holds, or
    is the index's drift; the weeklyput arm is not proposed for live.

### 78. Item 57's weekly index put as a put credit spread, under the three bars

Declared 2026-11-14, before any of it is computed. Item 77's tail-bar fail branch named this as the
next item: the defined-risk version of item 57's put, at the buying power it holds. The licence on the
vendor data ends on 2026-11-16, so this is read once, before then.

- **Question:** does item 57's short put, with a lower put bought against it, earn more than the bill
  on the buying power the spread holds, earn back a bad year within a year, and earn more than its own
  delta would have?
- **The trades:** item 57's names (SPX through its weekly root, SPY, QQQ, IWM) and expiries (every
  non-monthly weekly in item 57's sample, read from item 57's recorded requests), the put nearest 10
  delta sold at the close 7 calendar days before expiry (the next session when that day is not one),
  and a lower put bought at the same close; held to expiry, settled at the expiry close's parity
  forward. The legs come from the study kit's `Chain` (two-sided quotes, Black-76 at r = 0 on the
  chain's parity forward), so a short strike can differ from item 57's in a few cycles; the naked put
  is re-read by this same code beside the spreads, so the comparison is like for like.
- **Two arms, by the long leg:** `long5`, the put nearest 5 delta below the short; `long3`, nearest 3
  delta. No Holm step: at a t of 2 on 80 cycles or more a passing p is under 0.024, below Holm's
  strictest bar for two arms, so it could never bind (item 77's reasoning).
- **Buying power:** the width less the credit, the same in a cash account and under Reg T for a
  defined-risk spread.
- **Measured:** each trade's return on that buying power; per cycle, the equal-weight mean over the
  names present; one cycle one observation.
- **Costs:** the suite's slippage on both legs, the opening fee for two legs with one sold (the index
  exchange fee on SPX), and item 46's settlement: an in-the-money index leg pays the settlement fee, an
  in-the-money fund leg an assignment round trip on 100 shares (an upper bound when both legs finish in
  the money).
- **The three bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per arm, all must hold:
  - **capital:** the cycle's return less the 3-month bill (the curve's last reading before the entry)
    over the trade's days, mean above zero with a one-sided t of 2 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the cycles (10,000
    draws, seed 78, a year being the sample's own cycles a year) under one year of mean return;
  - **delta:** the cycle's return less its entry delta (both legs) financed on the same buying power,
    mean above zero with a one-sided t of 2 or more.
  - Fewer than 80 cycles is no verdict.
- **Windows:** item 57's whole sample through 2026-10-16, one run with no split. Items 57 and 77 read
  the short leg on it, so the verdict is **provisional by declaration**; the cycles expiring after
  2026-10-30 (item 57's forward read, fetched by its forward retest) are the fresh evidence and are
  reported beside it.
- **Reported, never judged:** the naked short put by this code on item 77's Reg T model under the same
  bars; each arm's mean excess over the bill in each half (split 2021-06-01) and on each name; the
  forward cycles; each arm's skips by reason and its mean buying power a trade.
- **Rival explanations, each with its check:**
  - *The long put costs more than the tail it removes:* the capital bar, with the naked put beside it.
  - *The sample lacks the crash the long put is for:* the tail bar reads the sample's own losses only;
    2018, 2020 and 2022 are in it, and the halves are reported.
  - *The return is the index's drift on a long delta:* the delta bar, on the spread's own smaller delta.
  - *A width too narrow to sell anything:* a cycle whose spread takes no credit is a skip, counted.
- **Data:** item 57's chain-path store; nothing is fetched (item 57's paths hold every session's whole
  chain). `packages/backtest/scripts/index_put_spread_item78.py plan|study`, queued as `item78/plan` and
  `item78/study` after item 57's forward fetch. The study reads the store only through `Inputs` and
  records its fingerprint. Results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item78/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass on an arm:** the defined-risk put earns its capital and its tail on this evidence; a
    weeklyput spread arm in paper is the proposal, the user's call, and the paper record is its only
    later evidence once the vendor data is gone.
  - **A fail on every arm:** short index puts at 7 days are closed for the suite in both forms; the
    weeklyput arm stays a paper record of a tail-risk trade.

### 79. Item 64's bullish structures on the three bars, against the delta financed on the same capital

Declared 2026-11-14, before any of it is computed. **A retest of item 64, said out loud:** item 64
judged its four structures against the same delta held in shares, and shares are no longer the
suite's control (the capital-efficiency baseline is the delta financed on the same capital). The
licence on the vendor data ends on 2026-11-16, so this is read once, before then.

- **Question:** does any of item 64's four defined-risk bullish structures earn more than the bill on
  the capital the broker holds, earn back a bad year within a year, and earn more than its own entry
  delta financed on that capital?
- **The trades:** item 64's exactly, built by item 64's own `trades` over its stored chain paths (the
  call backspread A, the spreads with a back-month long call B, the 1-3-2 put broken-wing butterfly C,
  and the 1-3-2 calendarized D, on its ten slow large caps), entries planned from 2016-01-01 through
  2026-10-31, the last whose cycle has closed in the store. Nothing is re-chosen.
- **Measured:** each trade's net over its capital (item 64's: the debit, or the broker's held maximum
  loss); per front expiry, the equal-weight mean over the names that entered; one cycle one
  observation.
- **The three bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per structure, all must
  hold:
  - **capital:** the cycle's return less the 3-month bill over its days held, mean above zero with a
    one-sided t of 2.3 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the cycles (10,000
    draws, seed 79, a year being the sample's own cycles a year) under one year of mean return;
  - **delta:** the cycle's return less its entry delta financed on the same capital (item 64's shares
    term, the delta times the forward's change, plus the bill on the capital), mean above zero with a
    one-sided t of 2.3 or more.
  - The t of 2.3 keeps a Holm step across the four structures from binding (at 100 cycles a passing p
    is under 0.0125). Fewer than 100 cycles is no verdict (the tail bar's own floor), and so is item
    64's data rule: more than 5% of a structure's entries without an exit mark.
- **Windows:** one run, judged whole. A split at item 64's boundary would leave the part before it
  (about 70 cycles) under the tail bar's floor, so the rest would never be read. Item 64 read the
  cycles before 2022-01-01, so the verdict is **provisional by declaration**; the cycles from then
  on (item 64's holdout, never read) are reported apart as the fresh evidence.
- **Reported, never judged:** per structure, the mean return over the bill and over the financed
  delta on the cycles item 64 read and on the fresh ones; each structure's skips and its share of
  entries without an exit mark. Item 64's D less C test is not repeated: it rests on two structures
  that had no verdict.
- **Rival explanations, each with its check:**
  - *The capital earns more in bills:* the capital bar.
  - *The return is the stocks' drift on a long delta:* the delta bar, on the financed delta.
  - *A crash the sample lacks:* the tail bar reads the sample's own losses only; 2018, 2020 and 2022
    are in it.
  - *Missing exit marks hide the losers:* item 64's 5% data rule.
- **Data:** item 64's chain-path store; nothing is fetched (its paths run to the 2026-12 expiry).
  `packages/backtest/scripts/bullish_structures_bars_item79.py study`, queued as `item79/study`.
  Results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item79/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass on a structure:** it goes to manage's IRA ideas as a defined-risk way to hold delta, the
    fresh cycles its evidence and the paper record its only later one.
  - **A fail on every structure:** none of the four is an IRA idea; item 64's no-verdict structures
    stay unjudged for want of exit marks if the data rule binds.

### 80. Market Profile: an open outside the prior day's value area, held through the first hour, and the rest of the day's range

Declared 2026-11-14, before any of it is computed. The first of the Market Profile studies (the
research note of 2026-11-14 and `cherrypick.core.marketprofile`, which until now draws charts only).
`cherrypick hypotheses --similar` names no look-alike: the opening-range study
([openingrange.md](openingrange.md)) and the range-features study ([range-features.md](range-features.md),
closed, found nothing) are its baselines, not its question.

- **Question:** when SPX opens outside the prior session's value area and stays outside it through
  the initial balance (the first hour), is the rest of the day's range larger than recent ranges, the
  first hour's own range and the size of the gap already say?
- **This is a forecast, not a trade.** A pass says the profile carries information about the range a
  short-premium book is exposed to; it trades nothing. So the three bars do not apply, and the rule is
  a forecast rule (`FORECAST_RULE` in the script, below). Any use of it (a MEIC paper arm that skips or
  narrows its entries on such days) is a later item, declared on the three bars before it runs.
- **Mechanism:** an auction that opens away from the price yesterday accepted, and is not pulled back
  to it in the first hour, has found new buyers or sellers who keep moving price; one pulled back is
  rotating. The practitioner reading (Dalton) has no published test behind it.
- **Data:** SPX one-minute prices in the licensed store (`SPX-60s.db`, `gex_spot_history`), every full
  regular session (at least 380 of the 389 stamps, 09:31 to 15:59 ET) from 2022-05-16 through
  2026-11-13, read once and pinned by its fingerprint (sessions, stamps, a hash of the counts, never a
  price). Nothing is fetched. The item 33 FOMC calendar (public, `~/.cherrypick/data/public/item33/`)
  is read for a reported cut only.
- **The profile:** `core.marketprofile.build_profile`, each stamp a one-minute bar from the previous
  stamp's price to its own; 2.5-point rows, 30-minute periods from 09:30, the CBOT 70% value area,
  as the console draws it. The prior value area is the band from VAL to the top of VAH's row.
- **The days:** session t with a prior full session no more than four calendar days earlier and
  22 full sessions before it. The open is t's first stamp; the initial balance is every stamp before
  10:30. Each day is one of three:
  - `inside`: the open inside the prior value area;
  - `held_outside`: the open above it and every initial-balance stamp above it, or the open below it
    and every one below;
  - `returned`: the open outside it and the initial balance back inside it.
- **Outcome:** the log of the rest of the day's range, (high − low of the stamps from 10:30 through the
  close) ÷ the prior close. The first hour is outside it, so it cannot inflate its own outcome.
- **The model:** least squares of the outcome on the controls and the two day indicators, `inside` the
  base. Controls, all known at 10:30: the log of the prior session's range ÷ its close, the logs of the
  mean of that ratio over the prior 5 and 22 sessions (the HAR baseline, range-features' form), the log
  of the initial balance's range ÷ the prior close, and the gap, |open − prior close| ÷ the prior close.
  The statistic is the `held_outside` coefficient: the excess log range of a held-outside day over an
  inside day with the same history, first hour and gap.
- **Windows:** one run, cut at **2025-07-01** (the backtest's design and holdout boundary). The design
  part fits the model; the holdout part is read only after a design pass.
- **The rule (`FORECAST_RULE`):**
  - **Design:** the coefficient at least 0.05 (5% of the range: smaller is real but useless for strike
    placement), with a t of 2 or more one-sided, its standard error from a stationary block bootstrap of
    the design days (mean block 10 sessions, 10,000 draws, seed 80); positive when refitted in each
    design half (split 2023-12-01). Fewer than 40 `held_outside` days in the design is no verdict.
  - **Holdout:** with the design's control coefficients frozen, the mean residual of the holdout's
    `held_outside` days above its `inside` days. Fewer than 15 holdout `held_outside` days makes a pass
    provisional.
- **Minimum detectable effect:** at a residual spread near 0.38 log points (assumed, typical of daily
  range models; the run reports the measured one through `robustness.planned_mde`), and some 100
  held-outside days against 450 inside, the design detects about 0.08 log points at the t bar. A fail
  or no verdict reads "no effect larger than about that", not "no effect".
- **Reported, never judged:** the coefficient with 1.25- and 5-point rows; with the first half-hour
  (to 10:00) as the initial balance; with the outcome from 12:30 (MEIC's entry time) instead of 10:30;
  without FOMC decision days; above and below value separately; the `returned` coefficient (the 80% rule's
  setting, a later item); each class's day count by year.
- **Rival explanations, each with its check:**
  - *It is the gap:* the gap is a control.
  - *It is a busy first hour:* the initial balance's range is a control.
  - *It is volatility clustering:* the three HAR terms.
  - *It is event days:* reported without FOMC days.
  - *It is one regime:* both design halves must agree.
  - *It is the row size:* 1.25 and 5 points reported; the 2.5 rows are fixed here.
  - *The history was already read for the open:* the opening-range study read only the recorder's 2026
    sessions; the 2022-2025 store has never been read for a value-area or opening question.
- **Declared limits:** no name split (one symbol) and no costs (no trade). A session the store holds
  short is dropped and counted. The store's first stamp is 09:31, so the open is that minute's price.
- **Data and results:** the script is `packages/backtest/scripts/open_vs_prior_value_item80.py study`,
  run as `item80/study`. Results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item80/`, and this plan records the verdict without
  figures. The licence ends 2026-11-16, so it runs before then and its result is kept and purged under
  the licence-end rule.
- **Decides:**
  - **A pass:** the profile's value area is information about the range the short-premium modules sell
    against. Next is a MEIC paper-arm item, declared on the three bars, that changes its entries on
    held-outside days; the profile still gates nothing until that passes.
  - **A fail or no verdict:** the prior value area adds nothing to the range forecasts the suite already
    has; the profile stays a chart, and the next Market Profile item (the first-hour width, or the 80%
    rule) is declared on its own.

### 81. Market Profile: the first hour's width against its recent median, and the rest of the day

Declared 2026-11-14, before any of it is computed, and before item 80 has run. The second Market Profile
study, on the same store and history as item 80, and independent of it: item 80 asks about where the
day opens against yesterday's value; this asks about the first hour's own width. Item 80 holds the
first hour's range as a control in absolute terms; here the feature is that range against its own
recent median, and the profile's claim is about extension, not size.

- **Question, two declared tests of one feature:**
  - `persistence`: is a first hour wider than its recent median followed by a wider rest of the day,
    beyond the HAR terms and the gap? Intraday volatility persists, so the expected sign is positive;
    the test is whether it is large enough to matter.
  - `extension`: is a **narrow** first hour followed more often by trade beyond it? The Market Profile
    reading (Dalton): a wide initial balance tends to contain the day, a narrow one invites a breakout.
    The expected sign is negative.
- **This is a forecast, not a trade** (as item 80): the three bars do not apply, and the rule is
  `FORECAST_RULE` in the script. Any use is a later item, on the three bars.
- **Data:** SPX one-minute prices in the licensed store (`SPX-60s.db`, `gex_spot_history`), every full
  regular session (at least 380 of the 389 stamps) from 2022-05-16 through 2026-11-13, read once and
  pinned by its fingerprint. Nothing is fetched. The item 33 FOMC calendar is read for a reported cut.
- **The feature:** `w`, the log of the first hour's range (every stamp before 10:30) ÷ the prior close,
  over the median of the same ratio across the prior 20 sessions.
- **Outcomes:**
  - `persistence`: the log of the range from 10:30 through the close ÷ the prior close (item 80's).
  - `extension`: 1 when a stamp from 10:30 on trades at least 2.5 points (one profile row) above the
    first hour's high or below its low, else 0.
- **The model:** least squares of each outcome on the controls and `w`. Controls, all known at 10:30:
  the log of the prior session's range ÷ its close and the logs of its 5- and 22-session means (HAR),
  and the gap, |open − prior close| ÷ the prior close. The extension model is a linear probability
  model; its coefficient reads as the change in the chance of an extension per unit of `w`.
- **Days:** session t with a prior full session no more than four calendar days earlier, 22 full
  sessions before it and 20 first hours. A short session or a gap restarts both histories.
- **Windows:** one run, cut at **2025-07-01**; the holdout is read only after a design pass.
- **The rule (`FORECAST_RULE`), each test on its own:**
  - **Design:** the coefficient on `w` with the declared sign, at least 0.10 for `persistence` (a first
    hour twice its median, `w` near 0.69, then means about 7% more range) and at least 0.05 in size for
    `extension`; a one-sided t of 2.3 or more in the declared direction, its standard error from a
    stationary block bootstrap of the design days (mean block 10 sessions, 10,000 draws, seed 81); the
    declared sign when refitted in each design half (split 2023-12-01). A t of 2.3 keeps Holm across the
    two tests from binding. Fewer than 200 design days is no verdict.
  - **Holdout:** the coefficient refitted on the holdout alone has the declared sign. Fewer than 60
    holdout days makes a pass provisional.
- **Minimum detectable effect:** both tests read every day (about 750 in the design), so the floor is
  set by the spread of `w`, near 0.4 log points. At a residual spread near 0.38 the persistence test
  detects about 0.07 at the t bar, under its 0.10 floor; the extension test, with a binary outcome's
  spread near 0.5, detects about 0.09. The run reports the measured ones.
- **Reported, never judged:** both coefficients with the first half-hour as the first period (to
  10:00); with the outcome from 12:30 (MEIC's entry time); without FOMC decision days; the extension
  coefficient at thresholds of 0 and 5 points; the design days by quartile of `w`, each with its mean
  outcome and extension rate.
- **Rival explanations, each with its check:**
  - *It is volatility clustering across days:* the three HAR terms.
  - *It is the gap:* the gap is a control.
  - *It is event days:* reported without FOMC days.
  - *It is one regime:* both design halves must agree.
  - *The extension threshold:* fixed at one row here; 0 and 5 points reported.
  - *Mechanical extension:* the first hour is outside both outcomes' windows; a wide first hour can only
    make extension harder, which is the claim's own direction, so the test is the size, not the sign.
- **Declared limits:** no name split (one symbol), no costs (no trade). Sessions the store holds short
  are dropped and counted.
- **Data and results:** `packages/backtest/scripts/first_hour_width_item81.py study`, run as
  `item81/study`. Results stay under `~/.cherrypick/data/backtest/results/research/item81/`, and this
  plan records the verdict without figures. It runs before the vendor licence ends on 2026-11-16.
- **Decides:**
  - **`persistence` passes:** the first hour's width relative to its median is a range forecast at
    10:30; a MEIC paper-arm item may size or skip entries on it, declared on the three bars.
  - **`extension` passes:** the profile's reading holds on SPX; a narrow first hour flags a breakout
    day for the short-premium modules, again only through a later paper-arm item.
  - **Both fail or no verdict:** the first hour's width adds nothing beyond what the suite already
    reads, and the profile's initial balance stays a chart line.

### 82. MEIC's live rule skipping days whose first hour is wide against its recent median

Declared 2026-11-14, before any of it is computed: item 81's next step. Item 81 found that a first hour
wide against its own recent median forecasts a wider rest of the day. MEIC's live arm sells a condor
after 14:00 against that range, so the question is whether it should stand aside on such days.
`cherrypick hypotheses --similar` names item 33 (the same arm skipping FOMC days, failed) as the
nearest look-alike: same arm and shape, a different day rule.

- **Question:** on days whose first hour is half again as wide as its 20-session median, does MEIC's
  live arm earn less than on other days, by enough that skipping them raises what it earns, and does
  the arm with those days skipped clear the three bars?
- **The trades:** `live-1400` (item 23's reference arm: the registry's `pm-200` entering once a day,
  14:00-14:30, gates and all, the rule MEIC trades live), as replayed in two stored runs of **one
  spec** of the arm: `20261028-065012-0174bd` (design window) and `20261028-173006-c9b430` (holdout
  window). Nothing is replayed and no holdout is spent; together they are one run over
  2022-05-16..2026-10-12. The script refuses if the two runs do not share one spec. Each trade day's
  net is the run's `session_results` (paper's arithmetic, costs in); its buying power is each
  condor's wider wing less its credit, times its multiplier and quantity, from the run's own ledger.
  A later design-only run of a newer spec exists; it has no holdout run, so it is not read.
- **The day rule:** skip when `w` ≥ ln 1.5, `w` being item 81's feature (the log of the first hour's
  range over the prior close, against its median across the prior 20 sessions), known at 10:30 from
  SPX's one-minute prices in the licensed store. A day with no `w` (too little history) is in neither
  arm and is counted.
- **Windows:** one run cut at **2025-07-01**; each later part read only after the part before it passed.
- **The rule, two literals in the script:**
  - **`GATE_RULE`, the paired question:** in the design, at least 40 skipped trade days (fewer is no
    verdict); the skipped days' mean net **below zero** (skipping must give up a loss, not merely a
    smaller gain) and below the kept days' mean, with a one-sided permutation p under 0.05 (the skip
    label redrawn at random over the design's trade days, the same count, 10,000 draws, seed 82); the
    kept-minus-skipped gap positive in each design half (split 2023-12-01). Then the holdout: the gap
    positive; fewer than 15 skipped holdout days makes a pass provisional.
  - **`RULE`, the three bars on the gated arm `skip_wide`** (`cherrypick.backtest.study.rule`): capital
    (net less the 3-month bill on its buying power over one day, one-sided t ≥ 2), tail (the
    99th-percentile one-year drawdown, a stationary bootstrap of its trades, 10,000 draws, seed 82, a year
    being the sample's own trades a year, under a year of mean net), delta not applicable (a condor is
    neutral); fewer than 200 design trades is no verdict, fewer than 60 in the holdout part likewise.
  - **A pass needs both.** A gate pass with a bar fail says skipping helps an arm that does not clear the
    bars on its own; recorded as such, not a pass.
- **Provisional by declaration:** MEIC's history has not unlocked (its 60-second validation); every
  MEIC study on the store is provisional until it does, as item 33 was.
- **Minimum detectable effect:** with about one design trade day in six or seven skipped (some 100 of the
  design's trade days) and a session net spread of a few times its mean, the permutation test detects a
  gap of roughly half a session's spread; the run reports the measured figure beside the verdict.
- **Reported, never judged:** the ungated arm on the three bars (`control_bars`); the gap at the
  neighbouring thresholds ln 1.25 and ln 2.
- **Rival explanations, each with its check:**
  - *Wide first hours are event days:* item 33 (FOMC) already failed as a skip rule on this arm; an
    event-only effect would show as a gap that item 33's days carry. Reported through the neighbours, not
    a separate test, since the calendar does not reach the whole history.
  - *Skipping wins by shrinking a losing arm:* the zero check (skipped days must lose) and the three bars
    on the gated arm.
  - *One regime:* both design halves.
  - *The threshold:* fixed at ln 1.5 here; its neighbours reported.
- **Declared limits:** one symbol, so no name split; MEIC's replay is the 60-second store; a day the run
  holds no ledger for is dropped and counted.
- **Data and results:** `packages/backtest/scripts/meic_wide_first_hour_item82.py study`, run as
  `item82/study`. Results stay under `~/.cherrypick/data/backtest/results/research/item82/`, and this
  plan records the verdict without figures. It runs before the vendor licence ends on 2026-11-16.
- **Decides:**
  - **A pass (gate and bars):** propose a MEIC paper arm `skip-wide-hour` beside control, differing only
    in this day rule, with a `forward` block declared before it trades; nothing live changes.
  - **A gate pass, a bar fail:** skipping helps, but the arm does not clear the bars either way; no arm
    is proposed, and the bar fail is the finding.
  - **A gate fail or no verdict:** the range forecast is real (item 81) but does not move what MEIC's
    live arm earns; MEIC keeps entering on wide days.

### 83. A 3-minute EMA 9 crossing the session VWAP, bought as a 0DTE SPX option

Declared 2026-11-14, before any of it is computed. The rule comes from a published video in which a day
trader's rule is rebuilt and backtested on futures; their own longer run of the tuned version lost. It
is tested here as the trader trades it, buying 0DTE options, on the licensed store's SPX minutes and
quotes. This item opens the register's **`indicator-rule`** setup: a study where chart indicators decide
both the entry and the exit, so later ones are found with `hypotheses --similar '{"setup":
"indicator-rule"}'`. Earlier indicator studies sit under their own setups (item 5's EMA trend, item 20's
moving-average trend). `--similar` on a directional 0DTE rule names items 4, 8 and 62, all failed: other
intraday direction signals, none of them this rule.

- **Question:** does buying the 0DTE SPX option on the side an EMA 9 crosses the session VWAP, and
  selling it when a bar closes back across the EMA, earn after costs on the three bars, and does it beat
  the same trades entered at random?
- **The rule as stated:** 3-minute bars, regular hours only. EMA 9 on the close; VWAP anchored to the
  session, OHLC4 as its source. EMA crossing below the VWAP buys puts, above buys calls. Exit when a
  candle closes back across the EMA, or at a 25-30% loss if the cross was false.
- **The replay (`SPEC` in the script):**
  - **Data:** `SPX-60s.db`, every full session (at least 380 of 389 stamps) from 2022-05-16 through
    2026-11-13: the index each minute (`gex_spot_history`) and the 0DTE chain's bid, ask and delta each
    minute (`gex_quotes`). Nothing is fetched.
  - **Bars:** each 3-minute bar from 09:30 is built from the stamps inside it (a stamp at minute m closes
    the minute before it); its close is known at its last stamp.
  - **Indicators:** EMA 9 of the bar closes, carried across consecutive full sessions and restarted after
    a short session or a gap of more than four days. The VWAP is the running mean of each bar's OHLC4 from
    the open. **Deviation, declared:** the index has no volume, so every bar weighs the same (a TWAP of
    OHLC4); the two differ most in the first half hour.
  - **Entry:** a bar whose EMA closes across the VWAP after a bar on the other side or touching it, both
    bars in the same session. The fill is the **next quoted stamp** after the bar's close, never the
    bar's own: the 0DTE call (up) or put (down) whose |delta| is nearest 0.50, bought at mid plus the
    suite's slippage, with the open fee schedule for one SPX leg. One position at a time; a cross while
    one is held is skipped and counted.
  - **Exit, the first of:** a bar closing back across the EMA (a call's under it, a put's over it),
    filled at the next quoted stamp; the option's mid at or under 70% of its entry mid (the 30% stop),
    filled at that stamp; 15:55. Sold at mid less slippage, with the close fee schedule. A strike unquoted
    through the close settles at the last stamp's index, the settlement fee when in the money (counted).
- **Arms, by the window a signal bar may close in:** `allday` (by 15:30; the rule names no window, so
  the half hour before the last exit is the one choice made for it) and `first60` (by 10:30, where the
  rebuild found the rule's best trades). The rebuild's ADX filter and ATR stop and target were tuned on
  its own sample and are not tested.
- **Windows:** one run, cut at **2025-01-01** (design before, holdout from). The holdout part is read
  only after a design pass.
- **The rule, two literals in the script:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on **one row per session that traded**:
    the session's nets summed, its buying power the largest debit held (one position at a time), one
    day, the 3-month bill. Capital: one-sided t ≥ 2.3. Tail: the 99th-percentile year's drawdown under a
    year of mean net (10,000 draws, seed 83, a year being the sample's own sessions a year). Delta **not
    applicable**: the signal picks each trade's direction, so the financed-delta rival is the same signal
    in the index, reported as the points version below, and the rival that matters is the control.
    Fewer than 200 design sessions is no verdict, fewer than 60 in the holdout likewise.
  - **`CONTROL_RULE`, against chance:** each traded session's net less the mean of 20 placebo days
    (seed 83). A placebo replays every trade of that session with the same side and minutes held,
    entered at a random stamp of the arm's window early enough to hold them by 15:55, with the same strike
    rule, stop and costs. Design: the mean difference above zero at one-sided t ≥ 2.3 and above zero in
    each design half (split 2023-09-01); then, after a design pass, the holdout mean above zero.
  - **A pass needs both.** t 2.3 keeps Holm across the two arms from binding (one-sided 0.05 needs 2.24
    at most).
- **Minimum detectable effect:** the signal fires on most sessions in `allday` (several hundred design
  sessions) and on fewer in `first60`. With a session net's spread a few times a typical debit, the
  capital bar detects a mean near a tenth of that spread; the run reports the measured figures.
- **Reported, never judged:** per arm and part, the trade count, win rate, mean net, costs and debit,
  minutes held, exits by reason, calls against puts; the stop at 25% and with no stop; every year; the
  **points version** (the index's move from entry to exit in the signal's direction, gross and less a
  declared half point a round trip, a futures trader's cost); signals skipped by reason.
- **Rival explanations, each with its check:**
  - *It is the direction of a trending sample:* calls and puts reported apart; every year reported; the
    control holds side and holding time.
  - *It is any entry with a stop:* the control keeps the stop and the minutes, only the entry is random.
  - *It is the option's convexity, not the signal:* the points version reported beside the option net.
  - *It is tuning:* nothing is tuned; the stated rule, its one window cut, and the 30% stop.
  - *It is the stamp, not the bar:* bars are built from one-minute stamps, not traded prices; the high and
    low of a bar are those of its stamps, which only OHLC4 reads.
- **Declared limits:** one symbol, so no name split; the VWAP is a TWAP (above); fills at mid plus the
  suite's slippage (the core model, as every 0DTE SPX study), not a measured fill; the stop fills at the
  stamp that breaches it.
- **Data and results:** `packages/backtest/scripts/ema_vwap_cross_item83.py study`, run as
  `item83/study`. Results stay under `~/.cherrypick/data/backtest/results/research/item83/`, and this
  plan records the verdict without figures. It runs before the vendor licence ends on 2026-11-16.
- **Decides:**
  - **An arm passes:** propose a paper-only arm on the forward bars the Market Profile recorder already
    keeps (SPY and /ES, with volume, so a true VWAP), with a `forward` block declared before it trades.
    Nothing live.
  - **Either rule fails or no verdict:** the cross does not earn as an option trade after costs, or does
    no better than entering at random; the rule is closed, and the record stays under `indicator-rule`
    for the next indicator rule to be checked against.

### 84. Item 73's MEIC 14:00 stacks on the three bars: the bill on their buying power and their tail

Declared 2026-11-14, before any of it is computed. **A retest of item 73, said out loud:** item 73
judged each extra condor's session net and the larger arm's net over its own drawdown; it never
charged the arms for the buying power they hold or judged their tail against a year of their mean.
Its `n3` arm starts in paper on 2026-11-16. The vendor licence ends that evening, so this is read
once, before then.

- **Question:** does live's rule at one condor a session (`n1`), and at two and three (`n2`, `n3`),
  earn more than the bill on the buying power its condors hold, and earn back a bad year within a
  year?
- **The trades:** item 73's exactly, read from its stored design run (2022-05-16 to 2025-06-30, the
  run its result file names), never replayed again.
- **Measured:** each session's net over the buying power its condors held that session (each condor's
  width less its credit, times 100 and its quantity, summed: item 73's `session_bp`); one session in
  which the arm entered is one observation, and a session with no condor holds no capital and is not
  one.
- **The bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per arm, both must hold:
  - **capital:** the session's return less the 3-month bill on its buying power for one day, mean
    above zero with a one-sided t of 2.3 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the sessions (10,000
    draws, seed 84, a year being the sample's own sessions a year) under one year of mean return.
  - **delta:** not applicable. A condor is entered near delta-neutral, so financing its entry delta is
    the bill alone, which the capital bar already charges.
  - The t of 2.3 keeps a Holm step across the three arms from binding (at 100 sessions a passing p is
    under 0.0167). Fewer than 100 sessions is no verdict.
- **Windows:** item 73's design run, judged whole. Item 73 read it, so the verdict is **provisional
  by declaration**, and MEIC's history never unlocked, so it is provisional on that count too.
- **Reported, never judged:** each arm's sessions entered and its median and largest session buying
  power.
- **Rival explanations, each with its check:**
  - *The premium does not pay for the buying power:* the capital bar.
  - *Stacked condors share one bad afternoon:* the tail bar, on whole sessions, so condors that win
    and lose together are resampled together.
- **Data:** item 73's stored run and its per-session ledgers; nothing is fetched or replayed.
  `packages/backtest/scripts/meic_stack_bars_item84.py study`, queued as `item84/study`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item84/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **`n3` passes:** the `n3` paper arm runs on as declared, its forward check (item 73's) the only
    later evidence.
  - **`n3` fails and `n1` passes:** the extra condors do not earn their capital or their tail; the
    `n3` paper arm is the user's call to stop.
  - **`n1` fails:** live's own rule does not earn the bill on its buying power or fails its tail, on
    unvalidated history; a finding for the user, and nothing changes live by itself.

### 85. Item 75's two passing arms on the three bars: the bill on their capital, their tail and their delta

Declared 2026-11-14, before any of it is computed. **A retest of item 75, said out loud:** item 75
judged each arm's mean net per session; it never charged an arm for the capital it holds, judged its
tail against a year of its mean, or asked whether it earns more than its own delta. Its two passing
arms start in paper on 2026-11-16. The vendor licence ends that evening, so this is read once,
before then.

- **Question:** do the 13:45 iron condor and the 10:30 long put each earn more than the bill on the
  capital they hold, earn back a bad year within a year, and earn more than their own entry delta
  financed on that capital?
- **The trades:** item 75's exactly, read from its stored result (every trade with its legs, quantity,
  entry price and net at item 75's verdict fill), never replayed again. Every one is 0DTE SPX, held to
  the settlement, one a session.
- **Measured:** each trade's net over its capital, the structure's maximum loss at its entry price
  (the condor's width less its credit, the long put's debit, times 100 and the quantity); one session
  one observation.
- **The three bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per arm, all must hold:
  - **capital:** the return less the 3-month bill on the capital over the days held, mean above zero
    with a one-sided t of 2 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the sessions (10,000
    draws, seed 85, a year being the sample's own sessions a year) under one year of mean return;
  - **delta:** the return less the structure's entry delta financed on the same capital: each leg's
    delta at the entry minute from `SPX-60s.db` (the store item 75 replayed), times SPX's move from
    the entry minute to the session's last stored spot, plus the bill on the capital; mean above zero
    with a one-sided t of 2 or more. For the long put this asks whether it earns more than being
    short its delta; for the condor, whose entry delta is small, it is close to the capital bar.
  - No Holm step: at a t of 2 on 100 sessions or more a passing p is under 0.024, below Holm's
    strictest bar for two arms. Fewer than 100 sessions is no verdict.
- **Windows:** every session item 75 read, judged whole. Item 75 read it, so the verdict is
  **provisional by declaration**.
- **Coverage:** a trade whose entry delta or spots the store lacks is skipped and counted. Checked
  before this declaration, reading presence only: every trade of both arms has them.
- **Reported, never judged:** each arm's trades, trades judged, skips, mean capital and mean entry
  delta.
- **Rival explanations, each with its check:**
  - *The capital earns more in bills:* the capital bar.
  - *The long put is a short-delta bet that won because the index fell:* the delta bar.
  - *A crash the sample lacks, or a run of losing afternoons:* the tail bar on the sample's sessions.
- **Data:** item 75's stored result and `SPX-60s.db`; nothing is fetched or replayed.
  `packages/backtest/scripts/ensemble_bars_item85.py study`, queued as `item85/study`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item85/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **An arm passes:** its paper arm runs on, judged by item 75's forward check on paper alone.
  - **An arm fails:** it earns its mean net without earning its capital, its tail or beyond its delta;
    its paper arm is the user's call to stop, and it is not proposed for live.

### 86. An at-the-money calendar across an earnings report, held until the stock returns to its strike

Declared 2026-11-14, before any of its paths are fetched. The rule comes from a trader interviewed on
a published video: on names whose past reports moved little and came back quickly, buy a calendar at
the money in the session before the report, front two to four weeks out and back three to four months
out, and close it when the stock trades back through the strike, within about ten sessions, with a 25%
stop on the spread. The front leg takes the fall in implied volatility after the report; the back
month holds its value. Item 87 tests the same calendar with a directional lean.
`hypotheses --similar` names items 1, 31, 47, 52, 66 and 67, all failed: single-name report premium
has been close to fair at mid. This differs in its back month (three to four months, not the next
monthly), its exit (a return to the strike over up to ten sessions, not the reaction close) and its
name filter. The retired `atm_calendar` and `double_calendar` paper books lost, but held a back month
21 days past a weekly front and exited on time.

- **Question:** does the calendar earn after costs, more than the same calendar on the same name four
  weeks from any report, and does the trader's quiet-name filter improve it?
- **Names:** 35, frozen in the script. Per sector, the five with the most options dollar volume in
  technicals' liquidity verdict of 2026-11-13, among item 31's names with at least 20 events and an
  options reading. Technology: NVDA, AAPL, AMD, MSFT, AVGO. Communication: GOOGL, TTWO, NFLX, APP,
  DIS (GOOG left out for GOOGL, one report; META has 16 events, its FB years not carried). Consumer
  discretionary: AMZN, TSLA, BABA, MCD, HD. Financials: COIN, JPM, V, BAC, C. Healthcare: UNH, JNJ,
  MRNA, MRK, PFE. Energy: CVX, VLO, XOM, CCJ, OXY. Consumer staples: WMT, KO, PEP, PG, TGT. **Declared
  limit:** chosen by today's liquidity (hindsight, B11, as item 31).
- **Events:** item 31's list on those names (stated-timing Dolt `earnings_calendar` rows,
  2020-01-22..2026-07-14), with its entry and reaction sessions: 878 reports.
- **The trade (`SPEC`):**
  - **Expiries:** the front is the weekly expiry nearest 21 days after entry, 14 to 28 days out, with
    at least 7 sessions after the reaction. The back is the standard monthly nearest 105 days out, 84 to
    126 days (monthlies can sit 35 days apart).
  - **Strike:** the listed strike nearest the entry session's close, quoted two-sided in both
    expiries. A call calendar; the put calendar is reported.
  - **Entry:** the entry session's end-of-day mids, plus the suite's slippage on both legs and the open
    fee schedule. **Declared departure:** the trader enters about two hours before the close; the store
    holds end-of-day quotes.
  - **Exit, the first of:** a session from the reaction session on whose daily range (Dolt `ohlcv`)
    holds the strike, at that session's end-of-day mids, the nearest the data comes to his
    good-till-cancelled order; the spread's mid at or under 75% of its entry mid; the last session,
    10 sessions after the reaction or 2 before the front expires, whichever is first. Sold at mids less
    slippage, with the close fee schedule. An exit due on a session with a leg unquoted waits for the
    next quoted session; with none by the last session the trade is dropped and counted.
  - **Not modelled:** his leg-out (closing the front and keeping the back for months). Both legs close
    together.
- **The paths:** each trade reads its front and back from entry through its last session (3,508
  paths for the events and their controls, newest first), fetched as `fetch-chain-paths`.
- **Arms (Holm across them, which t 2.3 keeps from binding):**
  - `all`: every report.
  - `quiet`: the trader's filter. Of the name's last 8 earlier stated-timing reports, at least 6
    `returned`: a close in the 10 sessions after the reaction sat inside the range of the 10 sessions
    ending at the entry session (the trader's "back where you would expect it within five to 10 trading
    days"). A report with fewer than 8 earlier ones is in neither `quiet` nor `unselected`, so `quiet`
    starts about two years into the calendar.
- **The control:** item 31's `control_for` (the same weekday four weeks earlier, else later, else five
  weeks earlier, with no report from three sessions before it through its week), the same calendar
  rule on its dates, kept only when no report falls between its entry and its last session.
- **Windows:** one run, cut at **2024-07-01**; the holdout is read only after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`), one row per trade: the net less the
    3-month bill on what was paid, one-sided t ≥ 2.3; the tail at 10,000 draws, seed 86, a year being the
    sample's own trades a year; delta not applicable (an at-the-money calendar is near neutral). Fewer
    than 100 design trades is no verdict, fewer than 40 in the holdout likewise.
  - **`EVENT_RULE`,** on return per dollar paid: the trade less its control, clustered by entry
    session, t ≥ 2.3; the mean positive in each design half (split 2022-07-01), at the stress (fees 1.5×,
    slippage a quarter of the spread) and without the best five trades; for `quiet`, its design mean
    above the unselected reports'. Holdout, after a design pass: the mean and the paired difference both
    positive.
- **Minimum detectable effect:** with some 600 `all` design trades and a return spread near the debit
  itself, the paired test detects a mean of a few percent of the debit; `quiet` has far fewer trades.
  The run reports the measured ones.
- **Reported, never judged:** the put calendar; no stop; the exit at the reaction close (item 52's);
  holding to the last session with no strike exit; each sector; each year; the design by tercile of
  the entry front/back IV ratio (item 54's ordering); `quiet` under the first declaration's reading
  (below), selected and unselected; skips by reason.
- **Clarified 2026-11-14, before any trade outcome was read:** `returned` was first declared as the
  10th close alone inside the range. Counting which reports that selects (selector counts only, no
  trade read) found 14 `quiet` design reports, under the 100-trade floor, so `quiet` could only be no
  verdict; the trader's words are any time within five to 10 sessions. The user chose the reading above;
  the 6-of-8 threshold, `all`, the control, the exits and both rules are unchanged, and the first reading
  is reported beside. Logged in the script's `REPLAY_CORRECTIONS`.
- **Rival explanations, each with its check:**
  - *Ordinary calendar decay, not the report:* the paired control.
  - *The filter picks names that would earn anyway:* `quiet` must beat the unselected reports.
  - *One regime:* both design halves.
  - *Costs read too kindly:* the stress.
  - *A few big wins:* the best five removed.
- **Declared limits:** the hindsight universe; end-of-day fills, not the trader's afternoon; the strike
  touch read from daily highs and lows with the fill at the close; no leg-out.
- **Data and results:** `packages/backtest/scripts/earnings_calendar_item86.py plan|study`, queued
  as `item86/plan`, `fetch-sample`, `smoke`, `fetch` (twice), `study`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item86/`, and this plan records the verdict without
  figures. It runs before the vendor licence ends on 2026-11-16.
- **Decides:**
  - **An arm passes:** propose an earnings paper strategy on the 35 names with this rule, its
    `forward` block declared before it trades.
  - **Both fail or no verdict:** the at-the-money earnings calendar is closed as tested on licensed
    data; item 87 says whether a lean changes that.

### 87. Item 86's earnings calendar with a lean: out of the money on the side a bias picks

Declared 2026-11-14, before item 86's paths are fetched and before any of this is computed. The same
trader nudges the calendar's strike toward his lean and picks the call or the put calendar so that,
if he has to close the front, the back month he keeps is on the right side. A lean is his judgement;
three mechanical leans stand in for it, each its own arm, on item 86's names, reports, expiries, exits
and paths.

- **Question:** does a calendar placed out of the money on the side a lean picks earn after costs,
  more than the same lean on a no-report control session, more than item 86's neutral calendar on the
  same reports, and more than the same delta held in the stock?
- **The leans, each read at the entry session's close:**
  - `trend`: the close above its 50-session mean is bullish, below it bearish.
  - `skew` (contrarian, as the 2026-10-13 expected-move study found the 25-delta risk reversal): the
    front's 25-delta call IV less its 25-delta put IV, against the name's median at its last 8 earlier
    reports in this sample (at least 4). More put-rich than usual is bullish, less is bearish, equal is
    no trade.
  - `prior`: the direction most of the name's last four reaction moves took (the reaction close over
    the entry close); a tie is no trade.
- **The calendar:** bullish buys the call calendar at the listed strike nearest spot + half the expected
  move, bearish the put calendar nearest spot − half of it, both quoted two-sided in both expiries. The
  expected move is 0.85 × the front's at-the-money straddle. **Declared departure:** the front is about
  three weeks out, so its straddle holds ordinary volatility beside the report's; the weekly that holds
  the report alone is not fetched. Everything else is item 86's: expiries, entry at end-of-day mids,
  the strike-touch, 25% stop and last-session exits, costs and the stress.
- **The control:** item 86's control session, with the lean read at its own entry and the same rule.
- **Windows:** one run, cut at **2024-07-01**; the holdout is read only after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars**, one row per trade: capital (net less the 3-month bill on what was paid,
    one-sided t ≥ 2.4), tail (10,000 draws, seed 87), and **delta** (the net less the calendar's entry
    delta financed on the same capital, the stock's close-to-close move over the hold, t ≥ 2.4): a lean is
    a directional bet, so it must beat simply holding that lean in the stock. Fewer than 100 design trades
    is no verdict, fewer than 40 in the holdout likewise.
  - **`EVENT_RULE`:** item 86's (paired against the control clustered by entry session, both design
    halves, the stress, the best five removed) at t 2.4, and the arm's design mean return above item
    86's neutral calendar's on the same reports. t 2.4 keeps Holm across the three arms from binding.
- **Reported, never judged:** the oracle lean (the side the stock actually went by the last session)
  and its opposite, the bounds any lean sits between; each arm's bullish and bearish trades apart; each
  arm's holdout; skips by reason.
- **Rival explanations, each with its check:**
  - *The lean, not the calendar:* the delta bar.
  - *The calendar, not the lean:* beating item 86's neutral calendar.
  - *Ordinary time decay:* the paired control.
  - *One regime, costs, a few big wins:* item 86's halves, stress and best five.
- **Declared limits:** item 86's (the hindsight universe, end-of-day fills, the touch read from daily
  bars, no leg-out); the expected move from the front, not the report weekly; the skew median only
  from reports in this sample, so `skew` trades from about each name's fifth report.
- **Data and results:** `packages/backtest/scripts/earnings_calendar_bias_item87.py plan|study`, run
  as `item87/plan` and `item87/study` after `item86/fetch-2`, reading item 86's requests file as its own.
  Results stay under `~/.cherrypick/data/backtest/results/research/item87/`, and this plan records the
  verdict without figures. It runs before the vendor licence ends on 2026-11-16.
- **Decides:**
  - **An arm passes:** that lean earns with this calendar; propose it beside any item 86 paper strategy
    (or alone if item 86 fails), with a `forward` block declared before it trades.
  - **All fail or no verdict:** none of these leans makes the calendar earn; the trader's lean is his
    own judgement and not tested here, and the record says so.

### 88. The sweep-and-engulf candle: a bar that runs the previous bar's low and closes above its high

Declared 2026-11-14, before any outcome of it is computed. The rule comes from a published video in
which a short clip's setup is rebuilt and backtested on 4-hour gold, without costs and with its
settings tuned on the same sample; the clip says it works "on any pair". It is the second
**`indicator-rule`** item after 83. `--similar` names items 26, 32, 34 and 39 (directional and share
studies, none this rule) and item 83 (failed). The engulf paper module and its console chart (#1171)
take their arms from this verdict.

- **Question:** does entering at the next open after a bar that sweeps the previous bar's extreme and
  closes beyond its other extreme, stopped at the sweep and targeting twice the risk, earn after costs
  on daily bars of liquid funds, and does it beat the same stops and targets entered at random?
- **The rule as stated:** a long when a bar trades below the previous bar's low and closes above its
  high (a short is the mirror); the previous bar the same colour as the signal; longs only above the
  200-bar EMA of closes, shorts only below; entry at the next bar's open; stop at the signal bar's low
  (high for a short); target at 2 × the stop distance; no new signal until the trade ends.
- **The replay (`SPEC`, `run_fund` in the script):**
  - **Data:** the broker's daily bars of 16 funds with weekly options, `ETFS`: SPY, QQQ, IWM, DIA, EFA,
    EEM, TLT, GLD, SLV, USO, XLE, XLF, XLK, XLU, XLV, XLI, from each fund's first bar the broker serves
    (1999 for most, SLV and USO 2006) through 2026-11-13. Fetched by `scripts/fetch_item88_bars.py`
    into `~/.cherrypick/data/public/item88/bars.db`, asked with extended hours: the broker's daily candle
    is the official session (GLD's matched Yahoo on all 53 sessions checked).
  - **Why funds, not gold alone:** GLD's daily bars fire the stated rule 67 times in 22 years, about 33
    before any split, too few for a verdict. Pooling the funds also tests the clip's "any market" claim.
  - **Fills:** entry at the next open; a next open already past the stop is no trade (counted). Inside a
    bar a stop and a target both touched is the stop; a later bar opening past either fills at that open.
    One position per fund; a signal while one is held is counted, never taken. A trade still open on the
    last bar closes at its close.
  - **Money:** $10,000 of the fund a trade, whole shares. Fees from core (`stock_trade_fee`: the SEC fee
    and FINRA TAF on each sell fill, a short's opening fill included). **Declared:** slippage of one cent
    a share each side, since core has no stock slippage model; no borrow cost on shorts.
- **One judged arm, `etf-daily`:** the stated rule on all 16 funds. Variants are reported only (below).
- **Windows:** one run, cut at **2016-01-01** (design before, holdout from). The holdout part is read only
  after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on **one row per entry session**: the
    trades entered that session across funds pooled (nets summed, buying power summed, days weighted by
    buying power, so the bill charged is each trade's own). Pooling by session keeps same-day trades in
    correlated funds from counting as independent. Capital: the net less the 3-month bill on the buying
    power over the days held (core's Treasury reader, else FRED's DGS3MO before 2011), one-sided
    t ≥ 2.0. Tail: 10,000 draws, seed 88, a year being the sample's own sessions a year. Delta **not
    applicable**: for a trade in the fund itself, the net less the same delta financed is zero by
    construction, so the rival that matters is the control. Fewer than 150 design sessions is no
    verdict, fewer than 60 in the holdout likewise (the counts are about 400 and 280).
  - **`CONTROL_RULE`, against chance:** each entry session's net less the mean of 20 placebo draws (seed
    88). A placebo replays each of the session's trades on the same fund, entered at the open after a
    random bar of the same part, with the trade's own stop distance in ATR(14) units and 2R. **Its side is
    drawn from the arm's own long share in that part, never the trade's own side** (item 83's control
    copied the side and so carried the outcome). Design: the mean difference above zero at one-sided
    t ≥ 2.0, and above zero in each design half (split 2008-01-01); then, after a design pass, the
    holdout mean above zero.
  - One judged arm, so no Holm step.
- **Reported, never judged:**
  - Per part: trades, win rate, mean net and return, costs, days held, exits by reason, the long share,
    longs and shorts apart; every year; every fund; GLD alone.
  - **Variants** on the same funds: any colour; no EMA; an ATR(14) × 2 stop at 2R; the source's tuned
    setting (ATR × 5 stop, 1.5R).
  - **The 4-hour gold replication**, the source's own market, stated rule and tuned setting, one micro
    contract (10 oz), a declared cost of a tick of slippage and $1.50 of fees a contract a side (core has
    no futures fee). Hourly bars are Yahoo's GC=F (front month, rolled silently) for sessions before
    2026-02-02, then each session's front dated contract from the gold bar recorder: the cycle contract
    with the most daily volume becomes the front from the next session, never moving back, from
    2025-06-01. 4-hour bars never cross a contract change; a signal whose previous bar is another
    contract is skipped; a trade open at a change closes there (`roll`). **Two alignments:** bars
    starting on the UTC hours 00/04/08/12/16/20 (the broker's own 4-hour candles, which equal their
    four hourly bars exactly) and bars from the 18:00 ET session open, to show whether the result
    depends on where the bars start.
- **Rival explanations, each with its check:**
  - *It is the trend of the sample (the EMA filter picks the trend's side):* the control draws its side
    from the arm's own mix; longs and shorts and every year reported.
  - *It is any entry with a 2R bracket:* the control keeps the stop distance and R, only the entry is
    random.
  - *It is a few funds or one market:* every fund reported, GLD alone reported.
  - *It is tuning:* the stated rule only is judged; the tuned setting reported.
  - *It is where the bars start:* two 4-hour alignments reported.
- **Declared limits:** the fund list is today's (hindsight, B11); daily bars cannot order a stop and a
  target touched in one bar, so the stop is taken; no short borrow cost; slippage declared, not
  measured; the 4-hour replication spans about 2.4 years, almost all a gold rally, and Yahoo's span
  carries unknown roll gaps, so it is never judged.
- **Data and results:** `scripts/fetch_item88_bars.py` queued as `item88/fetch`, then
  `packages/backtest/scripts/engulf_item88.py study` as `item88/study` after it (`queue-chain --after
  item88/fetch`). Results stay under `~/.cherrypick/data/backtest/results/research/item88/`, and this
  plan records the verdict without figures. No licensed data: nothing here is on the vendor's clock.
- **Decides:**
  - **The arm passes:** propose the engulf paper module (#1168) with the stated rule on the funds that
    carried the result, beside a control sampling arm, with a `forward` block declared before it trades;
    the 4-hour gold arm runs only as a watched replication.
  - **It fails or no verdict:** the rule does not earn on liquid funds after costs, or does no better than
    the same brackets entered at random. The module is built only if the operator chooses to watch it
    anyway, as ladder was, with its README saying no edge is claimed. The record stays under
    `indicator-rule`.

### 89. Three zero-lag and Gaussian-process trend indicators, traded as their makers suggest on index funds

Declared 2026-11-16, before any outcome of it is computed. The indicators come from a published
video that compared three free charting indicators with moving-average crosses on crypto hourly
bars. It measured only signal counts, how often a signal "flips back" within five bars, and lag
against turns picked afterwards. It said itself that price went the signal's way about as often as
against it, and it reported no P&L or costs. The third **`indicator-rule`** item after 83 and 88.
Only the trade counts were computed before this was written, to set the floors.

- **Question:** traded as their makers suggest, at their default settings, does any of the three earn
  after costs on daily bars of the four US index funds, and does it beat entries at random with the
  same side mix and holding times?
- **The indicators, rebuilt** from each maker's published description and code excerpts (declared:
  the full source was not read, so a detail the excerpts do not show is this plan's reading):
  - **`zlts`**, zero-lag trend signals: a 70-bar EMA of `close + (close - close[34])`; a band of
    1.2 × the highest ATR(70) of the last 210 bars either side of it. The trend turns up on a close
    crossing above the upper band and down on a close crossing below the lower. **Traded
    stop-and-reverse** on each turn.
  - **`gpr`**, the Gaussian-process moving average: at each bar, the posterior mean at the window's
    last bar of a Gaussian process fitted to the last 100 closes less their mean (RBF kernel, length
    scale the window, noise sigma 0.01, forecast 0), with the mean added back. With fixed settings this
    is a fixed linear filter. Bands at 2 × the mean absolute error of close against the line over the
    window. The state turns up on a close above the upper band while the line rises, down on a close
    below the lower band while it falls. **Traded stop-and-reverse** on each turn.
  - **`zltl`**, zero-lag MA trend levels: a 15-bar EMA and a 15-bar EMA of `close + (close - EMA)`.
    Their cross draws a level one ATR(200) deep from the zero-lag line (below it after an up cross,
    above after a down one). A **retest** is a bar that leaves the level in the trend's direction after
    the bar before it was in it (up: the previous low at or under the level's top, this low above it).
    **Traded on retests**, as the video advises ("trade the retests, not the crosses"): entered in the
    trend's direction; the trade ends on a close through the level's far side or the next cross,
    whichever comes first. A broken level gives no more retests; a retest while a trade is held is
    counted, never taken.
- **The replay (`SPEC`, `arm_trades` in the script):**
  - **Data:** the broker's daily bars of **SPY, QQQ, IWM and DIA**, from item 88's fetch
    (`~/.cherrypick/data/public/item88/bars.db`, read-only and fingerprinted), from each fund's first bar
    (1999; IWM 2000) through 2026-11-13. Daily, not hourly: the broker keeps about 9.5 months of hourly
    bars, too few. The indicators are timeframe-free; the video's 1-hour setting is declared as a
    difference.
  - **Warm-up:** the first 250 bars of each fund (the longest indicator's lookback); a state already set
    then is not entered until it next turns.
  - **Fills:** every signal and exit is read at a bar's close and filled at the next bar's open. One
    position per fund. A trade still open on the last bar closes at its close.
  - **Money:** $10,000 of the fund a trade, whole shares; fees from core (`stock_trade_fee`).
    **Declared:** one cent a share of slippage each side, and no borrow cost on shorts.
- **Three judged arms**, `zlts`, `gpr` and `zltl`, each on the four funds pooled.
- **Windows:** one run, cut at **2016-01-01** (design before, holdout from). The holdout part is read
  only after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on **one row per entry session**, the
    trades entered that session across the funds pooled, as item 88 pools them. Capital: the net less
    the 3-month bill on the buying power over the days held (core's Treasury reader, else FRED's
    DGS3MO), one-sided t ≥ 2.4. Tail: 10,000 draws, seed 89, a year being the sample's own sessions a
    year. Delta **not applicable**: a trade in the fund itself nets zero against its own financed
    delta, so the control carries the drift question. Fewer than 150 design entry sessions is no
    verdict, fewer than 60 in the holdout likewise (the counts are about 220-310 and 130-220).
  - **`CONTROL_RULE`, against chance:** each entry session's net less the mean of 20 placebo draws
    (seed 89). A placebo replays each of the session's trades on the same fund, entered at the open
    after a random bar of the same part. **Its side is drawn from the arm's own long share in that part,
    and its holding time from the arm's own holding times in that part, never the trade's own** (item
    83's control copied both and so carried the outcome). Same money. Design: the mean difference above
    zero at one-sided t ≥ 2.4, and above zero in each design half (split 2008-01-01); then, after a
    design pass, the holdout mean above zero.
  - **Three arms:** t 2.4 sits above Holm's bar for three (one-sided 0.05 / 3, about t 2.13), so Holm
    never binds.
- **Reported, never judged:**
  - Per arm and part: trades, win rate, mean and total net, mean gross, costs, days held, the long
    share, longs and shorts apart; every year; every fund.
  - **Long-only** versions (flat instead of short).
  - **The video's own measure:** the share of signals whose opposite comes within 5 bars, per fund
    (`zltl`: its retests and its crosses apart).
  - **The video's baselines**, traded stop-and-reverse the same way: price against the 50-bar EMA,
    and the 20-bar EMA against the 50-bar EMA.
  - **Item 88's other 12 funds** (international, bonds, metals, oil, sectors), each arm pooled and by
    fund.
  - **Buy and hold** of each fund over each part, for context.
- **Rival explanations, each with its check:**
  - *It is the equity drift (a long-biased trend rule in a rising sample):* the control draws its side
    from the arm's own mix; long-only, longs and shorts apart, and buy and hold reported.
  - *It is any holding period:* the control draws from the arm's own holding times.
  - *It is one fund or one regime:* every fund and every year reported; the design halves must both be
    positive.
  - *It is a plain moving average:* the video's two EMA baselines reported beside.
  - *It is tuning:* only the makers' default settings are run; nothing is chosen on this sample.
- **Declared limits:** the indicators are rebuilt from descriptions and code excerpts, not the full
  source; daily rather than the video's hourly bars; the fund list is today's (hindsight, B11);
  slippage declared, not measured; no short borrow cost; the four funds move together, which the
  per-session pooling handles for same-day entries but not for overlapping holds.
- **Data and results:** `packages/backtest/scripts/trend_indicators_item89.py study` queued as
  `item89/smoke` then `item89/study` (`queue-chain`; no fetch, the bars are item 88's). Results stay
  under `~/.cherrypick/data/backtest/results/research/item89/`, and this plan records the verdict
  without figures. No licensed data: nothing here is on the vendor's clock.
- **Decides:**
  - **An arm passes:** propose a paper arm of that indicator on the funds that carried the result,
    beside a control sampling arm, with a `forward` block declared before it trades.
  - **All fail or no verdict:** the indicators carry no tradable direction on index funds after costs
    and against chance, which closes the video's suggestion; the record stays under `indicator-rule`.

### 90. Two published signal entries on SPX 0DTE: an opening-range breakout put spread and an ADX condor

Declared 2026-11-16, before any outcome of it is computed. Both rules come from a published product
video that builds them as worked examples of signal-triggered entries and shows their backtests over
2023-01-01 to 2026-11-06 at the mid, before fees, with no split and no control. The source is not
named here, and nothing of its data is. It is an **`indicator-rule`** item, as 83, 88 and 89 are.
`--similar` names item 24 (MEIC's entry slot); item 75 tested an opening-range arm of another
source's set on the same store. The automations Builder can express both arms as they stand, so the
verdict also says whether these two examples are worth an automation.

- **Question:** does entering the stated structure when the stated signal fires earn after costs on
  SPX same-day options, and does it beat the same structure entered at a random time on a random
  session?
- **The rules as stated:**
  - `orb-put-spread`: the 60-minute opening range; a completed one-minute bar closing above its high,
    one confirmation bar, the first occurrence of the day, no entry after 13:00 ET. Sell a same-day put
    spread, the short near 0.35 delta, the long $10 lower, one contract.
  - `adx-condor`: ADX(14) on five-minute bars, computed on the current session only, crossing below
    20, the first cross of the day, no entry after 15:30 ET. Sell a same-day iron condor, the shorts
    about $5 either side of spot and $5 wings, one contract, entered only at a reward to risk of at
    least 100% at the mid and a whole-structure bid/ask of $1 or less. Held to expiry.
- **The replay (`ARMS`, `cmd_study` in the script):** both arms are automations replayed by
  `cherrypick.automations.driver`, the engine paper runs, so entries, gates, fills, fees and settlement
  are paper's arithmetic (verdict fill: the suite's slippage model; fees from core).
  - **Data:** the vendor's SPX one-minute store, `SPX-60s.db`, every stored exchange trading day from
    2022-05-16 to 2026-11-13. The store must stay licensed through the run (the script refuses
    otherwise).
  - **Strikes:** the 0.35-delta short is the listed strike nearest that delta at the entry minute (the
    store's delta); every other strike is the listed one nearest its target, a long leg exactly its
    distance from its short or no trade.
  - **Signals:** the condor's trigger is core's signal (`cross` of `adx`, `seed: false`,
    `first_of_day`, `latest`) on the trail cut into five-minute bars, entered on the firing bar's
    close only (`within: 1`). The breakout is the engine's opening-range entry (`orb`, single-shot):
    the store's first sample each session is 09:31, and core's opening range refuses a range whose
    bars do not start at 09:30. On a 60 s store a sample is the close of the one-minute bar ending
    then, so the first sample above the range is the stated rule.
- **What the source leaves unsaid, fixed here:** the put spread's touch exit (no level given) is left
  out, so both arms hold to settlement; its three unnamed entry filters, its event exclusions and its
  trading days are not applied (every weekday, no event skips).
- **Windows:** one run, cut at **2025-07-01** (design before, holdout from). The holdout part is read
  only after a design pass.
- **The rule, two literals in the script; an arm passes only on both, and on Holm:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on each arm's trades, one a session:
    capital, the net less the 3-month bill on its buying power (the widest wing less the credit) over
    one day, one-sided t ≥ 2.0; tail, 10,000 draws, seed 90, the sample's own trades a year; delta,
    the net less the structure's entry delta (from the store's leg deltas) financed on the same
    capital to the settlement price, t ≥ 2.0. Fewer than 150 design trades is no verdict, fewer than
    60 in the holdout likewise.
  - **`CONTROL_RULE`, against chance:** each arm's trades against its placebo's per-session means
    (Welch, normal tail). The placebo enters the arm's own structure (legs, gates, size, exit) at a
    fixed minute drawn from that arm's own entry minutes in the same part, 20 draws on **every
    session of the part**, seed 90, never only the sessions the signal fired on: a same-session
    control would know the day the signal saw (item 83's lesson). Design: the mean difference above
    zero at one-sided t ≥ 2.0 and above zero in each design half (split 2024-01-01); then, after a
    design pass, the holdout difference above zero. Floors as `RULE`'s.
  - **Holm** across the two arms on the control's design p, at 0.05.
- **Reported, never judged:** per arm, every year; the source's own window, at the verdict fill and at
  the mid (the source's basis); the sessions before it (2022-05-16 to 2022-12-31, outside the
  source's sample); exits by kind; fees and slippage; each session's last reason (no firing, a gate,
  no quote); entry minutes by part; the placebo's own summary.
- **Rival explanations, each with its check:**
  - *It is the time of day (0DTE decay differs by hour):* the placebo draws its minute from the arm's
    own entry minutes.
  - *It is the structure, whatever the trigger:* the placebo keeps the structure and its gates.
  - *It is the sample's drift (a bullish put spread in a rising market):* the delta bar against the
    structure's own financed delta, and every year reported.
  - *It is the source's tuning:* only the stated rules are judged, and the source's window is all but
    the first seven months of ours, so the pre-2023 sessions are reported apart.
- **Declared limits:** one-minute samples (a breakout inside a minute is seen at its close); the
  store has no 09:30 print, so the range starts at the 09:31 sample and ends at the 10:29 one; a
  0.35-delta strike reads the store's delta (the vendor's, computed on Standard); the placebo's
  Welch t treats sessions as independent; no touch exit, filters or event skips, so a verdict is on
  the two signals with the stated structures, not on the source's complete strategies.
- **Data and results:** `packages/backtest/scripts/signal_entries_item90.py`, queued with
  `run.py queue-chain` (`item90/smoke`, then `item90/study`). Results stay under
  `~/.cherrypick/data/backtest/results/research/item90/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **An arm passes:** propose it as an automation in its own group, off, with a `forward` block
    declared before it trades.
  - **It fails or no verdict:** the example does not earn on SPX 0DTE after costs, or does no better
    than its structure at a random time. Nothing is built; the record stays under `indicator-rule`.

### 91. The weekly SPY at-the-money call calendar: 60 days short, 90 long, out at +30% or the short's expiry

Declared 2026-11-16, before any outcome of it is computed. The rule comes from a published interview
with a professional trader, shown with a third-party backtest from mid-2019 and the trader's own
end-of-day backtests over 2020-2025, every setting (the tenors, the entry day, the target, no stop)
chosen on that window. The calendar studies so far all failed: item 38 (the weekly SPY double
calendar, costs larger than the gross), item 54 (the front/back IV ratio, its one design pass not
confirmed) and items 86 and 87 (calendars across earnings). This one differs in tenor: a debit of
several hundred dollars against four legs' costs. `--similar` names no rejected look-alike.

- **Question:** does a weekly at-the-money SPY call calendar, short the monthly nearest 60 days and
  long the next monthly, taken off at 30% of the debit and otherwise held to the short's expiry, earn
  after costs over the bill on its debit and beyond its delta, in the years before the source's
  backtests begin?
- **The rule as stated:** every Friday, in the first hour, sell the at-the-money SPY call about 60
  days out and buy the same strike about 90 days out; take profit at 30% of the debit; no stop and no
  adjustment; close at the short's expiry. **As read here (`SPEC`):** the short is the standard monthly
  nearest 60 calendar days after the Friday (the earlier on a tie) and the long the next monthly, as
  the trader's live example was (the December and January monthlies at 60 and 88 days). Fridays that
  are holidays take no entry. Means come to about 61 and 91 days.
- **The replay (`replay`, `price_trade` in the script):**
  - **Data:** the vendor's end-of-day SPY chains (`eod_chains.db`), read only through the study's own
    paths: one per monthly, from the first entry holding it through the short's expiry, 2016-01-08 to
    2026-11-13 (`plan`). An entry whose short expires after 2026-11-13 is not taken. SPY's raw daily
    closes from the stock history settle the short at its expiry.
  - **Strike:** the call strike nearest the short expiry's parity forward, two-sided in both expiries.
  - **Fills:** at the end-of-day mids, the suite's slippage and fees for two legs each way
    (`core.fees`). Each later close, the spread's mid at or above 1.3 × its entry mid exits at the
    target. On the short's expiry session the long is sold at its mid less slippage and the short
    settles at its intrinsic value on SPY's close (bought back with its fee when in the money). An
    unquoted session triggers nothing; an entry or a time exit without a quote is skipped and counted.
  - **Delta:** the entry delta from the kit's Black-76 on each leg (r = 0, each chain's parity
    forward), financed on the debit over the long expiry's forward from entry to exit.
- **One judged arm, `stated`:** the rule above. Variants are reported only (below).
- **Windows:** one run, cut at **2019-01-01**. The design part (2016-2018) is before any of the
  source's backtests; the holdout from 2019 is the source's own window, read only after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on one row per entry: capital, the
    net less the 3-month bill (core's Treasury reader) on the debit over the days held, one-sided
    t ≥ 2.0; tail, 10,000 draws, seed 91, the sample's own entries a year; delta, the net less the entry
    delta financed on the same debit, t ≥ 2.0. Fewer than 120 design entries is no verdict, fewer than
    60 in the holdout likewise (about 150 and 400 Fridays).
  - **`OVERLAP_RULE`, for the overlap:** a week's calendar is open beside the next five or so, so the
    kit's t counts overlapping trades as independent. The same capital and delta excesses, in entry
    order, by a circular moving-block bootstrap (blocks of 13 entries, a quarter, longer than any
    trade; 10,000 draws, seed 91): the share of resampled means at or under zero must be ≤ 0.025 for
    both, in the design part and then in the holdout.
  - One judged arm, so no Holm step.
- **Reported, never judged:** per part and every year, trades, win share, mean net, return on the
  debit, costs, days held, exits by reason, the mean without the best five and without the worst five.
  **Variants:** the trader's live exit (the session before the short's expiry); no target; stops at
  50% and 75% of the entry mid; entries on each other weekday; the 21-day corner the source's heatmap
  scores near zero (the monthly nearest 21 days short, the next long); fees at 1.5 × and a quarter of
  the spread as slippage.
- **Rival explanations, each with its check:**
  - *It is delta in a bull market (an out-of-the-money call calendar is long delta):* the delta bar.
  - *It is the source's selection of tenor, day, target and stop:* the verdict is the years before its
    backtests; the corner, the other weekdays and the stops reported.
  - *A few weeks carry it:* the tail bar, the mean without the best five, every year.
  - *Costs:* the stress reported; costs are in every net.
  - *Overlapping trades counted as many:* `OVERLAP_RULE`.
- **Declared limits:** end-of-day marks only, so the target is read at closes, as the source's own
  backtest did; early assignment of the short around SPY's ex-dividend dates is not modelled; the
  first-hour entry is read at the close; the forward of the long expiry carries the delta's financing
  and dividends without a rate.
- **Data and results:** the paths were fetched before the declaration, on 2026-11-16, while the vendor
  tier still served 2016-2019 (queue row 373, the `plan` step's own request file, no outcome read).
  The chain (`queue-chain`) re-runs `plan`, whose file is the same, fetches what is missing and runs
  the study. Results stay under `~/.cherrypick/data/backtest/results/research/item91/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **The arm passes:** propose it as an arm of the calendars paper module, beside its control, with a
    `forward` block declared before it trades.
  - **It fails or no verdict:** the 60/90 call calendar does not earn after costs and beyond its delta
    before the source's window, and the calendar family stays closed.

### 92. IV rank and realised-under-implied vol as entry filters for monthly short puts and put spreads on index funds

Declared 2026-11-16, before any outcome of it is computed. A third-party bot builder offers two
volatility conditions our automation engine lacks in its own form: a symbol's **IV rank** ("above 70")
and **historical vol under implied vol times k** ("HV based on 30-day std dev less than current IV
× 1.5"). Item 46 found 30-60 day index premium fails unconditioned; this asks whether either
condition picks the months where it pays. Only the filters' cycle counts were computed before this
was written, to set the floors (no trade, price path or outcome was read): over the 128 monthly
cycles, IV rank ≥ 50 keeps 16 design cycles and ≥ 70 keeps 5, too few to judge, so the judged
threshold is 30 (33 design cycles, 44 holdout) and the recipe's own thresholds are reported only.

- **Question:** on the owner's monthly cycle, managed by the owner's credit-trade rules, does a
  short put or a put credit spread entered only when the fund's vol index ranks high, or only when
  realised vol sits under implied, earn after costs, beat the same delta held as shares, and beat
  the entries the filter skips?
- **Funds and their implied vol:** **SPY (VIX), QQQ (VXN), IWM (RVX)**, and **GLD (GVZ)** as the
  non-equity check: the funds with both a stored daily chain history (the vendor's end-of-day store,
  item 46's fetch, from 2016) and a Cboe vol index (`core.volindex`). The vol index stands in for the
  fund's IV: its 30-day horizon matches the cycle, and its history is daily from 2009.
- **The base trade (`SPEC` in the script):**
  - **Cycle:** each monthly (third-Friday) expiry from 2016-03-18 to 2026-10-16. **Entry:** the first
    trading session 60 calendar days before the expiry, or the next; none under 45 days. One entry
    per fund per cycle, read at the session's close from the end-of-day chain.
  - **Structures:** a **short put nearest 16 delta**, cash-secured (buying power strike × 100); a
    **put credit spread, short nearest 20 delta and long nearest 10 delta**, same expiry (buying power
    width × 100 less the credit). Delta from the chain's own mids (`core.chaindelta`: the forward from
    put-call parity, zero rate). Listed strikes only; a leg without a two-sided quote skips the entry,
    counted.
  - **Management, the owner's credit-trade rules:** take profit when the cost to close at mid is 50%
    of the credit; stop when the loss equals the credit (cost to close twice the credit), or, on a
    spread whose credit stop cannot fire (credit more than half the width), at 50% of max loss; close
    at 21 calendar days to expiry. No rolls. Read at each session's close; a session without a mark
    holds to the next.
  - **Money:** fills at mid with core's slippage model (the verdict fill), core's option fees, every
    column apart (money layout).
- **The filters, read on the session before entry:**
  - **IV rank:** the vol index's last close against its 252 closes before entry, (last − low) /
    (high − low) × 100. **Judged: rank ≥ 30.** Reported only: ≥ 50 and ≥ 70 (the recipe's), and < 30.
  - **Realised under implied:** the fund's 30-day realised vol (30 daily log returns of its closes,
    stock history, annualised by √252) **below the vol index's close** (k = 1, implied above realised).
    The recipe's k = 1.5 is not run: it keeps nearly every cycle.
- **Four judged arms:** `put-ivr30`, `put-hv_lt_iv`, `spread-ivr30`, `spread-hv_lt_iv`. The two
  unfiltered bases are reported beside them as the controls.
- **Windows:** one run, cut at **2021-06-01** (item 46's split): design before, holdout from. The
  holdout is read only after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on **one row per cycle**, the arm's
    entries that cycle across the funds pooled (net and buying power summed). Capital: the net less
    the 3-month bill on the buying power over the days held, one-sided t ≥ 2.4. Tail: 10,000 draws,
    seed 92, a year the sample's own cycles a year. **Delta applies:** each entry's delta financed on
    the same capital, so a filter that only picks rising months fails. Fewer than 30 design cycles,
    or 30 holdout cycles, is no verdict.
  - **`FILTER_RULE`, the filter's own information:** per entry, net over buying power, the entries
    the filter keeps against those it skips on the same structure; the difference of means at one-sided
    t ≥ 2.4, standard errors clustered by cycle, in the design part; after a design pass of both
    rules, the holdout difference above zero. Fewer than 20 entries on either side, in either part, is
    no verdict.
  - **Four arms:** t 2.4 sits above Holm's bar for four (one-sided 0.05 / 4, about t 2.24), so Holm
    never binds.
- **Reported, never judged:** per arm and part, entries, win rate, mean and total net, credit, days
  held, exits by kind (target, stop, 21 days); every fund; every year; the bases; IV rank ≥ 50, ≥ 70
  and < 30; each filter with the market's worst months (2020-02 to 2020-04) left out.
- **Rival explanations, each with its check:**
  - *It is the market's drift (a filter that keeps rising months):* the delta bar; kept against
    skipped in return on buying power.
  - *It is one crash and its rebound:* the tail bar; reported without 2020-02 to 2020-04.
  - *It is one fund:* every fund reported; GLD as the non-equity check.
  - *It is the management, not the filter:* the bases run the same management; the filter rule compares
    kept and skipped under it.
- **Declared limits:** the vol index stands in for each fund's own IV; exits read once a session, at
  the close; early assignment not modelled (an upper bound for the short put); the fund list is
  today's (hindsight, B11); the design years were mostly calm, so high IV rank rests on few episodes.
- **Data and results:** `packages/backtest/scripts/premium_filters_item92.py`, queued with
  `queue-chain` once its replay is built (no new fetch expected: item 46's paths cover the entries).
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item92/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **An IV-rank arm passes:** the engine's `vol_index_rank` gate at 30 is supported on the funds
    that carried it; an automation using it may be proposed, enrolled with its forward rule.
  - **A realised-under-implied arm passes:** the ratio becomes an engine gate (one function), then the
    same.
  - **All fail or no verdict:** neither filter rescues monthly index short premium after costs and
    drift; single names (Dolt chain IV, from 2019) are not pursued on this question.

### 93. Market Profile entry readings, stage A: four forecasts on SPX prices

Declared 2026-11-18, before any of it is computed. This is stage A of
[market-profile-entry-plan.md](market-profile-entry-plan.md): the plan's candidates E1 to E4 asked as
forecasts on SPX's own prices. It is not a trade. A test that passes here gets its trade priced and
judged on the three bars in a later item (stage B); a test that fails ends that candidate. Same store,
history and profile as items 80 and 81.

- **Question, four declared tests:**
  - `balance` (E1): on a day that opened inside the prior value area, with a narrow first hour and price
    still inside it at 10:30, is the rest of the day narrower than the first hour's width (item 81) and
    the HAR terms already say? Declared sign negative.
  - `acceptance` (E2): after two consecutive 30-minute periods trade wholly beyond the prior value
    area, does price keep going that way to the close, more than on days without that reading from the
    same time? Declared sign positive.
  - `rejection` (E3, the "80% rule"): after an open outside the prior value area and two consecutive
    periods wholly back inside it, does price reach the far edge before the close more often than days
    without that reading move as far the same way from the same time? Declared sign positive.
  - `unfinished` (E4): are the prior session's poor highs and lows and its single prints touched within
    five sessions more often than levels at the same distance on other days? Declared sign positive.
- **This is a forecast, not a trade:** the three bars do not apply, and the rule is `FORECAST_RULE` in
  the script. Option prices are not read; that is stage B's job.
- **Data:** SPX one-minute prices in the licensed store (`SPX-60s.db`, `gex_spot_history`), every full
  regular session (at least 380 of the 389 stamps) from 2022-05-16 through 2026-11-13, read once and
  pinned by its fingerprint. Nothing is fetched. No volume (an index has none, and no volume history is
  held: see the plan). The item 33 FOMC calendar is read for a reported cut.
- **The profile:** `cherrypick.core.marketprofile.build_profile` over each session's stamps made into
  one-minute bars (item 80's construction): 2.5-point rows, 30-minute periods from 09:30 (A = 09:30),
  the CBOT two-row 70% value area. The prior value area is the band from VAL to the top of VAH's row.
  "Prior" is the previous full session, at most four calendar days earlier; otherwise the day is not
  read.
- **A period trades wholly beyond the band** when every stamp in it is at or above the band's top
  (above), or below VAL (below). **Wholly inside** means every stamp is at or above VAL and below the top.
- **`balance`:**
  - **Days:** those with item 81's HAR terms and `w` (22 sessions of history, 20 first hours), and the
    first stamp from 10:30 inside the first hour's low and high.
  - **The signal:** 1 when the open was inside the prior band and `w` is at most ln 0.75 (a first hour
    at most three quarters of its 20-session median), else 0.
  - **The model:** least squares of item 81's outcome (the log of the range from 10:30 to the close ÷
    the prior close) on a constant, the three HAR terms, the gap, `w` and the signal. The test reads the
    signal's coefficient.
- **`acceptance`:**
  - **The event:** the day's first pair of consecutive periods, both wholly above the prior band or
    both wholly below it, the earlier no sooner than C (10:30) and the later ending by 13:00 (G).
  - **The outcome:** the log return from the later period's last stamp to the close, signed by the side
    (up for above).
  - **The baseline:** the mean of the same signed return from the same period end over the days of the
    same part (design or holdout) with no event.
- **`rejection`:**
  - **The event:** the open outside the prior band, then the day's first pair of consecutive periods
    both wholly inside it, from A, the later ending by 12:30 (F).
  - **The outcome:** 1 when a stamp after the later period's last one reaches the far edge (VAL after an
    open above, the top after an open below) by the close, else 0.
  - **The baseline:** the share of the same part's days with no event that moved at least the same log
    distance the same way from the same period end by the close.
- **`unfinished`:**
  - **The levels:** the prior session's high when it is poor and its low when it is poor (two or more
    TPOs at the extreme row), and the middle of each run of single-print rows. Only levels within 3% of
    the prior close, and not at it, are read.
  - **The outcome:** 1 when the five sessions from the day (the day and the next four, all linked) trade
    at or through the level, else 0.
  - **The baseline:** the share of the same part's other five-session windows whose high (for a level
    above the prior close) or low (below) reached the same log distance from their own prior close.
  - **One row per day:** the mean over that day's levels of outcome less baseline.
- **Windows:** one run, cut at **2025-07-01**. Each event belongs to the part holding its day. Every
  baseline is drawn from its own part, so the design reads nothing dated in the holdout, except that
  an unfinished window opening in the last four design sessions runs into it. The holdout is read
  only after a design pass.
- **The rule (`FORECAST_RULE`), each test on its own:**
  - **Design:**
    - **The effect, in the declared direction, at least:**
      - `balance`: a coefficient of 0.10, so signal days run about 10% narrower than the model says.
      - `acceptance`: a mean of 0.0010, ten basis points of the index.
      - `rejection`: a mean of 0.10, ten points of probability.
      - `unfinished`: a mean of 0.05.
    - **A one-sided t of 2.5 or more** in the declared direction. The standard error comes from a
      stationary block bootstrap: of the design days for `balance`, of the design events in date order
      for the others (mean block 10, 10,000 draws, seed 93). A t of 2.5 keeps Holm across the four
      tests (one-sided 0.05) from binding.
    - **The declared sign in each design half** (split 2023-12-01).
    - **No verdict below these counts:** fewer than 40 design events (signal days for `balance`, or
      days with levels for `unfinished`), or fewer than 200 design days for `balance`.
  - **Holdout:** the effect measured on the holdout alone has the declared sign. A pass on fewer than
    20 holdout events is provisional.
- **Minimum detectable effect:** set by how many events each reading has, which is unknown until the run
  counts them. The run reports each measured standard error, so a fail reads as "smaller than about
  2.5 standard errors" rather than "none". As a guide, assume 100 design events:
  - `acceptance`: a return spread near 0.6% over the afternoon detects about 0.0015.
  - `rejection`: a binary spread of 0.5 detects about 0.125.

  Both are near their floors, so a thin reading can fail for want of events.
- **Reported, never judged:**
  - for `balance`, the share of signal days and of other days whose close falls between the first
    5-point strikes outside the first hour (the condor stage B would sell);
  - for `acceptance`, the share of events closing on their side;
  - for `rejection`, the raw touch rate;
  - for `unfinished`, the effect for each kind of level separately;
  - for the first three, the design effect without FOMC decision days.
- **Rival explanations, each with its check:**
  - *It is item 81 again (`balance`):* `w` is in the model, so the signal must add beyond it.
  - *It is volatility clustering or the gap (`balance`):* the HAR terms and the gap are controls.
  - *It is the day's drift or the clock (`acceptance`):* the baseline is the same side's return from the
    same period end on non-event days.
  - *Any price that has moved goes further (`rejection`, `unfinished`):* the baseline is the same
    distance, the same way, from the same time or over the same span.
  - *It is event days:* reported without FOMC days.
  - *It is one regime:* both design halves must agree.
  - *Many tries:* four tests at t 2.5, one parameter set each, no grid.
- **Declared limits:**
  - one symbol, so no name split;
  - no costs, because no trade is priced;
  - no volume or order flow;
  - the profile is built from one-minute stamps, so a move between stamps is a straight line;
  - sessions the store holds short are dropped and counted.
- **Data and results:** `packages/backtest/scripts/profile_entry_readings_item93.py study`, run as
  `item93/study`. Results stay under `~/.cherrypick/data/backtest/results/research/item93/`, and this
  plan records the verdict without figures.
- **Decides:**
  - **A test passes:** its candidate goes to stage B as a new item. That item prices the plan's
    structure on SPXW 0DTE quotes through the automation driver, with the suite's slippage model, and
    judges it on the three bars against the same trade at the same time on every day.
  - **`balance` fails:** the profile's balance reading adds nothing beyond item 81's width. A condor on
    narrow first hours alone stays a possible separate item, declared on its own.
  - **A test fails or has no verdict:** that candidate is closed. The profile stays a chart.

### 94. The mean-reversion signal as a short-put entry time, a retest of items 17 and 18

Declared 2026-11-19, before any option quote of it was read. The source is a sponsored screener demo
reviewed that day: one of its three put-selling scans waits for RSI(14) under 30 on a name with good
scores, then sells a put with a 75% or better chance of expiring worthless. Our nearest rule is
`mr-300m`: the long mean-reversion setup (a lower Bollinger band touch with RSI(14) under 30) on names
trading $300M a day. It passed the setup study's round 2 on stock fills. Only the signal and baseline
counts were computed before writing this, from our stock history and the earnings calendar: 1,226
signal entries (897 before the split, 329 after) and 6,122 baselines.

**A retest, said out loud.** Item 17 put this signal under a put spread (short nearest 0.20 delta)
against the same random-day baselines. That cell cleared its t bar in both halves but failed Holm. Its
excess came mostly from the baselines losing, and it sat near breakeven on its own. Item 18 then spent
the holdout on that cell and got no verdict: too few of its legs could be traded. This item changes the
structure to a cash-secured put, which has no long leg and no credit floor. **Both windows below have
already been read for this signal in spread form**, so even a pass here is provisional: it would lead
to a forward check, not to a screen.

- **Question:** does selling a monthly put on the session after an `mr-300m` signal earn, after costs,
  more than the bill on its cash and more than the same delta financed? And does it beat the same put
  sold on random sessions of the same name and year?
- **Where the edge would live:** **timing**. After a sharp drop in a liquid name, put skew is rich and
  the stock has bounced more often than chance (the setup's stock result). A put sold then collects
  both. Against it: the premium alone measured fair to slightly negative after costs (the short-put
  delta studies and the delta-hedged tests). Item 17 found the signal's spread version near breakeven.
- **The signal and the baselines,** item 14's rules, restated in the script:
  - **The universe:** every name whose `peaks` reach $300M a day, less the leveraged, inverse and
    volatility funds (item 17's exclusion).
  - **The signal:** the setup engine's `reversion` entries, allowed only on a session the name traded
    $300M or more, counted by `study.counted` (in the universe, outside a corporate-action shadow).
  - **The entry:** the close of the session after the signal.
  - **Baselines:** five per signal, from the same name. Each is a random session of the same calendar
    year on which the name was in the universe at $300M the session before. The draw is seeded by the
    trade's id and uses the same exclusions.
  - **Exclusions:** no standard monthly 30-45 days out; the expiry after the window; an earnings report
    between entry and expiry (Dolt's calendar); a suspected unadjusted split inside the trade. Each is
    counted.
- **The trade (`SPEC`):**
  - **Structure:** on the latest standard monthly 30-45 calendar days out, a **short put nearest 0.25
    delta** (about the scan's 75%), cash-secured, with buying power of strike × 100. Delta comes from
    the chain's own mids (the kit's `Chain`: Black-76 at r = 0 off the parity forward). A put without a
    two-sided quote skips the entry, counted.
  - **Exit:** held to expiry and settled at the name's raw close on the expiry session (the technicals
    stock history).
  - **Money:** fills at mid with core's slippage model, core's option fees, and core's assignment fee
    when it finishes in the money. Each sits in its own column.
  - **Reads:** one end-of-day chain per entry, its own session's (`fetch-chain-paths` with a one-day
    path), so no other session is fetched.
- **Window:** entries from 2021-01-04 (the tier's end-of-day reach) to expiries on or before
  2026-11-20. One run, **cut at 2025-07-01**: design before, holdout from. The holdout is read only
  after a design pass.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** on **one row per monthly expiry**: the signal entries on that expiry
    across the names pooled, net and buying power summed.
    - **Capital:** the net less the 3-month bill on the buying power over the days held, one-sided
      t ≥ 2.0.
    - **Tail:** 10,000 draws, seed 94, the sample's own expiries a year.
    - **Delta applies:** each entry's delta is financed on the same capital.
    - **Floors:** fewer than 40 design expiries, or 12 holdout expiries, is no verdict.
  - **`TIMING_RULE`, the timing's own information:** per entry, net over buying power, signal entries
    against baselines.
    - **Design:** the difference of means at one-sided t ≥ 2.0, with standard errors clustered by expiry.
    - **Holdout:** read only after a design pass of both rules; the difference above zero.
    - **Floors:** fewer than 100 entries on either side in the design part, or 30 in the holdout, is no
      verdict.
  - One judged arm (`put25`), so no Holm.
- **Reported, never judged:**
  - the same rules at 0.16 delta (our short-put list's strike);
  - the signal entries whose put passes `core.legbars`' spread bar (10% of mid or a nickel; the store
    holds no open interest);
  - both baselines on their own;
  - per part and year: entries, win rate, assignments, mean net, credit, slippage;
  - each exclusion's and skip's count.
- **Rival explanations, each with its check:**
  - *It is the market's drift on a long-delta position:* **Check:** the delta bar; the timing rule
    compares against the same structure on random days.
  - *The baselines lose, the signal doesn't earn (item 17's finding):* **Check:** RULE judges the signal
    entries on their own; the timing rule alone cannot pass the arm.
  - *Untradable strikes (item 18's no verdict):* **Check:** a naked put has no long wing. The
    spread-bar subset is reported, and the fill pays core's slippage on every entry.
  - *Hindsight in the windows:* **Check:** stated above. A pass is provisional and goes to a forward
    check.
- **Declared limits:** early assignment is not modelled (an upper bound); an ex-dividend date inside the
  trade is kept (the forward carries it); the name list is today's history (survivorship); one contract
  per entry, and entries on one expiry overlap; the setup engine's rule is read as it stands today.
- **Data and results:** `packages/backtest/scripts/reversion_put_item94.py`, queued with `queue-chain`
  after the full set (`--after fullset/mid-tlt-2`). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item94/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** provisional. A forward check on entries after 2026-11-20 decides whether a "sell a put
    after a mean-reversion signal" alert is built.
  - **A fail or no verdict:** with items 17 and 18, the mean-reversion signal adds nothing to selling
    premium on its names; the oversold-put screen is not built.

### 95. The ladder's paper rules at one-minute resolution: the four paper arms, 2016 on

Declared 2026-11-19, before any minute bar was fetched. The source is the user: after the paper
ladder's fill was corrected (#1328) and its history rebuilt, "now that we have corrected the model,
can we backtest it further?" Item 26 judged the rule on daily bars and failed every arm. Daily bars
cannot do what paper does: buy and sell the same lot in one session, fill at the minute the price
gets there, and step down 7% at a time within a session. This item replays the paper module's own
rules over one-minute bars.

**What is not new, said out loud.** Item 26's `steps` arms are the `session` rule, and its daily
fills already took the open on a gap. Its reported hourly check, over 2023-12 to 2026-10, made a few
points a year less than its daily replay. What this item adds is the minute: same-session round
trips, fills at minute resolution, paper's sizing and fees, and ten years where item 26's intraday
check had three. Item 26's design years (2016-2019) are part of this design window, so they have
been read at daily resolution.

- **Question:** do the paper ladder's four arms, run minute by minute with paper's fills, earn more
  than the same number of lots bought at random minutes, with the same exits, caps and costs?
- **Where the edge would live:** **signal**, as item 26: short-term reversion after a large intraday
  fall in a daily-reset fund, and here also the rebound inside the same session, which daily bars
  could not count. Against it: a 3x fund's path decay and a hold-until-up rule with no stop.
- **The rules are paper's, imported, not copied.** The replay calls `cherrypick.ladder.rules`
  (`buy_level`, `buy_fill`, `sell_fill`, `target`, `target_stage`, `lot_shares`, `money`) and
  follows `paper_loop.run_once`'s order inside each quote: sells first, then buys, `chain` and
  `session` buying on while the next level is through and a slot is free, `once` one lot a session.
  A test replays the paper ledger's own recorded ticks (2026-11-16 to 11-19) through the study's
  driver and requires the same lots as the paper loop recorded.
- **Arms, all judged:** paper's four, with paper's settings.
  - `session`: each session's n-th lot at 93%^n of the previous close, fixed +4% target.
  - `chain`: the first lot at 93% of the previous close, each further lot at 93% of the last lot
    bought, across sessions while one is held; fixed +4%.
  - `once`: at most one lot a session at 93% of the previous close; fixed +4%.
  - `decay`: `once` with item 27's decaying target (breakeven after day 30, 95% after day 120).
- **Sizing and caps:** a lot is $1,000 in whole shares, sized at its level; a lot under 3 shares is
  refused. At most 3 lots open per fund per arm. Paper's arm-wide cap across funds (6) is not
  applied: each fund keeps its own book and is judged on its own, as item 26's names were.
- **Hours:** paper's, 08:15 to 20:00 ET on trading days.
- **The reference close:** the previous session's regular close from item 26's daily series (the
  broker's candle, else Yahoo's, by item 26's rule), so both items read the same close.
- **From bars to quotes:** each minute bar becomes up to four quotes, in order: the open; then the
  bar's low and high, the one nearer the open first; then the close. Each quote's bid is the price
  less half a cent and its ask the price plus half a cent. A lot bought on a bar's quote may not sell
  on a later quote of the same bar (the worse order, where a bar cannot tell). A minute with no
  trade has no bar and no quote. A session whose last regular-hours minute closes more than 3% from
  the daily series' close is skipped and counted (a split adjusted in one source and not the other).
  Lots open across a skipped session wait for the next one.
- **Fills:** paper's (`buy_fill`, `sell_fill`): at the limit when the price crossed it since the
  previous quote, at the ask or bid when the market was already through it (the session's first
  quote, or a level placed under water). The previous quote is the previous one in the path, the
  same session.
- **Costs:** paper's: `rules.money` (core's stock fees: none on a buy, SEC fee and FINRA TAF on a
  sale), plus the half-cent half-spread in every fill. **Checked** at three times the half-spread.
- **The control:** item 26's, at minute resolution. For each fund and arm, 200 draws, seed 95: as
  many lots each calendar year as the arm opened that year, bought at random minutes inside the
  hours on sessions with a reference close (one lot a session at most), at that minute's ask. Each
  draw lot has the arm's own exit and the 3-lot cap; a draw whose cap is full is skipped, as the
  arm's would be.
- **Measured:** per fund and arm, net as a percentage of the fund's budget (3 lots, $3,000) a year,
  idle days included, open lots marked at the last bid at the window's end; **edge** is that less
  the control's mean.
- **Funds:** item 26's 17 judged funds (one per index and leverage), each with minute bars from
  2016-01-04. A fund Alpaca does not serve from then is out and listed.
- **Window:** sessions 2016-01-04 through the last whole month fetched. **One run, cut at
  2022-01-01:** design 2016-2021, holdout 2022 on, by each lot's buy session. The holdout counts only
  after a design pass. Fewer than 8 funds, or 300 closed lots in an arm in the design part, is no
  verdict.
- **The rule, two literals in the script; an arm passes only on both:**
  - **`RULE`, the study kit's bars**, on one row per entry session per arm: that session's lots
    across the funds pooled, net and cost summed, days weighted by cost, each lot's days to its sale
    (or to the window's end, marked at the last bid), the 3-month bill on the session (`core.treasury`,
    else FRED's DGS3MO).
    - **Capital:** net less the bill on the cost over the days held, one-sided t ≥ 2.0.
    - **Tail:** 10,000 draws, seed 95, the sample's own entries a year.
    - **Delta: not applicable.** A share lot financed is the lot itself, so the delta bar cannot see
      entry timing; the control rule below is the timing test.
    - **Split** at 2022-01-01; fewer than 300 design rows, or 100 holdout rows, is no verdict.
  - **`CONTROL_RULE`, item 26's timing test**, per arm, in the design part:
    - the per-fund edge has a mean above zero and a one-sided t above 2, Holm across the four arms;
    - edge positive on more than half the funds;
    - mean edge positive in both halves of the design (2016-2018, 2019-2021), each its own run
      starting with no lots;
    - mean edge still positive at three times the half-spread;
    - then the holdout: mean edge above zero and positive on more than half the funds.
- **Reported, never judged:** the drawdown with open lots marked at the bid, the longest open lot,
  the most capital tied up, buy-and-hold, the share of lots sold the session they were bought, the
  group's terms (lots sold within 18 days, lots open past 18 days), each arm by year, and the same
  replay on item 26's hourly bars over their span.
- **Rival explanations, each with its check:**
  - *A bull market, not a signal:* the random-entry control, same lots a year, same exits.
  - *Leverage:* reported per fund; the equity-index and commodity funds are listed apart, as in
    item 26.
  - *A few funds:* the sign count across funds.
  - *One era:* both design halves must agree; the holdout holds 2022 and the 2024-2025 falls.
  - *Costs:* the check at three times the half-spread.
  - *Four arms, one lucky:* Holm across the four.
  - *The bar path:* the nearer-extreme order and the no-same-bar rule are fixed here; the hourly
    replay is reported beside it.
- **Declared limits:** one-minute trade bars stand in for quotes, with a fixed half-cent half-spread
  (paper's funds trade a cent wide; a thin fund's real spread is wider, which the cost check
  bounds); a touch inside a minute that the bar's range shows but no quote would have filled at is
  counted as filled; no overnight session (tastytrade's equity day only); survivors only (funds that
  exist today); dividends ignored, as item 26; after a split, a lot's sale and mark are put back
  in its own buy terms (the same dollars), so its share count and fees stay the buy's.
- **Expected, recorded before the run:** a fail, like item 26. Same-session round trips should lift
  every arm a little, but the result is set by lots stuck for years in long falls, which the minute
  does not change.
- **Data:** `scripts/fetch_minute_bars.py` (Alpaca's free market-data API: the consolidated tape
  from 2016, extended hours, unadjusted; the user's own key in the OS keyring) into
  `~/.cherrypick/data/research/item95/`, never the repo. The replay is
  `packages/backtest/scripts/share_ladder_item95.py`, a pure function of those files, item 26's
  daily bars and the bill, run as a research-queue chain. It imports `cherrypick.ladder.rules`, which
  is pure (it imports `core.fees` alone), so backtest's CI job installs ladder. A test replays the
  paper ledger's recorded ticks through the replay and requires paper's own lots (run where the
  ledger exists). Results stay in that folder; this plan records the verdict.
- **Clarified 2026-11-19, after the declaration merged and before any run: raw prices.** The
  first fetched month (SOXL, January 2016), checked only for its price scale against the daily
  series, showed split-adjusted prices near $1.70 where the fund traded near $26. Paper trades raw
  prices, and the rule's cent roundings, the half-cent spread, whole-share sizing and per-share
  fees are only right at those. So the replay runs on unadjusted bars:
  - **Prices:** Alpaca's unadjusted minute bars. Each session's factor is every later split's
    ratio multiplied (item 26's split events), its raw daily close the adjusted close times that.
  - **The reference close** is the previous close as the exchange posts it on the session: the
    previous raw close, divided by the ratio on a split's own ex-date.
  - **Across a split** a held lot's target is restated at the ratio (rounded up to the cent), and
    `chain`'s last lot is carried at the ratio, as a broker restates resting orders.
  - **The daily guard** compares each session's last regular-hours minute with its raw daily close.
- **Decides:**
  - **A pass:** a proposal to make the passing arm paper's default and to size a live pilot from its
    drawdown and longest open lot. Nothing changes in the running module without the user and a
    declared boundary.
  - **A fail or no verdict:** paper keeps running all four arms as it is; its console tab keeps
    saying the rule is not a tested edge.

### 96. The ladder's paper arms with overnight hours, 2024-09 on

Declared 2026-11-19, before any overnight bar was fetched for it. The source is the user: Alpaca's
free data includes Blue Ocean's overnight session (20:00 to 04:00 ET), and a probe that night found
it serves SOXL and TQQQ from the night of 2024-09-19, thin at first (about a third of a night's
minutes) and nearly every minute by 2026. The probe counted bars and printed one minute's prices;
nothing was measured. tastytrade lets TQQQ trade overnight and not SOXL, so the paper module trades
08:15 to 20:00 only.

- **Question:** would the paper ladder's arms make more if they could also trade the overnight
  session and the pre-market (from 20:00 the evening before to 08:15), over the same sessions?
- **Where the edge would live:** **access**: a fund that falls 7% overnight and recovers before
  08:15 gives a lot the paper hours never see, and a lot's target can be reached overnight. Against
  it: overnight prices are thin and wide, and the same dips can go further after the open.
- **The replay is item 95's, copied** (`share_ladder_item95.py`'s tape, fills, exits, splits and
  money, as the backtest package asks: a study keeps its own copy). Each arm runs twice over the
  same sessions:
  - **paper hours:** the day bars from 08:15 to 20:00, item 95's replay exactly;
  - **all hours:** the session's overnight bars (20:00 the evening before to 04:00), then its day
    bars from 04:00 to 20:00.
  - An overnight bar from 20:00 on day d belongs to the next trading day after d; one before 04:00
    on day d to the first trading day on or after d. Its reference is that session's, the previous
    close.
- **Arms:** paper's four; **judged: `session` only** (the group's rule). The others are reported.
- **Funds:** item 26's 17. A fund is judged only with overnight bars on at least half the window's
  sessions; the rest are reported and listed.
- **Window:** sessions from 2024-09-20 (the first with an overnight session before it) through the
  last whole month in both stores. Too short to split, so **a pass is provisional**: it would lead
  to a paper arm on TQQQ (the one fund tastytrade trades overnight), not to a change.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the kit's bars** on the all-hours `session` arm, one row per entry session across
    the judged funds: capital t ≥ 2.0 over the 3-month bill on the cost; tail 10,000 draws, seed
    96, the sample's own rows a year; delta not applicable (a share lot); no split; fewer than 60
    rows is no verdict.
  - **`PAIRED_RULE`, the hours' own test:** per judged fund, the `session` arm's net as a % of the
    fund's budget a year in all hours less the same in paper hours. Mean above zero with a
    one-sided t above 2.0, positive on more than half the funds, and still positive at three times
    the half-spread. Fewer than 8 judged funds, or 60 all-hours lots, is no verdict.
- **Reported, never judged:** all four arms both ways per fund; lots by where they were bought
  (night, pre-market, day); the share sold the session they were bought; each fund's overnight
  coverage.
- **Rival explanations, each with its check:**
  - *More hours, more lots, more of the same:* the comparison is per fund over the same sessions,
    and the capital bar asks whether the lots earn over the bill at all.
  - *Thin overnight prints:* the cost check at three times the half-spread; coverage reported.
  - *One fund:* the sign count; a fund with thin coverage is not judged.
- **Declared limits:** a hypothetical: no broker in this suite trades SOXL overnight, and Blue
  Ocean's prints stand in for the overnight market; item 95's limits (trade bars for quotes, a
  fixed half-spread, survivors, dividends ignored) apply; two years hold few falls.
- **Expected, recorded before the run:** no verdict or a fail. Few judged funds and few lots, and a
  7% overnight fall that recovers before 08:15 is rare.
- **Data:** `scripts/fetch_minute_bars.py fetch --feed boats` into
  `~/.cherrypick/data/research/item96/overnight_bars.db`, and item 95's day bars. The replay is
  `packages/backtest/scripts/share_ladder_item96.py`, run as a research-queue chain. Results stay
  under `~/.cherrypick/data/research/item96/`; this plan records the verdict.
- **Decides:**
  - **A pass (provisional):** a proposal for an overnight paper arm on TQQQ, to check forward.
  - **A fail or no verdict:** the ladder keeps paper's hours.

### 97. A 30-minute breakdown below the prior session's low, sold as a same-day SPX call spread

Declared 2026-11-20, before any outcome of it is computed. The rule comes from a product video that
mined published trading videos for signal rules and ran each through its own backtester at many
widths and bar sizes, with no split and no control. This rule was the top of one channel's list
when sorted by return on drawdown, then shown again with three filters added after its results
were seen. Only the raw rule is declared here; the three filters are not part of it. The
source is not named here, and nothing of its data is. It is an **`indicator-rule`** item, as 83,
88, 89 and 90 are; the nearest failures are 90 (two published signal entries on SPX 0DTE) and 4
(an intraday trend side).

- **Question:** does selling a same-day SPX call spread when a 30-minute bar breaks below the
  previous session's low earn after costs, and does it beat the same spread sold at a random time
  on a random session?
- **The rule as stated:** on 30-minute bars, the close crosses below the previous session's low by
  0.03% more, while the 3-bar rate of change is below zero and the close is below the 20-bar EMA; no
  entry after 15:00 ET. Sell a same-day call spread, the short near 0.30 delta, the long $15
  higher, one contract, no profit target. **As read here (`SIGNAL`, `STRUCTURE`):**
  - **Bars:** 30-minute bars from 09:30 cut by `core.signals.from_trail` from the store's one-minute
    samples. The sample at minute m closes the minute ending at m, so a bar closes on the sample at
    its end (the 09:30 bar on 10:00's).
  - **The cross:** the level is the lowest close of the previous session's one-minute samples times
    (1 - 0.0003). It fires on the first bar of the session that closes below it, a session starting
    armed as core's session kinds do; a close back above re-arms it. A cross that fails the rate of
    change or the EMA is spent, as core's `only_when` spends one. The previous session must be the
    trading day before, else the session takes no entry.
  - **ROC and EMA:** the close against the close three bars back, and `core.indicators.ema(20)` on
    the closes, both across sessions. At a session's first cross the three bars before it all closed
    above the level, so the rate of change is below zero by construction, and the EMA binds only when
    sessions before the previous one sat lower. Most firings are therefore the break alone.
  - **Entry:** the firing bar's end minute, entered there (`arm_at`, a one-minute time entry);
    the latest bar ends at 15:00.
- **The replay (`cmd_study` in the script):** the signal is a pure function in the script
  (`firing_minute`), since core's signal language has no rate of change and no margin on a
  prior-session break. The spread is an automation replayed by `cherrypick.automations.driver`, the
  engine paper runs, so strikes, fills, fees and settlement are paper's arithmetic (verdict fill: the
  suite's slippage model; fees from core). Held to settlement, one trade a session.
  - **Data:** the vendor's SPX one-minute store, `SPX-60s.db`, every stored exchange trading day from
    2022-05-16 to 2026-11-20. The store must stay licensed through the run (the script refuses
    otherwise).
  - **Strikes:** the 0.30-delta short is the listed call nearest that delta at the entry minute (the
    store's delta); the long is exactly $15 above, or no trade.
- **What the source leaves unsaid, fixed here:** no exit before settlement; no event skips and no
  day-change or gap filters (the source added those after seeing the results); every weekday.
- **Windows:** one run, cut at **2025-07-01** (design before, holdout from). The holdout part is read
  only after a design pass.
- **The rule, two literals in the script; the arm passes only on both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on the arm's trades: capital, the
    net less the 3-month bill on its buying power (the wing less the credit) over one day, one-sided
    t ≥ 2.0; tail, 10,000 draws, seed 97, the sample's own trades a year; delta, the net less the
    spread's entry delta (from the store's leg deltas) financed on the same capital to the settlement
    price, t ≥ 2.0. Fewer than 150 design trades is no verdict, fewer than 60 in the holdout likewise.
  - **`CONTROL_RULE`, against chance:** the arm's trades against its placebo's per-session means
    (Welch, normal tail). The placebo sells the same spread at a fixed minute drawn from the arm's own
    entry minutes in the same part, 20 draws on **every session of the part**, seed 97, never only
    the sessions the signal fired on. Design: the mean difference above zero at one-sided t ≥ 2.0 and
    above zero in each design half (split 2024-01-01); then, after a design pass, the holdout
    difference above zero. Floors as `RULE`'s.
- **Reported, never judged:** every year; the source's own window (2023-01-01 on) at the verdict fill
  and at the mid; the sessions before it; exits by kind; fees and slippage; sessions, firings and
  entries; each session's skip reason; entry minutes by part; the placebo's own summary.
- **Rival explanations, each with its check:**
  - *It is the time of day (0DTE decay differs by hour):* the placebo draws its minute from the arm's
    own entry minutes.
  - *It is the structure, whatever the trigger:* the placebo keeps the spread and its exit.
  - *It is the sample's drift (a bearish spread in a rising market loses, a falling year flatters
    it):* the delta bar against the spread's own financed delta, and every year reported.
  - *It is the source's selection (the best of a very large list):* only the raw rule is judged, on
    a split fixed here, against a placebo; the pre-2023 sessions sit outside the source's window and
    are reported apart.
- **Declared limits:** one-minute samples, so the previous session's low is its lowest one-minute
  close, not its true low, and a bar's high and low are its minutes' closes; the store has no 09:30
  print, so the first bar opens on 09:31; a 0.30-delta strike reads the store's delta; the placebo's
  Welch t treats sessions as independent; no filters or event skips, so a verdict is on the raw rule,
  not on the source's filtered version.
- **Data and results:** `packages/backtest/scripts/breakdown_call_spread_item97.py`, queued with
  `run.py queue-chain` (`item97/smoke`, then `item97/study`). Results stay under
  `~/.cherrypick/data/backtest/results/research/item97/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** propose it as an automation in its own group, off, with a `forward` block declared
    before it trades.
  - **A fail or no verdict:** the raw breakdown rule does not earn on SPX 0DTE after costs, or does
    no better than the same spread at a random time. Nothing is built; the record stays under
    `indicator-rule`, and the source's filtered version is not tested (its filters were chosen on its
    own results).

### 98. A published SPX 0DTE condor: $60 out with $15 wings at 10:30, kept to a filtered day and out at 75%

Declared 2026-11-20, before any outcome of it is computed. The rule comes from a community bot
template posted 2026-11-19, built and tuned on another backtester. The source is not named here,
and nothing of its data is. Its own backtest is 91 trades, and every setting was chosen on them:
the VIX band, the two move filters, the credit floor, the two event skips (the best of seven
combinations tried), no stop (the best of four) and the 75% target (the best of five, chosen
because it closed one losing day before a late reversal). The source says itself that the result
needs testing out of sample. It is an **`entry-filter`** item. `--similar` names nothing rejected;
item 90's `adx-condor` sold a same-day condor on the same store with another trigger. The suite's
new `open_change_pct` gate (#1346) builds the one filter the engine lacked, so the verdict also says
whether this template is worth an automation.

- **Question:** does the condor as stated earn after costs on SPX same-day options, and do its filters
  pick better days than the ones they skip?
- **The rule as stated (`ic60`):** every weekday at 10:30 ET, sell a same-day SPX iron condor, the
  shorts about 60 points either side of spot (the listed strike nearest), $15 wings, one contract.
  - **Enter only when:** VIX is 17 to 30; SPX is no more than 1% above the previous close; SPX is
    between 1.25% below and level with today's open; the credit is at least 6% of the risk (reward
    to risk at the mid).
  - **Skip:** the last trading day of the month and the manufacturing PMI day.
  - **Exit:** at 75% of the credit, else held to settlement; no stop.
- **The replay (`ARMS`, `cmd_study` in the script):** three automations replayed by
  `cherrypick.automations.driver`, the engine paper runs, so entries, gates, fills, fees and
  settlement are paper's arithmetic (verdict fill: the suite's slippage model; fees from core).
  - **`ic60`:** the rule as stated. The only arm judged.
  - **`ic60-every-day`:** the same structure, credit floor and exit on every session, with no
    market filter and no event skip. Its trades on the sessions `ic60` did not enter are the
    skipped days.
  - **`ic60-hold`:** `ic60` held to settlement. Reported only, the source's own comparison.
  - **Data:** the vendor's SPX one-minute store, `SPX-60s.db`, every stored exchange trading day from
    2022-05-16 to 2026-11-13, the last session stored with its deltas. The store must stay licensed
    through the run (the script refuses otherwise).
  - **Readings:** VIX is the store's at the entry minute; the previous close is the store's; the open
    is the first spot at or after 09:30, which on this store is the 09:31 sample, as paper takes it;
    the event days are the automations calendar's (`MonthEnd`, `PMI-Mfg`).
- **What the source leaves unsaid, fixed here:** a long leg exactly 15 points from its short or no
  trade; one trade a session; its open is its own platform's opening print, ours the 09:31 sample
  (item 75's parity run found the two a few points apart on most days).
- **Windows:** one run, cut at **2025-07-01** (design before, holdout from). The holdout part is read only
  after a design pass. The source's window is not stated and its trades include 2025, so no part of
  ours can be assumed outside its tuning: the split guards our own reading, and a pass is checked
  forward before anything trades.
- **Counted before declaring, from spot, the open, the previous close, VIX and the calendar only (no
  option price, no outcome):** the sessions the market filters and event skips keep, on each side of
  the candidate splits (counts in the local `item98/counts.md`). Those counts set the split and the
  floors: at 2025-07-01 the usual 150 design trades would leave too few, and the credit floor, which
  reads option prices and was not counted, can only cut them further. The floors are 100 design
  trades (the kit's least for its tail bar) and 50 in the holdout.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`) on `ic60`'s trades, one a session:
    capital, the net less the 3-month bill on its buying power (the widest wing less the credit) over
    one day, one-sided t ≥ 2.0; tail, 10,000 draws, seed 98, the sample's own trades a year; delta,
    the net less the structure's entry delta (from the store's leg deltas) financed on the same
    capital to the settlement price, t ≥ 2.0. Fewer than 100 design trades is no verdict, fewer than
    50 in the holdout likewise.
  - **`FILTER_RULE`, the filters against the days they skip:** `ic60`'s trades against
    `ic60-every-day`'s trades on the sessions `ic60` did not enter (Welch, normal tail). Design: the
    mean difference above zero at one-sided t ≥ 2.0 and above zero in each design half (split
    2023-10-01); then, after a design pass, the holdout difference above zero. Floors as `RULE`'s, on
    `ic60`'s trades.
- **Reported, never judged:** per arm, every year; the design part at the verdict fill and at the mid
  (the source's basis); exits by kind; fees and slippage; each session's last reason (a filter, an
  event, the credit floor, no quote); the skipped days' own summary; `ic60-hold` beside `ic60`.
- **Rival explanations, each with its check:**
  - *It is the structure, whatever the day:* `FILTER_RULE` against the same structure on the days
    the filters skip.
  - *It is the source's tuning on its own trades:* only the stated rule is judged, on our store and
    fills, cut at a declared split, and a pass goes forward before it trades.
  - *It is the one avoided loss:* the hold arm reported beside it; the verdict reads the stated
    target over every session, not one day.
  - *It is the sample's drift:* the delta bar against the structure's own financed delta, and every
    year reported.
  - *It is mid fills:* the verdict reads the suite's slippage; the mid is reported beside it.
- **Declared limits:** one-minute samples (a target touched inside a minute is seen at its close);
  no 09:30 print, so the open is the 09:31 sample; the store's VIX at the minute; the event calendar's
  rule days for PMI (the first trading day of the month); the Welch t treats sessions as
  independent; no stop, as stated, so a single day can lose the whole width less the credit.
- **Expected, recorded before the run:** a fail. A condor this far out collects little, a 75% target
  gives up the tail of each winner, and seven settings chosen on 91 trades rarely survive a new
  sample.
- **Data and results:** `packages/backtest/scripts/filtered_condor_item98.py`, queued with
  `run.py queue-chain` (`item98/smoke`, then `item98/study`). Results stay under
  `~/.cherrypick/data/backtest/results/research/item98/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** propose it as an automation in its own group, off, with a `forward` block declared
    before it trades.
  - **A fail or no verdict:** the template does not earn on SPX 0DTE after costs, or its filters pick
    no better days than they skip. Nothing is built; the record stays under `entry-filter`.

### 99. A double calendar across an earnings report, its strikes a declared share of the report's expected move

Declared 2026-11-20, before any of its trades is priced and before any of its chains is fetched. Source:
the user, after reading the retired `double_calendar` paper book's rows. That book sold the front
expiry's call and put at the strikes nearest spot ± the full expected move (0.85 × the front straddle
then) and bought them in a monthly at least 21 days later. Every exit was on the natural side, the rows
before 2026-10-23 carry the double-charged exit slippage, and three closed on their entry tick. So its
loss says little about the structure. Wide strikes also earn least when the stock does not move, and
closer strikes were never tried. `hypotheses --similar` names items 86 and 87 (an at-the-money earnings
calendar with a far back month, and the same with a lean), both failed. Item 52 is the nearest relative:
its arms B1 and B2 held a report weekly against the next monthly at the reaction close and failed.
Neither is a double calendar: B1's longs sit inside its shorts and B2's are wings outside them. Items
31, 47 and 54 and the expected-move fly found single-name report premium close to fair at mid. This is
said as a retest of the time-spread family across reports. What is new is the strike distance, the
module's own expiries, and fills at the times the module trades.

- **Question:** does a double calendar entered at the module's 15:40 bar the session before a report,
  short the front expiry and long the module's back month at the same two strikes, earn after costs
  when closed at 10:00 on the reaction morning? Does it earn more than the same position four weeks from
  any report? And at what strike distance, as a share of the report's own expected move?
- **Where the edge would live:** the **term structure around an event**. The front expiry's implied
  volatility holds the whole event in a few days. Once the report is out, the front loses more value
  than a back month holding the same event over more days. **What would falsify it:** the mean net at
  or below zero after costs at every distance; or a positive mean the no-report control earns as well;
  or the back month's implied volatility falling far enough to give back the front's loss.
- **Events:** item 31's list, timing, entry and reaction sessions, imported from its script so the two
  cannot drift. That is Dolt `earnings_calendar` rows with a stated timing, on the 158 names the
  liquidity verdict called tradable on 2026-10-30 (a hindsight label, B11), from 2020-01-22.
  - **Extended:** item 31's `build_events` is run over the same calendar for the names in item 31's
    event list, for reports after item 31's last (2026-07-14) whose reaction session is on or before
    2026-11-20.
  - **Early closes:** an entry session that closes at 13:00 is left out (no 15:40 bar), counted.
- **Expiries, the module's own rule:** item 31's `front_expiry` (the first listed expiry on or after
  the reaction date) and `back_expiry` (the module's `select_back_expiration`: the nearest standard
  monthly at least 21 days after the front, else the nearest expiry that far).
- **The expected move (`EM`):** the earnings module's own definition, `scanner.resolve_expected_move`
  with the event method. Its inputs are the front's at-the-money call and put mids at the entry bar and
  both expiries' at-the-money implied volatilities. The straddle fallback is recorded when the split is
  invalid. Volatilities and the underlying come from the intraday store, computed from the quotes on the
  vendor's current tier (`chaindelta.computed_greeks`, the parity forward for the underlying).
- **The trade (`SPEC`):** one contract per leg.
  - **Strikes:** the call strike is the listed strike nearest spot + k × EM, and the put strike the
    listed strike nearest spot − k × EM.
    - **Quotes:** both strikes must be quoted in both expiries at the entry bar, each leg's spread at
      most **10%** of its mid.
    - **Drops:** a strike more than 0.25 × EM from its target, or not on its own side of spot, drops the
      event from that arm as `strike_off_target`, counted. Five of the paper book's 37 rows landed
      lopsided this way.
  - **Entry:** the 15:40 ET bar of the entry session, at mid less the suite's slippage
    (`fees.slippage_dollars`, an eighth of each leg's spread) per leg, and per-leg fees from
    `cherrypick.core.fees`.
  - **Exit (judged):** the reaction session's 10:00 ET bar, at mid less the same slippage, with the
    closing fees.
    - **Unquoted legs:** a leg with no two-sided quote at 10:00 takes the next bar that has one, up to
      10:30. After that, the trade is closed adversely under item 52's rule (a short bought back at
      intrinsic plus its entry spread, a long sold at the larger of zero and intrinsic less its entry
      spread), counted.
- **Arms (Holm across them):** `k050`, `k075` and `k100`, at k = 0.5, 0.75 and 1.0. The paired
  test's session-bootstrap p is Holm-adjusted across the three arms at 5%. The t bar of 2.4 is above
  Holm's strictest step for three arms (one-sided p 0.017), so it carries the capital bar.
- **The control:** item 31's `control_for` (the same weekday four weeks earlier, then later, then five
  weeks earlier, with no report from three sessions before it through its front expiry).
  - **Pricing:** the same arm on that session's front and back expiries, at the same multiple of that
    session's EM, in at 15:40 and out at 10:00 the next session.
  - **Pairing:** paired per event. An event whose control cannot be priced leaves the paired test and
    is counted.
- **Windows:** one run, cut in three:
  - **design:** entries before 2024-01-01;
  - **holdout:** 2024-01-01 to 2026-07-14, read only after a design pass;
  - **confirmation:** reports after 2026-07-14, the extension above, which no study has read. It is
    read only after a holdout pass.

  `RULE`'s split is 2024-01-01, over the trades entered before 2026-07-15. The confirmation part is
  read by `EVENT_RULE` alone, because the kit's floor would leave it no verdict. Time-halves are split
  at 2022-07-01, and name-halves by `name_half`.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** (`cherrypick.backtest.study.rule`), one row per trade:
    - **Capital:** the net less the 3-month bill on the debit over the hold, one-sided t ≥ 2.4.
    - **Tail:** 10,000 draws, seed 99, a year being the sample's own trades a year.
    - **Delta:** not applicable. The strikes sit either side of spot by the same multiple; the entry
      delta is reported.
    - **Floors:** fewer than 150 design trades in an arm is no verdict, and fewer than 100 holdout
      trades likewise.
  - **`EVENT_RULE`:** on return per dollar of debit, the trade less its control, clustered by entry
    session, one-sided t ≥ 2.4 with the Holm-adjusted p under 0.05.
    - **Design:** the mean must be positive in each design time-half and name-half, at the stress (fees
      1.5×, half the spread, the 15%-of-mid slippage cap lifted, as item 52) and with the best five
      trades removed.
    - **Holdout, after a design pass:** the mean and the paired difference both positive.
    - **Confirmation, after a holdout pass:** the mean net positive at the verdict fill. No t bar: the
      window holds about one and a half report seasons. It can stop a pass but cannot make one.
- **Coverage floor:** before judging, the study writes, per year, the share of planned requests the
  store answers `complete` with their required bar (15:40 at entry, 10:00 on the reaction session).
  The years are entry years, events and controls together. A year under 80% is reported, not judged:
  its trades leave every judged part.
- **Minimum detectable effect:** the plan step computes `planned_mde` from item 52's B1 design trades,
  using the paired return (net less the control's, over the debit), and this item's planned design
  events. It is written to the local plan file before the study runs. A no-verdict result then reads "no edge larger than X".
- **Reported, never judged:**
  - the net by the realised move in EM units (under 0.5, 0.5 to 1, over 1), the measure that read the
    paper book;
  - k = 0.25 and k = 1.25 as the distance's neighbours (`neighbourhood`), a plateau or a lone peak;
  - other exits: the reaction session's 09:45 bar (the paper book's), its 15:55 bar, and the next
    session's 15:55 bar;
  - the natural fill (shorts at the ask and longs at the bid, both ways), the worst case beside the
    verdict, and mid fills;
  - the call calendar and the put calendar on their own;
  - the paper book's own strikes (k = 1 on 0.85 × the front straddle);
  - the back month's implied-volatility change from entry to the exit bar;
  - each year, each name-half, and skips by reason.
- **Rival explanations, each with its check:**
  - *Ordinary calendar decay, not the report:* the paired control.
  - *The back month falls with the front:* its reported implied-volatility change, and the paired
    test, which nets it.
  - *Costs on four single-name legs:* the verdict fill, the 10% spread limit, the stress a pass must
    survive, and the natural fill reported.
  - *A distance picked after the fact:* three declared arms under Holm, the neighbours reported and
    never re-chosen, and a confirmation window no study has read.
  - *A few quiet reports carry it:* the best five removed, both time-halves and both name-halves.
- **Declared limits (B11):**
  - **Universe:** the hindsight universe; there is no history of the liquidity verdict to rebuild it
    as it stood.
  - **Bars:** five-minute bars, so the fill is the bar's quote.
  - **Greeks:** implied volatilities and deltas are computed from quotes, and the underlying is the
    parity forward.
  - **Assignment:** early assignment is not modelled (the judged exit is before the front expires).
  - **Management:** none is modelled (the module's profit target, stop and leg stop); a pass is
    checked on paper with them.
  - **Confirmation window:** about one and a half seasons.
- **Expected, recorded before the run:** a fail. Items 52 and 86 and the paper book all lost with
  these structures or on these names. The open question is whether closer strikes and fills at the
  module's own times change it.
- **Data:** item 31's intraday chain store (`intraday_chains.db`), fetched through
  `fetch-intraday-chains` at item 31's 5-minute interval, under the vendor's current tier (quotes
  only, two workers or fewer).
  - **Windows:** item 31's request windows, both expiries, strikes within 30 either side of the
    money:
    - 15:35 to 15:50 on the entry session, for every event and every control;
    - 09:40 to 15:55 on the reaction session (`later_window`, so it ends earlier on a short day), for
      every event and every control;
    - the same window on the session after the reaction, for events only (the next-session reading).
  - **What is fetched:** the plan step writes the request file, newest events first; the fetch skips
    what the store already answers. Its first 200 requests also go to a sample file, which the
    `fetch-sample` row fetches. The smoke reads that sample and times the fetch before the full fetch
    runs.
- **Script and results:** `packages/backtest/scripts/earnings_double_calendar_item99.py plan|study`, queued with
  `run.py queue-chain` (`item99/plan`, `fetch-sample`, `smoke`, `fetch`, `study`). The chain runs
  behind the full-set fetch. Results stay under
  `~/.cherrypick/data/backtest/results/research/item99/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **An arm passes all three parts:** propose returning `double_calendar` to the earnings
    `strat_test` books at a declared boundary. It would carry the passing k, the event expected move,
    mid exits, the 10% spread limit and the strike check above, with a `forward` block declared before
    it trades.
  - **Every arm fails or no verdict:** double calendars across a report are closed at every strike
    distance tested, at the module's own times. The time-spread family stays closed for single-name
    earnings, and the work on defined-risk short vol turns to single-expiry structures.

### 100. Open price gaps on the index funds: filled more often than any level the same distance away?

Declared 2026-11-21, before any outcome of it is computed. The claim comes from a community chart
post: "gaps do get backfilled more than not", used to call the Nasdaq's remaining April gap the
likely floor for the coming week. Gap edges are already drawn as levels by
`cherrypick.technicals.levels` (`GapEdge`, reproduced from the vendor's charts), with no test behind
them. `cherrypick hypotheses --similar` names no look-alike. It is a **`gap-fill`** item, and the
nearest failures are 12 (GEX levels) and 80 (a level read from the prior day's profile).

- **Question:** does price trade back to an open gap's edge within 20 sessions more often than it
  reaches a level the same number of volatility units away, in the same direction, from a session
  with no gap?
- **This is a forecast, not a trade.** A pass says gap edges carry information about where price
  goes; it trades nothing, so the three bars do not apply, and the rule is a forecast rule
  (`FORECAST_RULE` in the script). Any use of it (a level that gates or places an entry) is a later
  item, declared on the three bars before it runs.
- **Why a plain fill rate says nothing:** most gaps are small and close to price, and price wanders,
  so most levels near price are reached sooner or later. The raw share of gaps filled is high
  whether or not gaps matter. The question is whether a gap's edge is reached more often than any
  other level as close.
- **Mechanism:** the claim is that the sessions a gap skipped left orders unfilled at those prices,
  which pull price back. The rival is that a gap's edge is one more level near price and gets hit
  exactly as often as its distance and the fund's volatility say.
- **Data:** daily bars (high, low, close, at traded prices, not adjusted) for QQQ, SPY, IWM and DIA
  in the technicals history store (`history.db`), every stored session from 2011-01-03 through
  2026-11-20, read once and pinned by its fingerprint (sessions per fund and a hash of the dates).
  Nothing is fetched. The poster's chart is the Nasdaq Composite, whose stored history starts in
  2021. QQQ is its traded stand-in, and the other three show whether any effect is the Nasdaq's
  alone.
- **The events:** session t of a fund is an **up gap** when its low is above the prior session's
  high by at least 0.1% (`min_gap`), and a **down gap** when its high is below the prior low by at
  least 0.1%. The edge is the prior session's high (up) or low (down). It is **filled** when any of
  the next 20 sessions (`horizon`) trades to it: a low at or under the edge after an up gap, a high
  at or over it after a down gap.
- **The distance:** z = ln(close_t ÷ edge) for an up gap (ln(edge ÷ close_t) for a down gap), over
  σ_t, the standard deviation of the 20 daily log close-to-close returns ending at t. Everything is
  known at t's close.
- **The baseline:** every session of the same fund in the same part that is not a gap session.
  For each one, the furthest the next 20 sessions went below its close (for up gaps) or above it (for
  down gaps), in units of its own σ. An event's baseline is the share of those sessions whose
  excursion reached the event's z. The statistic, `excess_fill`, is the events' mean of
  (filled − baseline), pooled over the four funds and both directions.
- **Rows dropped:** a session without 20 prior returns or 20 sessions after it, or with a calendar
  hole of more than five days anywhere in that span. The last 20 sessions have no horizon, so this
  week's gaps are not in the sample.
- **Windows:** one run, cut at **2022-01-01** (design before, holdout from). The holdout part is
  read only after a design pass. Its baseline is drawn from holdout sessions alone.
- **The rule (`FORECAST_RULE`):**
  - **Design:** `excess_fill` at least 0.05 (five points; less is real but too small to place a
    level by), with a one-sided t of 2 or more. Its standard error comes from a stationary block
    bootstrap over trading dates (mean block 20 sessions, 10,000 draws, seed 100), every fund's row
    on a drawn date coming with it, events and baseline sessions alike. It must also be positive in
    each design half (split 2016-07-01). Fewer than 400 design events is no verdict.
  - **Holdout:** `excess_fill` above zero. Fewer than 150 holdout events makes a pass provisional.
- **Minimum detectable effect:** about 1,100 design events, many on the same days across the four
  funds and overlapping within 20 sessions. A standard error near 0.025 is assumed, so the design
  detects about five points at the t bar, matching the floor. The run reports the measured standard
  error. A fail reads "no excess of about that size", not "no effect".
- **Reported, never judged:** horizons of 5 and 60 sessions; minimum gaps of 0.25% and 0.5%; each
  fund; up and down gaps apart; a same-move baseline (non-gap sessions whose own move was at least
  one σ in the gap's direction, so the gap is set against a strong day without a gap); without gaps
  on ex-dividend sessions; the raw fill rate and the mean baseline beside the excess; events by year.
- **Rival explanations, each with its check:**
  - *Gaps are close to price:* the baseline is matched on distance in σ units.
  - *Gaps come in volatile spells:* σ is each session's own trailing 20-day figure.
  - *Price drifts up, so levels below are reached less often:* the baseline keeps the event's
    direction.
  - *It is the big move, not the gap:* the same-move baseline is reported.
  - *It is one regime:* both design halves must agree, and the holdout is read apart.
  - *It is one fund:* each fund is reported.
  - *Dividends make down gaps:* reported without ex-dividend sessions.
- **Declared limits:** daily bars only, so a fill is any touch of the edge within a session, not a
  close through it. Prices are as traded, so an ex-dividend drop counts as a move. The study measures
  a gap from the session it forms. A gap that has sat open for months and is then approached (the
  post's case) is a narrower question, not asked here. The four funds are strongly correlated, so
  they are not four samples. That is why the bootstrap draws dates, not rows.
- **Data and results:** `packages/backtest/scripts/gap_fill_item100.py study`, queued with
  `run.py queue-chain` as `item100/study`. The bars are personal-use public data, and results stay
  under `~/.cherrypick/data/backtest/results/research/item100/`. This plan records the verdict
  without figures, as for every item.
- **Decides:**
  - **A pass:** gap edges are information about where price goes. They stay in the technicals
    levels, and a later item, declared on the three bars, can test one as an entry or a target.
  - **A fail or no verdict:** a gap's edge is reached as often as any level that far away, and
    "the gap will fill" adds nothing to distance and volatility. Gap edges stay on the charts as
    drawn levels with no claim attached. A proposal to drop them from `levels` is a separate change.

### 102. The ladder's stuck lots: a ratio call spread that lowers the price the lot needs, opened for about no debit

Declared 2026-11-21, before any option quote for it is read: the smoke run on the plan printed counts of
lots and waits only, no net, difference or verdict. **Item 76's sibling**, same lots, same hospital, same
baseline, with a ratio call spread in place of item 76's covered call. `cherrypick hypotheses --similar`
names no look-alike (the nearest rows are 76, which failed, and 29, which failed on crossing costs), so
this is not a retest of either: the structure is new.

- **Question:** once a ladder lot has been open 18 days, does a stock repair, a ratio call spread opened for
  about no net debit (buy one call, sell two calls at a higher strike), get the lot out better than holding
  it for its +4% target, after costs?
- **What the repair is:** the lot's 100 shares, one long call at K1 and two short calls at K2 above it. One
  short call is covered by the shares. Past K2 the shares are called away at K2 and the other short call
  meets the long one, a vertical that pays K2 - K1, so the lot ends at 2 x K2 - K1 a share whatever the
  close. Between the strikes the long call's intrinsic is cash on top of the shares. The two short calls
  fund the long one, so the structure costs about nothing to open. It lowers the price the lot must reach
  to break even, because the long call earns from K1 on, at the price of every gain above K2.
- **Where the edge would live:** in **premium**, not a signal. The short calls are sold richer than the long
  call is bought (the skew of a leveraged fund's calls, the wider the further out), so two of them pay for
  one nearer the money, and the lot's gain starts at K1 instead of at its cost. Against that: it caps the
  sharp rebound that is a stuck lot's way out, and item 76 found the covered call, one contract crossing
  one spread, no better than holding. **This structure crosses three contracts** (the long call's ask and
  the two short calls' bids, a fourth and fifth fee on every leg), and item 29 found that crossing costs
  decide this kind of question, so the cost of getting in and out is the first thing it has to beat.
- **Names, lots, hospital, expiry, baseline:** item 76's, copied. SOXL and TQQQ; item 26's `once` at a cap
  of 3 lots a name, 100 shares a lot, a lot at 93% of the previous close, filled on daily bars, 0.05% a side
  on shares; every arm judges the same lots. The hospital is the first close 18 or more calendar days after
  the buy at which the lot is still open. The expiry is 35 to 60 calendar days out nearest 45 (the earlier
  on a tie). The baseline is `hold`, the lot with no options, exited as item 26 exits it.
  **Reported beside, unjudged:** item 76's `breakeven` covered call and item 27's `decay`, on the same lots.
- **The repair, per unit** (one unit a lot, opened at the hospital close and again at each expiry that does
  not end the lot, held to its expiry, never closed early). Strikes are read among calls quoted on both
  sides at the sale's close C and the lot's cost P a share. The net debit is ask(K1) - 2 x bid(K2), a
  share, and `max_debit` is **$0.05 a share** (a credit qualifies):
  - **`repair-atm`:** K1 the strike nearest C (the lower on a tie); K2 the **highest** strike above K1 whose
    bid is above zero and whose net debit is at most `max_debit`. Past that strike the two short calls no
    longer pay for the long one.
  - **`repair-cost`:** K2 the strike nearest P among those over C (the lower on a tie), its bid above zero;
    K1 the **lowest** strike under K2 whose net debit is at most `max_debit`.
  - **Why highest and lowest, not the opposite ends.** The request was the lowest K2 and the highest K1
    that keep the net inside the bound. Those picks sit at the other end of the bound: the net improves as
    K2 falls toward K1 and as K1 rises toward K2, so they choose the narrowest spread beside the money,
    opened for a large credit, which is a different structure and not the one "opened for about zero" names.
    The picks above are the ones that spend the whole bound, so the net is the smallest the bound allows.
    This is the refinement the declaration makes, written here before any quote is read.
  - None qualifies, or no chain for the session, and the lot waits for the next session, counted. While it
    waits the lot holds no option and is the baseline's lot: it sells where `hold` sells it, if that falls
    in the wait.
- **At each expiry,** at the close S:
  - **S at or over K2:** the lot ends, the shares going at K2 (0.05% on them) and the vertical settled at
    its intrinsic, K2 - K1.
  - **S under K2:** the shares stay. The long call's intrinsic (S - K1 between the strikes, nothing under
    K1) is cash banked on the lot, the short calls expire. Then the lot ends, sold at the close, if S plus
    the cash banked on the lot (every unit's net credit or debit at the natural fills, and the intrinsic
    settled, gross of fees) reaches 104% of P; otherwise a new unit is opened at that close. This holds under
    K1 as well, where the options expire and the unit is reopened unless the sale test is met.
  - The expiry falls on a non-session, a split, the window's end: item 76's rules. An expiry that is not a
    session ends at the last session before it; a split ex-date inside a unit's life closes it at the
    session before (shorts at the ask, the long call at the bid) and the next unit is opened on the
    ex-date session on the post-split chain; a unit open at the window's last session is closed there the
    same way, and the lot's shares marked at that close with no exit cost, as item 26 marks.
- **Measured,** per hospital lot: the arm's whole-lot net (shares, options, fees, settlement) less `hold`'s,
  in dollars per 100 shares. Reported beside: hospital days and capital-days against `hold`'s, the net
  credit banked, how many lots end under their cost (the shares called away with every credit banked still
  short of cost), the rebound given up (lots where `hold` sold above the strike that ended the arm), the
  waits and skipped sessions, the worst lot, and the lots' ends by kind.
- **Costs:** the verdict is at the natural, the long call at its ask and each short call at its bid; the
  mid is reported only. Fees are the suite's tastytrade schedule (`cherrypick.core.fees`): $1.00 a
  contract to open, the exchange and regulatory fees on every contract, no commission to close, and the
  settlement fee ($5) for each distinct in-the-money option symbol at an expiry (two above K2, one between
  the strikes, none under K1). Shares pay item 26's 0.05% a side.
- **One run, one split.** The study replays the ladder once, 2016-05-02 to the last session both names'
  bars hold when `plan` runs (recorded in the plan file), each lot followed to its end or the window's. A
  lot belongs to the part holding its **buy session**:
  - **Design:** lots bought before **2025-01-01**.
  - **Holdout:** lots bought from 2025-01-01, counting only after a design pass.
  - Item 76 ran its holdout as a second ladder started on 2025-01-02. One run keeps a lot open across the
    seam open; the lots in both windows are otherwise the same.
- **The rule (`RULE` and `EXTRA_RULE` in the script),** per judged arm, the paired difference being one
  observation per lot:
  - **Design:** the kit's capital bar on the paired difference (the difference less the bill on the lot's
    cost over the days the arm holds that capital beyond or short of `hold`): mean above zero with a
    one-sided t of 2 or more; fewer than **30** hospital lots in the design part is no verdict.
  - Also positive in each time-half of the design part (lots bought before and from **2020-09-01**, item 76's
    midpoint, fixed) and on each name; still positive with option fees at 1.5x and every option sold $0.05
    under the bid and bought $0.05 over the ask (the stress reprices the natural's path and does not re-pick
    strikes); and **Holm across the two judged arms** at 0.05 on the design's one-sided p.
  - **Holdout:** the mean paired difference above zero; fewer than **10** lots is no verdict.
  - **The tail bar is declared not applicable,** and the delta bar off. The tail bar bootstraps drawdown
    and needs 100 trades (`killcriteria.MIN_EVIDENCE`); the planned sample is about 60 lots, so it could
    never judge, and a rule that cannot pass says nothing. The worst lot of each arm and of `hold` is
    reported instead. The delta bar is off because the baseline holds the same shares: their delta is in
    both sides of the pair, and the options' own delta is what the pairing tests.
  - A pass needs every check; the result file carries the kit's verdict block (`verdict` per arm).
- **Rival explanations, each with its check:**
  - *A bull market lifting every stuck lot:* each arm is paired with `hold` on the same lot, whose drift is
    in both.
  - *Costs read too kindly:* the verdict is at the natural, with a 1.5x-fee, $0.05-a-leg stress that must
    still be positive; the mid is reported only.
  - *One volatility regime:* the design holds 2018, 2020 and 2022's falls; both halves must agree.
  - *One name:* positive on SOXL and on TQQQ.
  - *A structure that is only less exposure:* a repair sells upside, so it wins when the stock keeps
    falling and loses when it rebounds. The rebound given up, the hospital days and the lots ending under
    cost are reported for every arm, and the halves must agree.
  - *Two arms, one lucky:* Holm across the two.
  - *Waiting made the difference:* a lot with no qualifying strike is the baseline's lot while it waits;
    the waits and skipped sessions are counted per arm.
- **Minimum detectable effect (B12):** from the design part's own spread of paired differences, recorded in
  the local result before the holdout is read.
- **Declared limits (B11):** end-of-day quotes only, so a unit is opened at the close and settled at the
  expiry's close. Early assignment is not modelled: a short call in the money before its expiry, as the
  stock goes ex-dividend, is the real risk of the second short call (these funds pay small distributions,
  ignored). Past K2 that second short call is uncovered until it meets the long call, so the position's
  worst case is bounded only because both are held to the same expiry; the buying power an uncovered short
  call needs is not charged beyond the bill on the lot's capital. A lot open at the window's end is
  marked. How many lots wait, and how long, is reported per arm. The two names are two stocks, and the
  tradable list is a hindsight pick (item 26's).
- **Data:** ThetaData end-of-day chains for SOXL and TQQQ, read through `Inputs` from the paths the plan
  step writes. **Item 76's stored chains, with other studies' on the same names, already hold most of the
  requested sessions,** and a stored session holds the whole chain the vendor listed, so strikes up to a
  deep lot's cost are there wherever the vendor listed them. The plan requests what they do not cover (the
  sessions a wait moves a sale to, and the lots item 76's separate holdout ladder did not open); the fetch
  skips every session the store already holds. A request outside the plan is refused and counted as no
  chain. Results are derived from licensed data and stay under
  `~/.cherrypick/data/backtest/results/research/item102/`; this plan records the verdict without figures.
- **Run:** `packages/backtest/scripts/ladder_repair_item102.py`, queued with `run.py queue-chain` as
  `item102/plan`, `fetch-sample`, `smoke`, `fetch-chains` and `study`; progress is reported overall and per
  name through `cherrypick.core.progress`.
- **Decides:**
  - **A pass:** the passing arm becomes a hospital arm in the `ladder` module, paper first, at 100-share
    lots, with its forward check declared before it trades; the lot size is the user's call.
  - **A fail or no verdict:** the module keeps counting the hospital and opens no options, as after item 76.

### 101. The wheel as a public webinar teaches it, against owning the same shares: a put, then cost-strike calls, never rolled

Declared 2026-11-21, before any outcome of it is computed. The recipe is a public options webinar's
(the source is not named here): sell a cash-secured put, and if it is assigned, sell calls only at or
above what the shares effectively cost, never roll, and start again after a call-away. Our studies so
far tested the parts of it on their own: the 10-19 short-put sweep (30 DTE worse than 45-60, edge
beyond the delta-equivalent stock about nothing), the covered-call delta study (the overlay loses to
holding, worst on high-momentum names), the 10-23 income confirmation (no tested put edge), item 25
(the put's expiry and management, which left the calls out on purpose) and item 76 (the cost-strike
`breakeven` call rule failed on the ladder's stuck lots). Nobody has run the cycle as one thing.
`cherrypick hypotheses --similar` finds no look-alike on these tags; the nearest failures are 25, 70,
76 and 92, and this one **retests their parts together, said out loud**.

- **Question:** does the wheel, run as the webinar teaches it, beat simply owning the same 100 shares
  over the same days, after costs?
- **Where the edge would live:** in **premium**, the variance premium on the put and then on the call,
  and in being paid to wait for a price. Against it, and the prior is low: the put is delta-equivalent
  stock and its premium has measured about the drift it gives away; the call caps the rebound that is
  a stuck position's way out (items 76 and the covered-call study); a call "only at or above cost" is
  worth little exactly when the shares are furthest under it, so the wheel's worst stretches are the
  ones it earns least in; and on a strong stock a held share simply keeps what the wheel caps. A pass
  would be a surprise. What this item adds to the parts is the **whole cycle**: the idle days, the
  waits for a bid, and how long shares sit stuck. **The 40-delta put and how it ends:** the 10-19
  sweep found the 40-delta put on the 45-60 day monthly, held to expiry, at -0.84% a year against the
  delta-equivalent stock, and the same put closed at half its credit at +0.03; the half-credit cells
  are the least trustworthy of that sweep, which is one reason to test the choice again on this data,
  with both endings as judged arms and their paired difference reported.
- **Look-alikes retested:** 25 (no verdict), 70 and 76 (failed), 92 (failed), the 10-19 sweep, the
  covered-call delta study and the 10-23 confirmation. A failure here says the cycle adds nothing to
  its parts; it does not re-read them.
- **The arms,** each one position at a time per name, one contract (100 shares):
  - **`vendor`:** the webinar's stated recipe. A cash-secured put at 40 delta on the standard monthly
    21 to 45 calendar days out nearest 30 (the earlier on a tie), held to expiry, never closed early.
  - **`vendor-stop`:** the same, and the open put is bought back when the stock's close is at or under
    85% of its close on the day the put was sold; the next put is sold once the close is back at or
    above the close it was bought back on, then under the entry rules below.
  - **`itm1`:** the user's preference for a put a little in the money. On the same monthly as `vendor`,
    the lowest listed strike above the close of the day it is sold (one strike in the money), with a
    two-sided quote, held to expiry or assignment.
  - **`m45-40`:** a cash-secured put at 40 delta on the standard monthly 45 to 60 days out, held to
    expiry or assignment.
  - **`m45-40-tp50`:** the same put bought back at half its credit; the next put is sold the next
    session under the entry rules. With `m45-40` it asks whether to let the put expire or close it.
  - **`ours` (reported beside, never judged):** a cash-secured put at 16 delta on the monthly 45 to 60
    days out, bought back at half the credit, as the short-put list's `m45-tp50` and item 25 do.
  - **Judged: `vendor`, `vendor-stop`, `itm1`, `m45-40`, `m45-40-tp50`**, Holm across the five.
  - **The calls,** the same in every arm: after an assignment, each session with no call open, one
    call at the lowest listed strike at or above the **effective cost** (the assignment strike less
    every premium banked since, per share: the assigned put's credit and each call's, at the fill, gross
    of fees), on the standard monthly nearest the 30 to 45 day band (the monthly 15 to 66 days out whose
    distance from the band is least; the later on a tie). **If that call's bid is under 1% of the
    stock's close, no call is sold and the next session looks again**, counted as waiting ("wait rather
    than lock in a loss"). Held to expiry, never rolled and never bought back: a close at or over the
    strike calls the shares away at it, else the call expires and the next is sold the next session.
  - **After a call-away or a put that ended, the next put is sold the next session.** A put closed at
    half credit or bought back by the stop does the same (the stop's own re-entry rule above).
- **The entry rules, for every sale (put or call):**
  - **Earnings:** no put or call whose span, from the sale through its expiry, holds a report; a name
    whose report date is unknown is not clear (the quarter around the span must show
    in the calendar, item 25's reading: no gap over 120 days between the reports either side, and the
    last report under 80 days old when the next is not listed). **Funds are exempt.** Dates are Dolt's
    earnings calendar, read once by `plan` and cached. Dolt's calendar holds no report for a few
    dozen trading days; the hole is left as it is, so the quarter reads unknown and nothing is
    entered there (Nasdaq's public calendar answers with a 403 and is not worked around). Dolt's
    calendar starts in 2020, so a stock's first entry is the first session its previous report is on
    file; funds start with the window.
  - **Half days are not tradeable:** no new put or call on a session that closes at 13:00 ET.
  - **A split** between the sale and its expiry: not sold. Shares held through a split scale with it,
    their basis and banked premium restated; a call waits for the first session after the ex-date.
  - **Spread:** the standard monthly's at-the-money spread (the wider of the call and the put at the
    strike nearest the parity forward) at most 7.5% of its mid, the liquidity label's own bar, read
    on the sale's session; and the leg itself under `core.legbars`' spread bar (10% of mid or a
    nickel). The label's open-interest and volume bars need stores this study does not read.
- **The baseline, `hold`:** 100 shares bought at the close of the session the arm's first put is sold
  and held over the same days, dividends in. **Capital-matched:** every row below puts both sides on
  100 shares at the row's start close; the wheel's cash earns the 3-month bill while it holds cash
  (before an assignment, and after a call-away), and the shares earn nothing but the stock. **Reported
  beside, unjudged:** the delta-equivalent stock comparison (the wheel's net less a stock position the
  size of each leg's entry delta over the leg's days, the rest in the bill).
- **Rows tile each name's timeline.** A row runs from the end of the previous cycle (an expired,
  closed or stopped put, a call-away, or the arm's first put) to the end of this one, so it holds the
  idle days that precede its put. Its wheel net is every cash flow in it (premiums, fees, slippage,
  settlement, shares at strike, dividends while the shares are held), a position open at the run's end
  marked at its working buy-back and the close; its `hold` is the same 100 shares from the row's start
  to its end. The row's difference is wheel plus the bill on its cash days, less hold. The hold is
  re-based at each row's start (100 shares at the then price), so the wheel's 100 shares and the
  hold's are the same size after a split, and a name's sum of rows is its whole-timeline difference
  to the extent the rows' returns are.
- **Costs:** every option fill at mid conceding a quarter of the bid-ask, capped at 15% of the mid
  (the suite's slippage cap); `cherrypick.core.fees` for the broker's option fees and the share fees;
  **$5 for each assignment and each ITM expiry** (the put's assignment and the call's call-away);
  the shares come in at the strike with no further charge but the schedule's, and the hold pays a
  0.05% share slippage and the schedule's fee once on its first purchase (the same 0.05% the
  ladder studies use). **Assignment is read at the expiry close; early assignment is not modelled and
  neither is the dividend a call forfeits, so every result is an upper bound for the wheel.**
- **The universe:** the names the liquidity verdict (`technicals liquidity`) calls `tradable` (and the
  funds that pass the same test), minus leveraged funds, whose chains our store holds on enough
  sessions: about 90% of the sessions from 2016-03-01 to 2026-10-16 complete (2,400 of them), and in each year from 2016 on two-sided
  quotes on at least 60% of rows and 15 strikes a chain (`storequality.meets`, the quality report of
  2026-11-14). `plan` records the names it takes and why it leaves each other out
  (`universe.json`). It took **30: 23 stocks and 7 funds** (SPY, QQQ, IWM, GLD, SLV, SMH, TLT). The
  label is today's, so it is hindsight and survivorship in the names; it is declared here and read
  with the point-in-time spread check above. Funds are judged with the stocks, and funds and stocks
  are reported apart.
- **Data:** the vendor's end-of-day chains, which the ThetaData licence (Value tier, which serves
  quotes and no greeks) lets us fetch while it allows new work, and which our store already holds for
  most of these names daily from 2016. Deltas are Black-76 from each leg's mid and the chain's parity
  forward (the bill rate and the dividends live in the forward), calendar days, never the vendor's.
  Dolt's chains are not used: they are not daily before 2025 and carry no weeklies. Every standard
  monthly from March 2016 to the run's end, each name's path from 66 days before it, is requested;
  the fetch skips what the store holds. Names and years the store holds too little of are dropped by
  the coverage floor below, not filled in. Share prices, splits and dividends are the technicals
  history's raw bars. The replay reads the chain store only through its own requests file.
- **Windows and splits, fixed here before any run.** One run over every session from 2016-03-01
  (entries to 2026-10-16, positions to 2026-10-28, a position still open then marked). The kit's
  `RULE` cuts it at **2023-10-01**: design before, holdout from; a row belongs to the part holding the
  week of its put's session, and a week is wholly one part (both cuts fall on a Sunday-Monday edge).
  The design is read in two time-halves at **2020-06-01**. **The holdout is read only after a design
  pass.** A name-year whose chains cover under 80% of its sessions (any monthly 21 to 60 days out) is
  reported, not judged: its rows are dropped and counted.
- **The unit:** each arm's rows (above) pooled to one **return per week** of their put sessions, the
  difference over the capital of the rows pooled (the kit's tail bar needs 100 or more rows, which
  months of a pooled sample cannot give, and a row has the names' correlation inside it). The weeks'
  difference already carries the bill, so the capital bar's own bill term is nil, and the delta bar
  is not applicable: the baseline is the delta comparison.
- **Measured and reported per name (never judged by itself):** each arm's whole-cycle net less
  `hold`'s as % of the name's mean capital a year, idle days in; the sign count across names; and the
  **stuck-share counts**: assignments, how many were called away, how many shares are still held at
  the end, how many cycles held shares more than 90 days (and the days beyond 90), the mean days held,
  the sessions spent waiting for a bid, and the stop's count.
- **The rule (`RULE`, with `HALF_RULE`), per arm:**
  - **Design (before 2023-10-01):** the weeks' mean difference above zero with a one-sided t of 2.4 or
    more (above Holm's first bar for five arms, about 2.33, so one bar serves the Holm across the
    five judged arms), the kit's tail bar (the 99th-percentile drawdown over a year of weeks
    smaller than a year's mean), at least 150 design weeks, and **positive in each design time-half
    (cut 2020-06-01) and each name-half** (`core.robustness.name_half`).
  - **Holdout, read only after a design pass:** the weeks' mean difference above zero, the tail bar
    on every week read, at least 52 holdout weeks.
  - An arm that fails any design part is a fail and its holdout is not read.
- **Reported, never judged:** the `ours` arm in full; per name, `m45-40`'s measure less
  `m45-40-tp50`'s (let the put expire or close it at half credit), with its mean, median and the
  count of names where expiring is ahead; per name and arm the measure above; funds and stocks apart; each year;
  the design and the holdout apart; the delta-equivalent comparison; the difference at mid (the
  slippage added back); the rows below the coverage floor; skips by reason (earnings, unknown
  report, half day, split, spread, no chain, no expiry, waiting for a bid).
- **Minimum detectable effect (B12):** the design holds about 300 weekly rows, and a weekly return
  sd near its own spread sets the smallest mean difference detectable at t 2.4; the run records the
  design's measured standard error, so a fail reads "no difference larger than that", not "no edge".
- **Rival explanations, each with its check:**
  - *A bull market:* the baseline owns the shares, so the market's drift is in both sides; the
    design's time-halves must agree, and the years are reported.
  - *The wheel's cash earning the bill:* the capital is matched and the wheel's cash is credited
    exactly the bill, so cash itself is not an edge.
  - *Premium bought with stuck shares:* the stuck counts and days are reported for every arm, and the
    waiting sessions beside them.
  - *A few names:* the sign count across names and both name-halves; funds and stocks apart.
  - *The label's hindsight:* declared; the point-in-time spread check and the liquidity of the store's
    own quotes (two-sided floor) stand in for it; a pass reads as an upper bound.
  - *Fills and fees:* the verdict is at the concession above; mid is reported beside it.
  - *Five arms, one lucky:* t 2.4 against Holm's 2.33.
  - *Early assignment and the forfeited dividend:* not modelled, so a pass is read as an upper bound
    for the wheel.
- **Declared limits (B11):** end-of-day quotes only, so a sale is at a close and assignment at an
  expiry close; early assignment, ex-dividend assignment of an ITM call and pin risk are not
  modelled; the call strike must be listed and two-sided; Black-76 deltas, not the vendor's; the
  stop is read once a day at the close; a put or call with no usable quote the day it is wanted waits
  the next session and is counted; stocks have no entries before Dolt's report calendar reaches them
  and the calendar's holes read unknown, so the stocks' sample is thinner and later than the funds'; a
  position open at the run's end is marked at its working buy-back, never settled; the weekly
  pooling keeps the names' overlapping rows as they are, so the t is still too kind to the sample's
  dependence, which the 2.4 bar and the two halves are there to cover.
- **Data and results:** `packages/backtest/scripts/wheel_cycle_item101.py`, queued with
  `run.py queue-chain --script` as `item101/plan`, `fetch-sample`, `smoke`, `fetch-chains` and
  `study`. Results are derived from licensed data, so they stay under
  `~/.cherrypick/data/backtest/results/research/item101/` and this plan records the verdict without
  figures.
- **Context runs on names the universe leaves out:** `packages/backtest/scripts/wheel_context_item101.py`
  (`plan --symbols SYM[,SYM]`, then `study --symbols SYM[,SYM]`) runs the same arms, calls, costs,
  earnings rule, half-day rule and point-in-time spread check on names the verdict calls `tradable`
  that listed too late for the coverage floor, from each name's first session with a stored monthly
  chain (or the entry start, whichever is later). It loads the declared script and edits nothing in
  it. It bypasses the universe's complete-session floor and nothing else: the per-year coverage floor
  on rows still applies. It applies no `RULE`, no Holm, no half-rule and no holdout, so it is
  **context, not judged**: it writes `extra-<SYMS>.json` (per-name rows per arm against `hold`, the
  stuck-share counts, the per-name `m45-40` less `m45-40-tp50`, and the report calendar's holes, a
  hole reading unknown and entering nothing) and `extra-<SYMS>-path_requests.json` and
  `extra-<SYMS>-earnings_dates.json`, and never `results.json`, `smoke.json`, `path_requests.json`,
  `universe.json` or `earnings_dates.json`. A fund has no report rule. Any date split in it is
  reported as context. A name in a context run is not in the declared universe and no verdict reads it.
- **Decides:**
  - **A pass:** the passing arm's put and its calls are a candidate for a paper arm, declared on its
    own forward block before it trades; nothing is built from this item.
  - **A fail or no verdict:** the wheel is not worth running over its parts. The webinar's cost-strike
    call rule joins item 76 as a rule that does not earn, and the wheel gets no arm or module.

### 103. A diagonal on TQQQ and SOXL: a year-long call, with 45-day calls sold against it only while VIX is above VIX3M

*Source: the user, 2026-11-21, the day after SOXL fell 32% and TQQQ 16% in one session. After a review of
LEAPS on the two funds, they asked whether to "sell calls against the leaps call along the way". The broker's
close that day priced the near-month calls well above the year-long ones (TQQQ about 87% against about 75%,
SOXL about 190% against about 127%). So the question here is whether selling calls only while the vol curve
is inverted pays. The user chose the whole diagonal over the sold call alone, so the long's own cost is in
the measure, and VIX above VIX3M as the condition. **Look-alikes, said out loud.** Item 76 sold 35-60-day
calls against SOXL and TQQQ share lots with no condition and failed. This item is **a retest of 76 with one
change**: the call is sold only while the curve is inverted, against a long call instead of the shares.
Item 71 failed a LEAPS call held alone as leverage, and item 5 failed pmcc's dynamic short delta. Item 36
holds the same shape (`hold-30d-monthly`) under pmcc's management on other funds and has no verdict.
**Seen before declaring:** the broker's quotes of 2026-11-20 (public, not the vendor's), the public Cboe
VIX/VIX3M files, and the chain store's counts of TQQQ and SOXL expiries (no year-long expiry is stored
for either). No option price for this study has been read.*

- **Question:** for a long year-long call on a leveraged fund, does selling a 45-day call against it, only
  at closes where VIX is above VIX3M, add to the position after costs? And is the diagonal worth holding
  on the kit's three bars?
- **Where the edge would live:** **term-structure premium.** After a crash, short-dated implied vol on these
  funds runs far above long-dated, and well above what they usually realise once the panic passes. A call
  sold then is the richest one on the board, against a long that costs less vol. Against that, inverted
  curves come at lows, and a leveraged fund's rebound from a low is fast: a call sold into a V caps the gain
  the long call was bought for. That rebound is what item 76 found the covered call gives up.
- **Names and window:** SOXL and TQQQ, one contract each. **One run from 2020-01-02**, the first session the
  vendor's current tier serves, to the last session both names' bars hold when `listing` runs. A month whose
  first-session probe lists no year-long expiry is a month with no long, counted. So if the tier does not
  answer 2020, the run starts at the first month it does. That is a rule, fixed here, not a choice after
  looking.
- **The long, every arm the same:**
  - One call on the listed standard monthly 240 to 540 calendar days out nearest 360 (the earlier on a
    tie). It is drawn from the monthlies the vendor listed on the first session of the month (one-session
    probes, as item 36 probes). Weeklies are never probed: none is listed that far out.
  - The strike whose delta is nearest **0.80**, the higher strike on a tie, among calls passing the width
    bar.
  - Bought at the mid plus the suite's slippage. Closed the same way on the first session 45 or fewer days
    before its expiry; an unquoted close is retried next session; a call reaching expiry settles at
    intrinsic with the $5 event.
  - The next long is bought the session after a close.
  - A long open on a split ex-date (TQQQ 2021-01-21, 2022-01-13 and 2025-11-20; SOXL 2021-03-02) is dropped
    there unbooked, for every arm, and its weeks left out. The next is bought at that session's close, on
    the new basis.
- **The short, one at a time:**
  - On the listed expiry 35 to 60 days out nearest 45 (the earlier on a tie) that falls at least 46 days
    before the long's expiry, so it always expires before the long closes.
  - The out-of-the-money strike, above the long's, whose delta is nearest the arm's target (the lower
    strike on a tie), among calls passing the width bar.
  - Sold at the mid less slippage, at a close with no short open and, for a gated arm, that close's VIX
    above its VIX3M. A close with either file missing sells nothing, counted.
  - Held to its expiry's session. Under the strike it expires. At or over it, it is bought back at the mid
    plus slippage, or settled at intrinsic with the $5 event when unquoted.
  - No stop, no roll, no early close: the condition is the only rule.
- **The width bar:** a quote counts for picking a strike when it is two-sided and its ask less its bid is
  at most the larger of 15% of the mid and $0.06. A held leg is marked on any two-sided quote.
- **The arms:**
  - **Judged:** `inv30` and `inv20`, gated shorts at 0.30 and 0.20 delta.
  - **Reported beside, never judged:** `all30` and `all20`, the same shorts sold at every close with none
    open (item 76's rule on a long call, so the gate's own effect reads as gated less ungated); and `long`,
    the long call alone.
  - Deltas are the kit's Black-76 at r = 0 off each leg's mid and its chain's parity forward.
- **Measured,** per name and week (Friday close to Friday close, the last session of each ISO week): the
  position's change in value in dollars on one contract, cash flows with costs plus both legs' marks at the
  mid.
  - A week counts when a long was held at the previous Friday, every held leg was quoted at both Fridays and
    neither Friday's long is a dropped one. Every other week is counted (flat, unpriced, dropped, no
    delta), never zero.
  - Capital is the long's debit at entry. The paired difference is the arm's week less `long`'s on the same
    name and week. The long is the same in both, so the difference is the short calls' own effect.
- **Costs:** fills at the mid with the suite's slippage (`fees.slippage_dollars`, an eighth of each leg's
  bid-ask). Fees are the suite's tastytrade schedule (`cherrypick.core.fees`): $1.00 a contract to open, the
  exchange and regulatory fees on every contract, none to close; $5 for each in-the-money settlement. The
  stress is fees and slippage at 1.5x.
- **One run, one split:** weeks ending before **2024-01-01** are the design, from it the holdout. The
  holdout counts only after a design pass.
- **The rule (`RULE` and `EXTRA_RULE` in the script),** per judged arm:
  - **The kit's three bars on the diagonal's weekly net,** each week one observation (t of 2 or more, at
    least **150** design weeks and **80** holdout weeks):
    - capital: the net less the bill on the long's debit;
    - tail: the 99th-percentile one-year drawdown, from the bootstrap of the weeks, under one year of mean
      net (`per_year` from the sample, 10,000 resamples, seed 103);
    - delta: the net less the previous Friday's net delta on 100 shares, financed on the same capital at
      the bill. Spot stands in for the forward, a small error over one week.
  - **The paired test in the design part:**
    - the mean weekly paired difference above zero with a one-sided t of 2 or more, Holm across the two
      judged arms at 0.05;
    - positive in each half (weeks before and from **2022-01-01**);
    - positive on each name;
    - positive at the 1.5x stress.
  - **Floors:** at least **10** gated short calls sold in the design, the two names together; fewer is no
    verdict. The coverage floor (`storequality.meets`) is a two-sided share of at least 0.80 and at least
    25 strikes a chain, per name and year of the window. A year under it makes every arm no verdict, said so.
  - **Holdout:** the kit's three bars pass on the holdout weeks (the tail bar on every week read so far),
    and the mean paired difference is above zero.
  - A pass needs every check. The result file carries the kit's verdict block (`verdict` per arm).
- **Rival explanations, each with its check:**
  - *A bull market flatters the long call:* the paired difference holds the long fixed, so its drift is on
    both sides. The kit's delta bar charges the diagonal's own direction.
  - *The gate only marks lows, and the calls are run over in the rebound:* that is the test itself. The
    halves (2020's crash and 2022's bear are in different ones) and the per-name check must both hold.
  - *Any sold call would do, the gate adds nothing:* `all30` and `all20` are reported beside, the gated
    less ungated difference with them.
  - *Costs:* the 1.5x stress must stay positive; costs in their own place in each net.
  - *Two arms, one lucky:* Holm across the two.
  - *One name:* positive on SOXL and on TQQQ.
- **Minimum detectable effect (B12):** from the design part's own spread of weekly paired differences,
  recorded in the local result before the holdout is read. Inverted closes are about one session in ten
  and cluster after selloffs. So the gated arms may sell few calls, and the 10-call floor may leave both
  with no verdict. A no verdict then reads "no edge larger than" the recorded effect.
- **Declared limits (B11):**
  - End-of-day quotes only: every trade at a close.
  - Early assignment is not modelled. These funds pay small distributions, and a short call in the money
    before one is the real risk; it is ignored, as item 76 ignores it.
  - The 0.80 call at a leveraged fund's vol is a debit of thousands of dollars on these names. That is the
    user's sizing question, not the measure's: the result is per contract and per dollar of debit.
  - Two names, chosen by the user, both 3x funds. The result says nothing about unlevered funds.
  - A dropped split cycle costs its weeks to every arm alike.
  - The window holds one tier's history, so the design is about four years.
- **Data:** ThetaData end-of-day chains for SOXL and TQQQ, read through `Inputs`. The listing probes come
  from the script's `listing` step and the paths from its `plan` step. The near-month shorts are mostly
  already stored (items 29, 76 and 102), and the fetch skips what the store holds. The year-long longs are
  new: the plan requests each skeleton long through its close. Fetched on the current tier (quotes only,
  no greeks, at most 2 concurrent requests). Expiries come from item 29's listing file. VIX and VIX3M come
  from Cboe's public daily files (`cherrypick.overview.files`); the bill comes from Treasury's 3-month
  curve. Results are derived from licensed data and stay under
  `~/.cherrypick/data/backtest/results/research/item103/`; this plan records the verdict without figures.
- **Run:** `packages/backtest/scripts/leaps_diagonal_item103.py`, queued with `run.py queue-chain` as
  `item103/listing`, `fetch-listing`, `plan`, `fetch-sample`, `smoke`, `fetch-chains` and `study`. Progress
  is reported overall and per name through `cherrypick.core.progress`.
- **Decides:**
  - **A pass:** the passing arm is a candidate rule for selling calls against a long call on these funds,
    declared with its forward check before any paper arm trades. Nothing is built from this item.
  - **A fail or no verdict:** no calls are sold against a LEAPS on these funds, inverted curve or not. The
    condition joins item 76's unconditional rule as one that does not earn.

### 104. A video's "turbo" on TQQQ and SOXL: a put spread paying for a year-long call, entered on its checklist

*Source: a public video the user shared on 2026-11-21, the day after SOXL fell 32%. The presenter, a former
market maker, teaches a leveraged-fund LEAPS trade: sell the rich downside (a put, or a put credit spread
in an account that cannot borrow) to pay for a year-long call or call spread. He enters on a green-light
checklist and adds as it clears. The video gives no exact strikes or exits: those sit behind his paid
service, so this declaration fixes its own and says so. The transcript was read in scratch and deleted
after this was written. **Look-alikes, said out loud.** Item 74 (the super bull: a put spread financing a
call, 35-52 days out, on stocks) failed against the financed delta. Item 71 failed the year-long call
alone. Item 64 failed defined-risk bullish structures on large caps. **This item is not a retest of
74:** the expiry is year-long, the names are 3x funds, and the entry is timed by a checklist. The
structure and the funds are the same family, and 74's fail is the prior. **Seen before declaring:** the
broker's 2026-11-20 quotes on SOXL's January 2028 chain (public, not the vendor's). There the 0.25-delta
put and call carried about the same implied vol, not the 40-point skew the video cites; that tenor may not
be the one he reads. No vendor price has been read.*

- **Question:** on TQQQ and SOXL, does a defined-risk "turbo", a put spread financing a year-long call or
  call spread, earn on its capital after costs and beyond its own delta when opened on the video's
  checklist?
- **Where the edge would live:** **skew and a timing signal.** The claim: after forced selling, downside
  options are the most expensive thing on the board and upside the cheapest. So selling the first to buy the
  second buys upside cheaply, and the checklist marks when the forced selling is spent. Against it, a rich
  put is rich for a reason when a 3x fund can lose most of its value, and item 74 found the same family
  losing to its own delta.
- **Names and window:** item 103's: SOXL and TQQQ, one run from 2020-01-02 to the last session both names'
  bars hold when `listing` runs; the month-by-month listing rule and the split drops are 103's. The skew
  item needs 126 prior readings, so no gated arm can open before about mid-2020.
- **The structure,** all legs on item 103's year-long monthly (nearest 360 days, 240-540), strikes by delta
  among quotes passing item 103's width bar, the nearer the money on a tie. Deltas are the kit's Black-76 at
  r = 0 off the chain's parity forward.
  - **`spread`** (his conservative version): sell the out-of-the-money put nearest 0.15 delta, buy the put
    under it nearest 0.10, buy the call above the short put nearest 0.50, sell the out-of-the-money call
    above that nearest 0.30.
  - **`convex`** (his "full convexity" version): the same put spread and the 0.50 call, no short call.
  - His uncovered short put is not tested: it needs cash or margin far beyond the account this suite
    serves, and an account that cannot borrow trades the put spread.
  - Opened at the entry close at each leg's mid with the suite's slippage. Closed the same way on the first
    session 45 or fewer days before expiry; an unquoted leg is retried the next session, and at expiry
    each leg settles at intrinsic with the $5 event. No stop and no profit target: his exits are not
    public. One position a name at a time; the next may open the session after a close.
  - **Capital** is the maximum loss at entry: the put spread's width less the net credit (plus the net
    debit).
- **The checklist,** read at each close on the fund's split-adjusted closes and its chains:
  1. **`rv`:** the 20-session realised vol under its median over the last 252 sessions.
  2. **`rv_iv`:** that realised vol under the at-the-money implied vol (call and put averaged, at the strike
     nearest the forward) of the expiry 35-60 days out nearest 45.
  3. **`stretch`:** the close at least **30%** under its 200-session average. His figure for the index was
     far larger; 30% is this declaration's.
  4. **`skew`:** on the year-long monthly, the 0.25-delta put's implied vol less the 0.25-delta call's,
     above the 90th percentile of its readings over the previous 252 sessions (at least 126 of them).
  - His fifth item, "leverage unwound", is a judgement with no series behind it and is left out, said here.
  - A close where any item a gate needs cannot be read opens nothing, counted.
- **The arms:**
  - **Judged:** `spread-partial`, `convex-partial` (gate: stretch and skew, the two he had when he
    entered), `spread-full`, `convex-full` (all four items).
  - **Reported beside, never judged:** `spread-any`, `convex-any`, opened whenever flat. Gated less ungated
    is the checklist's own effect, reported.
- **Measured,** per name and week (Friday to Friday): the position's change in value in dollars on one
  unit, cash flows with costs plus every leg's mark at the mid. Weeks are counted as item 103 counts them.
  The kit's delta bar finances the previous Friday's net delta on 100 shares.
- **Costs:** item 103's (the suite's slippage on each leg, `cherrypick.core.fees`, $5 an in-the-money
  settlement). The stress is fees and slippage at 1.5x.
- **One run, one split:** weeks ending before **2024-01-01** are the design, from it the holdout. The
  holdout counts only after a design pass.
- **The rule (`RULE` and `EXTRA_RULE` in the script),** per judged arm:
  - **The kit's three bars on the weekly net:** capital (the net less the bill on the maximum loss), tail
    (the 99th-percentile one-year drawdown under a year of mean net; per_year from the sample, 10,000
    resamples, seed 104) and delta. t of 2 or more; at least **100** design weeks and **50** holdout weeks.
  - **Also, in the design:** the mean net less the bill above zero in each half (weeks before and from
    **2022-01-01**), on each name, and at the 1.5x stress. **Holm across the four judged arms** at 0.05 on
    the capital bar's one-sided p.
  - **Floors:** at least **8** positions opened in the design, the two names together; fewer is no verdict.
    Item 103's coverage floor (two-sided 0.80, 25 strikes) per name and year.
  - **Holdout:** the kit's three bars on the holdout weeks (the tail bar on every week read so far).
  - A pass needs every check. The result file carries the kit's verdict block.
- **Rival explanations, each with its check:**
  - *Any long-delta structure looks good after a crash that recovers:* the kit's delta bar charges the
    position's own delta, financed on the same capital.
  - *The checklist only picks dates; any entry would do:* the ungated arms are reported beside.
  - *The skew it sells is rich for a reason:* the tail bar reads the drawdown a 3x fund's fall gives a short
    put spread.
  - *Costs on four legs:* the 1.5x stress must stay positive.
  - *Four arms, one lucky:* Holm across the four.
  - *One name, one regime:* both names and both halves.
- **Minimum detectable effect (B12):** from the design weeks' own spread, recorded in the local result
  before the holdout is read. With few gated entries in four years, a no verdict for too few positions is
  the likely outcome, said here first.
- **Declared limits (B11):**
  - End-of-day quotes only.
  - Early assignment of the short put is not modelled.
  - The strikes, the 30% stretch and the skew's tenor are this declaration's readings of a video that
    states none of them exactly.
  - One unit risks the put spread's width. On these funds that is several hundred dollars to over a
    thousand, above the user's per-trade cap; the measure is per unit and per dollar of maximum loss.
  - Two 3x funds, chosen by the user.
- **Data:** item 103's listing probes; this plan's paths are every session's year-long monthly (the
  structure and the skew) through its expiry (a close with a leg unquoted waits and tries again until
  the expiry settles it), and every session's 45-day expiry while it is read.
  Fetched on the current tier, quotes only, the fetch skipping what item 103 and the store already hold.
  Split-adjusted closes and splits come from history.db, the bill from Treasury's 3-month curve. Results
  are derived from licensed data and stay under `~/.cherrypick/data/backtest/results/research/item104/`;
  this plan records the verdict without figures.
- **Run:** `packages/backtest/scripts/soxl_turbo_item104.py` (it loads item 103's script for the listing,
  quotes, costs and weekly rows), queued with `run.py queue-chain` as `item104/listing`, `fetch-listing`,
  `plan`, `fetch-sample`, `smoke`, `fetch-chains` and `study`, with progress overall and per name.
- **Decides:**
  - **A pass:** the passing arm is a candidate trade idea for these funds, sized to the account, with its
    forward check declared before any paper arm. Nothing is built from this item.
  - **A fail or no verdict:** the video's turbo, as these rules read it, does not earn on these funds. It
    joins item 74's super bull and is not proposed as a trade idea.

### 105. Falling E-mini futures open interest in an index drawdown: is the low in?

Declared 2026-11-21, before any outcome of it is computed. The claim comes from a community post
during the November drawdown: while open interest in the index futures keeps rising, shorts are
still being added; when it falls, longs have capitulated and the bottom is in. As written it
miscounts, because every open contract has one long and one short, so rising open interest adds
both sides. The coherent version is the old futures rule: a fall in price with falling open interest
is positions closing, and a move losing its fuel. This item tests that version, and a second reading
closer to the post's story: the leveraged funds' net short shrinking. `cherrypick hypotheses
--similar` names no look-alike. It is a **`positioning`** item, and the nearest failures are 12 (GEX
levels) and 93 (Market Profile forecasts).

- **Question:** in an S&P 500 drawdown, is the drawdown's lowest close so far more likely to stand
  for the next 63 sessions after a week in which E-mini open interest has fallen from its peak (or the
  leveraged funds' net short share has fallen from its peak) than after the drawdown's other weeks,
  matched on how long the drawdown has run and how far price has bounced?
- **This is a forecast, not a trade.** A pass says the positioning reading carries information about
  whether the low is in; it trades nothing, so the three bars do not apply, and the rule is a forecast
  rule (`FORECAST_RULE` in the script). Any use of it (a gate on a dip-buying entry) is a later item,
  declared on the three bars before it runs.
- **Why a plain hit rate says nothing:** most drawdowns end, and a signal that can only fire some
  weeks into one, after open interest has had time to peak, fires closer to the low than a week drawn
  at random. The baseline is the drawdown's other weeks at the same age and the same bounce.
- **Mechanism:** forced and voluntary closing (margin calls, de-leveraging, shorts covering) exhausts
  the selling, and the market finds a floor once it is done. The rival is that open interest moves
  with the roll calendar, hedging demand and volatility, and says nothing about the low that the
  drawdown's own age and bounce do not.
- **Data:** the CFTC's weekly Traders in Financial Futures report, futures only, E-mini S&P 500
  (contract code 13874A): as-of Tuesday open interest summed over all contract months, and the
  leveraged funds' long and short positions. Reports from 2006-06-13 (the report's first) through
  2026-11-17, 1,067 of them, fetched by the script's `fetch` step from the CFTC's public history
  files. Price is Cboe's daily SPX close, kept by `scripts/fetch_market_files.py`. Both are read once
  and pinned by a fingerprint (report and session counts and a hash of their dates). The big S&P
  contract (138741) is left out: it is a small and shrinking share of the open interest.
- **Release lag:** a report reads positions as of Tuesday and is published that Friday afternoon.
  Price is taken at the **reference session**, the first session after the Friday release, so nothing
  is used before it was public.
- **The drawdown:** a report is in a drawdown from the first one whose as-of close is at least 7%
  under the highest close of the prior 252 sessions, until the first one less than 3% under it. Each
  such run is an episode; a report's age is its count of reports into the episode. Reports outside a
  drawdown are not rows.
- **The roll:** the aggregate open interest swells in the two reports before each quarterly expiry
  (third Friday of March, June, September, December), when both contracts are open, and steps down
  at expiry as the old contract settles. A report within 13 days before its quarter's expiry is in
  the **roll window**: it is not a row, never signals and never sets a peak. Open interest's peak is
  taken within one quarterly cycle, so a lower reading after an expiry is never a fall.
- **The two signals (each judged):**
  - **`oi_fall`:** open interest at least 3% under its highest reading in the same episode and the
    same quarterly cycle.
  - **`lev_short_fall`:** the leveraged funds' net short share of open interest ((short − long) ÷
    open interest) at least 3 points under its highest reading in the same episode, that peak being a
    net short.
  The thresholds were set from counts alone, with no outcome read: at 5% for open interest the
  design part held 7 signal weeks in 2 episodes, sure to be no verdict. At 3% the design part has 28
  `oi_fall` weeks in 5 episodes and 115 `lev_short_fall` weeks in 8; the holdout has 24 in 4 and 45
  in 3.
- **The outcome:** `held` is whether no SPX close in the 63 sessions after the reference session is
  under the episode's lowest close from its high through the reference session.
- **The baseline:** the episode weeks of the same part that do not signal, in the same cell: age up
  to 5 reports or past it, and the bounce (the reference close over the low so far) under 2%, 2% to
  5%, or 5% and over. The statistic, `excess_held`, is the signal weeks' mean of (held − its cell's
  share held). A signal week whose cell has no baseline week is left out.
- **Windows:** one run, cut at **2019-01-01** (design before, holdout from). The holdout part is read
  only after a design pass. Its baseline is drawn from holdout weeks alone.
- **The rule (`FORECAST_RULE`), each signal on its own:**
  - **Design:** `excess_held` at least 0.10, with a one-sided t of at least 2.24 (2 at one test,
    Bonferroni over the two signals). Its standard error comes from a stationary block bootstrap over
    the drawdown weeks in order (mean block 13 weeks, 10,000 draws, seed 105), signal and baseline
    weeks drawn together. Fewer than 15 design signal weeks, or signal weeks in fewer than 4 episodes,
    is no verdict.
  - **Holdout:** `excess_held` above zero. Fewer than 8 holdout signal weeks makes a pass provisional.
- **Minimum detectable effect:** the sample is small. About 28 `oi_fall` weeks in 5 episodes,
  heavily overlapping, give a standard error assumed near 0.18, so the design detects an excess of
  about 40 points at the t bar; the 10-point floor will not bind. The run reports the measured
  standard error. A fail reads "no effect that large", and with this few drawdowns that is the most
  any answer can say. 2008 holds most of the design part's `lev_short_fall` weeks.
- **Reported, never judged:** thresholds of 2% and 5% for each signal; drawdowns entered at 5% and
  10%; horizons of 20 and 126 sessions; the outcome read as no later close under the reference close;
  the mean 20- and 63-session return after signal weeks and after the other drawdown weeks; the first
  signal date in each episode; open interest with no roll handling (no roll window, no cycle reset), to
  show what the naive reading does; weeks and signal weeks by episode.
- **Rival explanations, each with its check:**
  - *The roll calendar moves open interest:* the roll window is left out and the peak resets at each
    expiry; the naive reading is reported beside it.
  - *The signal fires late, when lows are already in:* the baseline is matched on the drawdown's age.
  - *Price has already bounced:* the baseline is matched on the bounce from the low so far.
  - *It is one crisis:* the episode floor, signal weeks by episode, and the holdout read apart.
  - *Look-ahead from the release lag:* price is read only from the session after publication.
  - *Two tries at one idea:* the t bar is Bonferroni over the two signals.
- **Declared limits:** weekly positions, published three days late, so a turn inside a week is not
  seen. Open interest counts contracts, not dollars. The leveraged funds category mixes hedge funds
  and CTAs and is the CFTC's classification, not ours. Twenty years hold about 17 drawdowns of 7% or
  more, so neither part can show a modest effect. Overlapping 63-session outcomes are why the
  bootstrap draws blocks of weeks.
- **Data and results:** `packages/backtest/scripts/futures_oi_bottom_item105.py fetch` then `study`,
  queued with `run.py queue-chain` as `item105/fetch` and `item105/study`. The data is public and
  personal use, and the fetched files and results stay under
  `~/.cherrypick/data/backtest/results/research/item105/`. This plan records the verdict without
  figures, as for every item.
- **Decides:**
  - **A pass:** the positioning reading is information about whether a drawdown's low is in. A later
    item, declared on the three bars, can test it as a gate on a dip-buying entry (the ladder's or a
    put sale's).
  - **A fail or no verdict:** "open interest falling means the bottom is in" adds nothing to how long
    the drawdown has run and how far it has bounced, at least at a size this history can see. No
    module reads futures positioning.

### 106. E-mini open interest and the pace of an index drawdown: does a rising week come before a faster fall, and a falling week before a slower one?

Declared 2026-11-21, before any outcome of it is computed. It reframes item 105 at the user's ask:
not whether falling open interest marks the low, but whether the week's change in open interest
goes with how fast the drawdown goes on. That covers two claims: rising open interest (new positions
pressing the move) accelerates the fall, and falling open interest (positions closing) slows it. They
are one relationship read at its two ends, so one slope is judged and each end is reported apart.
**Already seen:** item 105's reported cuts, read before this declaration, put weeks after open
interest had fallen 3% from its drawdown peak ahead of weaker 20- and 63-session returns than the
drawdown's other weeks. That is a different predictor (a fall from a peak, not a week's change) and no
controls, but it leans against the slowing claim, and this item is declared knowing it. It is a
**`positioning`** item; the nearest are 105 and 12 (GEX levels).

- **Question:** among weekly reports taken in an S&P 500 drawdown, does a larger week-on-week rise in
  E-mini open interest go with a deeper further fall over the next 20 sessions, with VIX, the prior
  five sessions' return and the drawdown's depth held fixed?
- **This is a forecast, not a trade.** A pass says the week's open interest change carries
  information about the pace of the fall that volatility and recent price do not; it trades
  nothing, so the three bars do not apply, and the rule is `FORECAST_RULE` in the script.
- **Data:** the CFTC reports item 105's `fetch` step keeps (E-mini 13874A, 1,067 weekly reports
  2006-06-13 to 2026-11-17); Cboe's daily SPX and VIX closes from `scripts/fetch_market_files.py`.
  Pinned by a fingerprint. The script loads item 105's for its parsing, roll calendar and SPX reader.
- **The rows:** a report in a drawdown (item 105's: from 7% under the prior 252-session high close
  until under 3%), outside the roll window (13 days before a quarterly expiry), whose prior report is
  at most 10 days earlier and in the same quarterly cycle, so a change never spans an expiry or a
  roll swell. 169 design rows and 100 holdout rows, counted before any outcome was read.
- **The predictor:** `doi`, the week's change in open interest (this report over the prior one, less
  one). Its design spread: a standard deviation of about 3.9%, a median of +1.4% (open interest builds
  through a cycle), terciles cut at +0.55% and +2.37%.
- **The outcome:** `fall`, the lowest SPX close in the 20 sessions after the reference session (the
  first session after the Friday release) over the reference close, less one, in percent, and zero
  when no close is lower. Nothing is read before the report was public.
- **Controls:** VIX at the as-of close, the SPX return over the five sessions to it, and the
  drawdown's depth then: rising open interest could merely travel with high volatility or a falling
  week.
- **The statistic:** `oi_slope`, the coefficient on `doi` in an ordinary least squares fit of `fall`
  on `doi` and the three controls, each standardized by its design mean and standard deviation. It is
  in percent of price per one standard deviation of the week's change. The claim predicts it is
  negative (more open interest, a deeper further fall).
- **Windows:** one run, cut at **2019-01-01** (design before, holdout from). The holdout is read only
  after a design pass, with the design scaling.
- **The rule (`FORECAST_RULE`):**
  - **Design:** `oi_slope` at most −0.5 (one standard deviation more open interest growth goes with
    at least half a point more further fall) with t at most −2. Its standard error comes from a
    stationary block bootstrap over the drawdown weeks in order (mean block 13 weeks, 10,000 draws,
    seed 106), refitting each draw. Fewer than 80 design rows, or a singular fit, is no verdict.
  - **Holdout:** `oi_slope` below zero. Fewer than 40 holdout rows makes a pass provisional.
- **Minimum detectable effect:** 169 overlapping weekly rows in about ten drawdowns. A standard error
  near 0.35 is assumed, so the design detects about 0.7 points per standard deviation at the t bar.
  The run reports the measured one.
- **Reported, never judged:**
  - **The time profile,** at 5, 10, 20, 40 and 63 sessions: the slope for further fall and for the
    forward return (a reversal shows as a positive return), and by tercile of the week's change the
    mean further fall, the mean return, each end less the middle, and the mean number of sessions
    until the next low (0 when none is lower). This is where the timing of any slowing or reversal
    is read, as context; only the 20-session slope is judged.
  - The fit without controls; the forward return's slope at 20 sessions; drawdowns entered at 5% and
    10%; every week, not only drawdown weeks; the same-week correlation between the change and the
    week's SPX return (what moves together, as against what comes next); rows by year.
- **Rival explanations, each with its check:**
  - *Volatility drives both:* VIX is a control.
  - *Open interest rises in falling weeks, and falls continue:* the prior five sessions' return is a
    control, and the same-week correlation is reported.
  - *Deep drawdowns behave differently:* depth is a control.
  - *The roll:* no change spans an expiry or uses a roll-window report.
  - *Look-ahead from the release lag:* price from the session after publication.
  - *Overlapping outcomes:* the bootstrap draws blocks of weeks.
  - *One crisis:* the holdout is read apart, and rows by year are reported.
- **Declared limits:** weekly positions, published three days late. A linear slope can miss an
  effect at one end only; the terciles show each end. 2008 holds a large share of the design rows.
- **Data and results:** `packages/backtest/scripts/futures_oi_pace_item106.py study`, queued with
  `run.py queue-chain` as `item106/study`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item106/`; this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the week's open interest change is information about the pace of a drawdown beyond
    volatility and recent price. A later item, declared on the three bars, can test it as a sizing
    or timing input for a dip-buying entry.
  - **A fail or no verdict:** open interest changes say nothing about the pace of a fall that VIX
    and the recent move do not, and no module reads futures positioning.

### 107. Forward only: a week of rising E-mini open interest in an index drawdown, and the next five sessions' fall

Declared 2026-11-21, with no row of it in existence: it reads only CFTC reports as of 2026-11-24 or
later. Item 106 judged the week's open interest change against the next 20 sessions' further fall and
failed. Its reported time profile put the 5-session slope at about −0.88 points per standard
deviation in its design (2006–2018) and −0.87 in its holdout (2019 on), with bootstrap t near −2.3
and −2.1, both read after the design failed and the holdout was opened at the user's ask. That makes
five sessions a horizon picked after the fact, out of five. With the whole history used, the only
test left is forward. It is a **`positioning`** item, after 105 and 106.

- **Question:** among weekly reports taken in an S&P 500 drawdown from 2026-11-24 on, does a larger
  week-on-week rise in E-mini open interest go with a deeper further fall over the next five
  sessions, with VIX, the prior five sessions' return and the drawdown's depth held fixed?
- **This is a forecast, not a trade.** A pass says the relationship item 106 showed after the fact
  holds on data nobody had seen. It trades nothing. Any use (a sizing or pacing input to a dip-buying
  entry) is a later item, declared on the three bars.
- **Rows, outcome and fit:** item 106's, unchanged but for the horizon (5 sessions). The drawdown,
  the roll window and the cycle check are item 105's and 106's. Rows are built over the whole history,
  so a drawdown already under way on 2026-11-24 is in its right state, and kept from that date on.
  The features are standardized on **item 106's design values, frozen in the rule** (open interest
  change: mean 1.97%, standard deviation 3.91%), so the slope is in the same units as the one seen.
- **Data:** item 105's CFTC files (the current year fetched again on every run) and Cboe's SPX history,
  fetched by this item's own step into its results folder (the routine market-files fetch does not
  keep SPX). Cboe's VIX from `scripts/fetch_market_files.py`. All public, personal use.
- **The rule (`FORECAST_RULE`):** no verdict until **40 forward rows** have accumulated. Then
  `oi_slope_5` at most −0.5 with t at most −2, its standard error from a stationary block bootstrap
  over the forward rows in order (mean block 4 weeks, 10,000 draws, seed 107). A five-session outcome
  overlaps little from week to week, so the block is shorter than item 106's. There is no split: every
  forward row is out of sample.
- **How long:** 2006–2026 held about 13 usable drawdown weeks a year on average, and none in many
  years. Forty rows may take three years or more, or come quickly in a long bear market. The run
  writes the count each time.
- **Rival explanations:** item 106's (volatility, the prior week's move and depth as controls; the
  roll; the release lag). The one this item adds a check for is *the horizon was chosen after the
  fact*: only data from after the declaration is read.
- **Declared limits:** forty weekly rows is a small sample, and they may come from one or two
  drawdowns. A pass from a single episode should be read with that in mind.
- **Data and results:** `packages/backtest/scripts/futures_oi_week_item107.py fetch` then `study`,
  queued again by the `research-auto-queue` job a week after each read (`REREAD_DAYS`). Results stay under
  `~/.cherrypick/data/backtest/results/research/item107/`; this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** a week of rising open interest is information about the next week of a selloff. A
    later item can test it as an input to a dip-buying entry's sizing or timing, on the three bars.
  - **A fail:** the 5-session pattern was an artifact of looking at five horizons, and no module
    reads futures positioning.

### 108. Credit spreads held across an earnings report: do they lose more of their risk than the same rule's spreads that are not?

Declared 2026-11-22, before any outcome of it is computed. manage's `portfolio.earnings_exposure`
caps what the trades spanning a report can lose, together, at 10% of net liq. The figure is ours
(manage README, "The account as one book"), and a literature pass on 2026-11-22 found no test of it.
What it did find leans one way: options price a report as a large, time-varying risk (Dubinsky,
Johannes, Kaeck and Seeger, Rev. Financial Studies 2019), and straddles bought just before a report
have earned on average, which puts a short-premium trade spanning one on the losing side. Item 47
(failed) sold the report alone, a strangle opened just before and closed the next day. This item asks
the question the cap rests on, about the income trades the book actually holds: 45-day credit spreads
that happen to have a report inside them. `cherrypick hypotheses --similar` names the rejected
earnings items 31, 47, 52, 66, 67, 86, 87 and 99. Each traded the report itself; none asked what a
report costs a spread opened for its own reasons. It is an **`earnings-premium`** item.

- **Question:** among one income rule's single-name credit trades, entered on the same schedule,
  do those with an earnings report before their nearest short expires lose more, as net P&L over max
  loss, than those without one, on the same names?
- **This tests a cap, not a trade.** A pass says a report inside a spread's life costs it measurably,
  so a cap on that exposure has evidence behind it (`tested`), and the evidence argues for a tighter
  one rather than a looser one. Whether the rule earns at all is not asked. The three bars do not
  apply.
- **The trades:** item 109's candidate stream (below), single names only, every candidate taken. No
  book and no caps, one lot each, entered from 2020-02-01. "Spans a report" is fixed at entry: a
  report date in Dolt's earnings calendar falls after the entry session (or on it, after the close)
  and on or before the nearest short's expiry. This is manage's own test (`portfolio.ladder`'s
  earnings column). The calendar is read as it stands now, so a date announced after the entry counts
  as if it were known; a quarterly report's date is rarely a surprise six weeks out.
- **The outcome:** each trade's net P&L after costs (core's commission and fee schedule, filled at
  mid less the declared slippage) over its max loss at entry, managed by manage's shipped credit rules
  (below).
- **The statistic:** `excess_loss`, the spanning trades' mean outcome less the non-spanning trades'
  mean, each name's difference weighted by its spanning count. A name with no trade in either group
  is left out. Its standard error comes from a stationary block bootstrap over entry months in order
  (mean block 3 months, 10,000 draws, seed 108). All of a month's trades are drawn together, since
  trades entered the same month share one market.
- **Windows:** the earnings calendar (Dolt) starts 2020-01-22, so the trades enter from 2020-02-01.
  One run, cut at **2023-07-01** (design before, holdout from). The holdout is read only after a
  design pass.
- **The rule (`RULE`):**
  - **Design:** `excess_loss` at most −0.03 (three points of max loss worse) with t at most −2.
    Fewer than 150 spanning trades, or spanning trades on fewer than 10 names, is no verdict.
  - **Holdout:** `excess_loss` below zero. Fewer than 100 spanning trades makes a pass provisional.
- **Minimum detectable effect:** 23 names, 12 cycles a year and roughly half of 45-day lives
  spanning a quarterly report give about 400 spanning trades in the design part. With outcomes
  spread about 0.4 of max loss and the monthly clustering, the standard error is assumed near 0.03,
  so the design detects about six points at the t bar. The run reports the measured standard error.
- **Reported, never judged:** the share of each group losing half or more of its max loss; the worst
  5% of each group's outcomes (expected shortfall); the difference by days from entry to the report
  (under 14, 14 to 28, over 28); the same with the stop off; the difference by calendar quarter; each
  group's entry quote spread; and a book reading of the 10% cap itself on item 109's book from 2020
  (item 109's `earnings10` arm).
- **Rival explanations, each with its check:**
  - *Spanning names are different names:* differences are taken within each name.
  - *Report season is a market regime:* months are drawn whole in the bootstrap, and the difference
    by calendar quarter is reported.
  - *A report widens the entry quote, so costs differ:* costs are in the outcome, and the entry
    spread of each group is reported.
  - *The stop fires on the gap and locks the loss:* the same rule with the stop off is reported.
- **Declared limits:** daily closes only, so a report's gap is seen at the next end-of-day quote. The
  names are those whose chains we hold, not a sample of all optionable stocks. A 45-day spread's
  report risk is a small share of its life, so a modest effect may be under what this sample sees.
- **Data and results:** `packages/backtest/scripts/earnings_span_item108.py study` reads item 109's
  candidates and report dates, queued after item 109's study row. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item108/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** `portfolio.earnings_exposure` is graded `tested`, and a tighter cap, or leaving
    spanning trades out of the income candidates, is proposed as a change on its own.
  - **A fail or no verdict:** a report inside a 45-day spread costs nothing this history can see.
    The cap stays `ours` as a concentration limit, and nothing is loosened on this evidence alone.

```register-row
{
  "title": "Credit spreads held across an earnings report: do they lose more of their risk than the same rule's spreads that are not?",
  "legacy": false,
  "setup": "earnings-premium",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "item 109's single-name candidate condors entered from 2020-02-01, one lot each, net after costs over max loss at entry, spanning a report (Dolt calendar, after the entry and on or before the expiry) against not, within each name",
  "expected": "spanning trades lose at least three points of max loss more than the same names' other trades",
  "sample": "one run cut at 2023-07-01; < 150 design spanning trades or < 10 names = no verdict; < 100 holdout spanning trades = provisional",
  "rule": "RULE: design excess_loss <= -0.03 with t <= -2, standard error from a stationary block bootstrap over entry months (mean block 3, 10,000 draws, seed 108); holdout, read only after a design pass, excess_loss < 0",
  "mechanism": "options underprice a report's gap on average, so a short-premium spread spanning one pays for it",
  "rivals": [
    {
      "explanation": "spanning names are different names",
      "check": "differences within each name"
    },
    {
      "explanation": "report season is a market regime",
      "check": "months drawn whole; by quarter reported"
    },
    {
      "explanation": "a report widens the entry quote",
      "check": "costs in the outcome; entry spread reported"
    },
    {
      "explanation": "the stop locks the gap's loss",
      "check": "stop off reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/earnings_span_item108.py"
  ],
  "tests": [
    "packages/backtest/tests/test_earnings_span_item108_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```

### 109. The book's caps on one income rule's trades: does each cut the tail more than it cuts the size?

Declared 2026-11-22, before any outcome of it is computed. manage reads the whole account against
caps: theta per day as a share of net liq (`portfolio.theta`, 0.3% shipped), the spreads' max loss
(`portfolio.buying_power`'s `spread_risk`, 35%), a fall with vol up (`portfolio.stress`, SPY −20% and
IVs +10 points losing at most 20%), a vol spike (`portfolio.vol_expansion`, SPY −5% and IVs +10 losing
at most 10%) and one expiry (`portfolio.expiry_concentration`, 20%). Each is graded `practice` or
`ours`. The 2026-11-22 literature pass found no published test of any of them, only support for the
ideas behind some (manage README's outside-evidence column). This item tests them on our own chain
history. `cherrypick hypotheses --similar` names no rejected look-alike. The nearest rows, 77, 84 and
85, judged single rules under the three bars, never a book's caps. It is a **`portfolio-caps`** item.

- **Question:** run one income rule as a book, admitting each candidate only while the book stays
  inside a cap. Is the book's tail, per dollar it holds at risk, smaller than the uncapped book's?
- **Why per dollar at risk:** any cap shrinks a book, and a smaller book loses less. That is the
  size choice, which a smaller per-trade risk would make just as well. A cap earns its place only if
  it holds less risk when the tail is coming, or sheds the trades the tail hits. The buying-power
  caps limit size alone and are expected to fail this test: their reading is the calibration table
  below, which says what each cap would have cost and spared.
- **The candidate stream:** the underlyings in `eod_chains.db` with at least 90% of the standard
  monthlies from 2016-02 through 2019-12 stored on every session 45 to 20 days out. Leveraged funds
  and the cash-settled indexes are left out. The bar was set from coverage counts alone, with no price
  read: on 2026-11-22 it keeps six funds (SPY, QQQ, IWM, GLD, TLT, SLV) and 23 stocks. A kept name's
  cycle with a gap offers nothing that cycle. On the first stored
  session at or under 45 calendar days to each standard monthly (none if that session is under 38
  days), each underlying offers one **iron condor**: shorts at the listed strikes nearest 0.20 delta
  each side (Black-76 at r = 0 off each mid and the chain's parity forward, the study kit's `Chain`),
  and both wings one width, the listed width bringing the credit at mid nearest a third of it (the
  user's 2:1 standard), searched from 1% to 10% of spot. If that credit is under 15% or over 45% of
  the width, the underlying offers nothing that cycle. The floor is below the 2:1 standard on purpose:
  on a sample of entry chains (structure only, no exit or P&L read), many 20-delta stock condors fell
  short of a quarter of their width even at the narrowest listed width, and a floor at a quarter
  dropped a large share of them (the counts are in the item's local results folder). This item asks
  about caps, which want a full stream. A name with a report inside the condor's life still offers
  it, as manage's rules allow.
- **Management:** manage's shipped credit rules (`DEFAULT_RULES` on the declaration date, imported
  from `cherrypick.manage.rules`, never copied): take profit at half the credit, the stop at a loss of
  one credit, and out at 21 days, on daily closes. Fills at mid less the declared slippage, with costs
  from core.
- **The book:** net liq starts at $100,000 and is marked daily at mid. Each trade is sized to manage's
  per-trade risk (`risk.max_risk_pct`, 2% of net liq at entry, whole contracts). A session's
  candidates are admitted richest first (credit over width, ties by symbol), each only if the book
  with it stays inside the arm's cap. A trade is never closed to make room: caps gate entries only, as
  manage's do.
- **The cap figures are manage's own:** the stress and vol-expansion P&L from
  `cherrypick.manage.portfolio.book_pnl` (term-weighted, as `portfolio.stress` and
  `portfolio.vol_expansion` call it), theta from its `leg_greeks`, and every cap's value from
  `cherrypick.manage.rules.DEFAULT_RULES`, imported, never copied. The script refuses to run if any
  shipped value differs from this declaration. Two inputs are the study's, since history has no
  broker: each name's beta is its OLS beta to SPY over the 252 daily returns before the session, on
  the suite's stored daily closes, a fall over 45% in one day taken as a split and left out (the live
  rule reads the broker's); and each leg's IV comes from its own mid, carried from the last session
  that quoted it.
- **The arms (each judged against `none`):**
  - `none`: no book cap, only the per-trade size;
  - `bp25`, `bp35`, `bp50`: the spreads' max loss at most 25%, 35% or 50% of net liq;
  - `theta3`, `theta5`: theta (without legs 2 days or less from expiry, as manage reads it) at most
    0.3% or 0.5% of net liq a day;
  - `stress20`: SPY −20% (each name by beta) with IVs +10 points term-weighted, losing at most 20%;
  - `volexp10`: SPY −5% with IVs +10 points, losing at most 10%;
  - `expiry20`: one expiry's trades able to lose at most 20%;
  - `all`: every cap above at its shipped value together (`bp35`, `theta3`, `stress20`, `volexp10`,
    `expiry20`).
- **The statistic:** `tail_ratio`, the arm's expected shortfall at 5% of weekly (last session to last
  session) net-liq returns over its mean spread risk as a share of net liq, divided by the same for `none`. Its
  standard error comes from a stationary block bootstrap over weeks in order (mean block 4 weeks,
  10,000 draws, seed 109), both books drawn on the same weeks.
- **Windows:** one run from 2016-01-04, cut at **2021-01-01** (design before, holdout from). The design
  part holds the February 2018 volatility crash, the late-2018 fall and March 2020. The holdout holds
  2022 and April 2025.
- **The rule (`RULE`), each arm against `none`, Holm across the nine arms:**
  - **Design:** `tail_ratio` at most 0.80, with log `tail_ratio` under zero at Holm-adjusted t of at
    least 2. An arm whose tail passes still fails if its mean weekly return per dollar at risk is
    below `none`'s at t ≤ −2: a cap that sheds the tail by shedding the return is not a tail control.
  - **Holdout:** `tail_ratio` below 1.
  - An arm with fewer than 100 trades in a part, or whose cap refused an entry on fewer than three
    sessions in it (a cap that does not bind is the uncapped book), is no verdict for that part, with
    the counts reported.
- **Minimum detectable effect:** about 260 design weeks put 13 in the 5% tail, and most come from two
  episodes, so the standard error of a log tail ratio is assumed near 0.12. The design detects a cut
  of about a fifth, which is the 0.80 floor. The run reports the measured standard error. A fail reads
  "no cut that large", and with this few crises that is the most any answer can say.
- **Reported, never judged (the calibration table):** for each arm and part, net return, worst
  drawdown and its length, worst week, expected shortfall, mean and peak spread risk, the share of
  sessions the cap bound, and each named episode's drawdown (2018-02, 2018-Q4, 2020-03, 2022, 2025-04).
  Also: `none` scaled down to each arm's mean spread risk, so a cap is set beside plain smaller
  sizing; `none` and `all` admitting in symbol order; `stress20`, `volexp10` and `all` on a 756-return
  (three-year) beta; and an earnings arm (`earnings10`, the 10% cap, from 2020 against `none` from
  2020), read for item 108.
- **Rival explanations, each with its check:**
  - *A cap only shrinks the book:* the ratio is per dollar at risk, and scaled-down `none` is
    reported beside it.
  - *One crisis decides it:* episode drawdowns are reported apart, and the holdout is read on its own
    crises.
  - *The order of admission picks the trades:* the order is fixed before the run; symbol order is
    reported in its place.
  - *Our beta is not the broker's:* reported on the name's three-year beta in its place.
- **Declared limits:** 2008 is not in our chains, so the worst crash the caps are meant for is
  missing; the declared episodes are smaller ones. Daily closes miss intraday gaps. One rule's
  condors stand in for a book of mixed trades; a book of calendars or diagonals carries vega the
  other way, and is not tested. The universe is our stored names, picked by coverage. A pass is
  evidence about these caps on this kind of book, not a calibrated number for every account.
- **Data and results:** `packages/backtest/scripts/book_caps_item109.py plan` (coverage, the chain
  paths, the report dates from Dolt), a `smoke` on four names through 2016, a fetch of any session
  still missing from 2021 on (the subscription serves end-of-day chains from then; older gaps stay
  gaps), then `study`, queued with `run.py queue-chain`. The study writes every candidate per contract
  (`candidates.json`, item 108's input). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item109/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass for an arm:** that cap does more than size the book. Its rule is graded `tested`, and
    its number can be set from the calibration table as a change on its own.
  - **A fail or no verdict:** the cap is a size choice, not a tail control. It stays `ours` or
    `practice`. The calibration table says what each level would have cost and spared, which is what
    a size choice should be made from.

```register-row
{
  "title": "The book's caps on one income rule's trades: does each cut the tail more than it cuts the size?",
  "legacy": false,
  "setup": "portfolio-caps",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "one 45-day 20-delta condor rule on 29 stored names run as a $100,000 book at 2% risk a trade, each arm admitting only inside its cap (spread risk 25/35/50%, theta 0.3/0.5%, stress 20%, vol expansion 10%, one expiry 20%, all shipped caps); weekly net-liq returns",
  "expected": "a cap cuts the 5% expected shortfall per dollar at risk by at least a fifth against the uncapped book",
  "sample": "one run 2016-01 to 2026-11 cut at 2021-01-01; < 100 trades in a part or a cap binding on < 3 sessions = no verdict for that part",
  "rule": "RULE: per arm against none, Holm across nine arms: design tail_ratio <= 0.80 with log ratio t >= 2 (stationary block bootstrap over weeks, mean block 4, 10,000 draws, seed 109), and return per dollar at risk not below none's at t <= -2; holdout, read only after a design pass, tail_ratio < 1",
  "mechanism": "a cap that reads the book's greeks or scenarios holds less risk when the tail is coming than a cap on size alone",
  "rivals": [
    {
      "explanation": "a cap only shrinks the book",
      "check": "per dollar at risk; scaled none reported"
    },
    {
      "explanation": "one crisis decides it",
      "check": "episodes reported apart; holdout on its own crises"
    },
    {
      "explanation": "the admission order picks the trades",
      "check": "symbol order reported"
    },
    {
      "explanation": "our beta is not the broker's",
      "check": "three-year beta reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/book_caps_item109.py"
  ],
  "tests": [
    "packages/backtest/tests/test_book_caps_item109_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```

### 110. A put spread sold into the weekend: is it paid for the closure, or only for the index's drift?

*Source: a public interview the user shared on 2026-11-29 (credited in strategy-sources.md). The guest
builds a strategy by naming a "profit mechanism" first and choosing a structure last. His worked
example is SPX over the weekend. The index is closed from Friday's close to Monday's open, so
protection sold across that span should be rich. A straddle or condor lost on its call side "all the
time" because the market drifts up, so he moved to puts only. His trade: on Friday near the close, sell
the 40-delta SPX put expiring Monday and buy the put 25 points under it. Let it expire, or take it down
early on Monday. He chose 40 delta on a plateau and called the width "a risk dial". He says crossing
the bid-ask on entry and exit takes most of the return, so his own figures are at mid. He shows no
comparison against simply holding the index over the same span, though the trade is long the index. The
transcript was read in scratch and deleted after this was written. Declared here before any of it is
computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this setup,
side, structure and window. The nearest closed evidence:
- **Item 22** (failed) sold a 10-delta SPX condor across every 1DTE night from the same store, both
  windows read. Its nets by closure kind flipped sign between windows, and its note asks any return to
  the overnight SPX premium for a new mechanism, not a new delta or wing.
- **Items 77 and 78** (failed) sold a weekly index put and put spread, judged on the three bars.
- **Item 19** (failed) bought the other side of the same nights.

**This item's mechanism is not item 22's:** the weekend closure premium plus put skew, held one-sided,
judged net of the drift it carries. The delta bar is the user's control: each trade against the spread's
own entry delta held in the index over the same span, financed on the same capital. Item 22 read these
sessions, so **any pass is provisional**, and the split is item 22's own.

- **Question:** does a 40-delta SPX put spread sold at Friday's close, through the weekend, earn on its
  capital after costs, and beyond what the same delta held in the index earns over the same span?
- **Where the edge would live:** the **premium**, in one place: the weekend share of a one-session put's
  time value, priced as if the closure traded, plus put skew. **Not** the drift: the delta bar takes
  that out.
- **The entries:** every session D from 2022-05-16 through 2026-10-23 in `SPX-time-warp.db` whose
  closure to the next trading day E spans a Saturday: a Friday, or the Thursday before a Friday holiday.
  E is the expiry, so D is the last session before it. Early-close sessions are left out: the day after
  Thanksgiving is a Friday every year, and new entries are never made on a 13:00 close. A count of the
  store's sessions by the calendar alone, with no price read, gives 134 entries before the split and 93
  after it.
- **The structure (his, nothing tuned):**
  - At **15:50 ET** on D, from D's 15:50 one-minute quote: sell the SPXW put expiring E whose delta is
    nearest **−0.40** among the two-sided puts below spot. Buy the put **25** points under it. One
    spread.
  - Both legs must be quoted two-sided, and the credit must lie between zero and the width. An entry
    failing either is skipped and counted.
  - No stop and no adjustment.
- **Two arms, Holm-adjusted together:**
  - **`settle`:** held to E's official close and cash-settled. His trade as he states it.
  - **`buyback_0935`:** bought back at E's 09:35 mark (the first of 09:35 to 09:50 quoting both legs). The
    closure alone, his "take it down early on Monday".
  - Holm's step-down at 0.05 runs on each arm's design p, the larger of its capital and delta p. An arm
    the kit passes but Holm refuses fails, and its holdout is not read.
- **Costs and fills:** the verdict fill since 2026-11-07. Mid, less core's slippage (`fees.slippage_dollars`,
  an eighth of each leg's bid-ask, capped at its share of the mid), on each fill. Core's fee schedule:
  $1.00 a contract to open, the index exchange and regulatory fees on every leg, none to close, $5 per
  in-the-money leg at settlement. The script states its costs config, so the home config cannot move a
  verdict.
- **What each trade carries to the kit:**
  - its net in whole-position dollars;
  - its buying power, the width less the credit;
  - calendar days from D to E;
  - the Treasury 3-month yield before D as the bill;
  - its **financed delta**, the control: the spread's entry delta in index shares, from each leg's
    quoted delta, times the index's move from D's 15:50 spot to the arm's exit, plus the bill on the
    same capital. The exit is E's close for `settle` and the underlying at the buy-back mark for
    `buyback_0935`.
- **The rule (`RULE`):** the kit's three bars on each arm over one run, cut at **2025-01-01**: capital,
  tail and delta, t bar 2. Fewer than 100 design trades or 50 holdout trades is no verdict. The tail bar
  is a year of trades at the sample's own rate, 10,000 resamples, seed 110. The holdout is read only
  after a design pass, Holm included. A pass needs every bar in every part read.
- **Coverage floor:** per arm, a part where more than 10% of its weekend entries could not be priced for
  that arm is no verdict for it, and the parts after it are not read. An entry skipped whole counts
  against both arms; a morning with no buy-back quote counts against `buyback_0935` alone. A leg without
  a quoted delta skips the entry, since the control needs it. The store holds every weekend entry in the
  window, and the 09:35 mark quotes a 40-delta spread on each of them; neither fact needs a price read.
- **Minimum detectable effect:** a trade keeps at most its credit and loses at most its width. Assuming
  the excess over the financed delta spreads about $900 a trade, 134 design trades detect about $220 a
  trade at the t bar with 80% power. The run reports `planned_mde` from its own trades.
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm by year, by closure length (three days or longer), and by VIX band at D−1's close;
  - the five worst entries, each with its financed delta;
  - the mean financed delta beside the mean net;
  - the working fill (halfway to the touch) and mid beside the verdict fill;
  - 1.5× and 2× costs;
  - neighbours, never used to re-choose a setting: 0.30 and 0.50 delta, 15 and 50 wide, 15:45 and
    15:55 entries;
  - the **weeknight placebo**: the same rule on every closure without a Saturday. A premium that lives
    in the weekend should show there and not here.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose. **Check:** the delta bar.
  - *Any night pays, not the weekend:* **Check:** the weeknight placebo is reported beside the verdict.
  - *A calm span:* **Check:** the holdout holds April 2025's weekend gap; results by VIX band and year
    are reported.
  - *The tail:* a few weekends decide it. **Check:** the tail bar, and the five worst entries.
  - *Fills:* a near-the-money one-session spread is quoted a few ticks wide at the close. **Check:**
    the verdict fill concedes slippage; the working fill is reported beside it.
  - *A chosen setting:* **Check:** the delta, width and entry time are his, and their neighbours are
    reported, not judged.
- **Declared limits:**
  - The financed delta takes the spot as the forward over three or four days; the dividend and carry
    over a weekend are small, and the bill on the capital is in it.
  - Each arm's days are calendar days to E, so the bill runs a few hours long on `buyback_0935`.
  - A position is never open past E. A settlement close missing from `SPX-60s.db` skips the entry,
    counted.
  - The sample is small for a short with a fat left tail. A no-verdict result reads "no edge larger
    than the run's MDE".
- **Data and results:** `packages/backtest/scripts/weekend_put_spread_item110.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten entries, then the study). It reads only
  `SPX-time-warp.db`, `SPX-60s.db`'s daily closes, Cboe's VIX closes and the Treasury curve. Licensed:
  results stay under `~/.cherrypick/data/backtest/results/research/item110/`, and this plan records the
  verdict without figures.
- **Decides:**
  - **A pass (provisional):** a weekend put spread earns beyond its delta. It becomes a proposal, not an
    arm: a paper arm with a declared forward check, and the XSP version sized to the 2:1 rule, since a
    25-point SPX spread risks several times the per-trade cap.
  - **A fail or no verdict:** what the spread earns is the drift, or it does not earn at all. With item
    22 this closes the one-session SPX premium on both its two-sided and its one-sided forms. A return
    to it needs a new mechanism.
- **Result (2026-11-30): failed, both arms, by the declared rule.** The holdout was not read for the
  verdict.
  - `settle` passed the capital and delta bars in design and failed the tail bar alone: a bad year's
    drawdown outweighs a year's net.
  - `buyback_0935` failed all three bars. Bought back on the morning, it earns no more than its own
    delta held in the index.
  - The fail branch above applies: the one-session SPX premium is closed in both its forms.
  - **No clean holdout is left.** The first run's reported breakdowns (by year, VIX band and closure
    length) covered every entry, the 2025–26 holdout included, and they were read. Reports now cover
    only the parts each arm's verdict read. A return to this idea has no unseen data in this store.

```register-row
{
  "title": "A put spread sold into the weekend: is it paid for the closure, or only for the index's drift?",
  "legacy": false,
  "setup": "close-to-next-session",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "overnight",
  "measure": "SPXW put spread expiring the next session, short nearest -0.40 below spot, long 25 points under, sold 15:50 on each session whose closure spans a Saturday (early closes left out), 2022-05-16 to 2026-10-23; settled at E's close or bought back at E's 09:35; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index over the same span",
  "sample": "one run cut at 2025-01-01 (item 22's split); < 100 design or < 50 holdout trades = no verdict; > 10% of a part's weekend entries unpriced for an arm = no verdict for that arm; any pass provisional (item 22 read these sessions)",
  "rule": "RULE: the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 110; Holm at 0.05 across the two arms on each design part's larger of capital and delta p; holdout read only after a design pass",
  "mechanism": "options are priced on calendar time, so the weekend closure and put skew make a one-session put rich beyond the drift a short put spread is long",
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index",
      "check": "the delta bar against the financed entry delta"
    },
    {
      "explanation": "any night pays, not the weekend",
      "check": "the same rule on weeknight closures reported"
    },
    {
      "explanation": "a calm span",
      "check": "holdout holds April 2025; by VIX band and year reported"
    },
    {
      "explanation": "a few weekends decide it",
      "check": "the tail bar; the five worst entries reported"
    },
    {
      "explanation": "fills at the close",
      "check": "slippage in the verdict fill; working fill reported"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/weekend_put_spread_item110.py"
  ],
  "tests": [
    "packages/backtest/tests/test_weekend_put_spread_item110_script.py"
  ],
  "retest": null,
  "retest_note": null
}
```

### 111. MEIC's live rule with its OTM floors put back: less drawdown for what it earns?

*Source: the user, 2026-11-30, reading the `live-plus-otmfloor` paper arm against `live-shadow` while
sizing MEIC to the account. Live dropped its OTM floors on 2026-10-15. Before that, a short call had to
sit at least 0.35% above spot and a short put at least 0.30% below it. The paper arm has carried the
floors since 2026-10-16. The user's aim is efficiency, not more dollars a session: the same rule at
less drawdown for what it earns, sized to the account. Declared here before this replay is run.*

**What was seen first, said out loud.** Before this rule was written, on 2026-11-30, two reads were
made in chat, and the holdout dates have been read before:
- **The design window, split by this floor.** `live-1400`'s stored design trades from item 43's run
  were split by whether these floors would have passed each one at its entry tick. That split ignores
  later entries, which this replay makes, but it shows which way the trades the floor refuses went.
  **So a design pass here is provisional:** its window was seen for this question.
- **The paper sessions through 2026-11-30** of `live-plus-otmfloor` and `live-shadow`. The forward
  read below therefore starts on 2026-12-01.
- **The holdout dates.** `pm-200`'s runs have read them for other questions (items 23, 43, 50, 56).
  This floor's split was not made on them. Today's `n1` spec has not spent its holdout. A holdout run
  spends it for good, with `floor`'s: `n1` is item 73's build of live's rule, so after it no later
  study can replay that spec on these dates.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 41 and 44, both failed:
the stabilization entry gate on this rule, which waits for flat five-minute bars. This item's
mechanism is not theirs: a floor on the short strikes' distance from spot, which binds on calm
afternoons, where their gate read the bars' motion. No row has tested an OTM floor. The floors were
live's from before the backtest existed and were dropped by the user's call on 2026-10-15, not by a
study.

- **Question:** does refusing a short within live's old OTM floors make MEIC's live rule earn more per
  unit of drawdown, with a smaller drawdown, on less buying power?
- **Where the edge would live:** the **days**. The floor binds when a 16-delta short sits close to
  spot, which is a calm, low-implied-volatility afternoon. If those days' condors are stopped more and
  earn less, skipping or delaying them cuts the drawdown more than the net.
- **The arms** (MEIC's own engine over the 60 s vendor store, one run per window):
  - **`n1`**: live's rule as item 73 built it. The registry's `pm-200` (16 delta, 10 wide, its credit
    floor and call-delta ceilings, a per-side stop at 2x the whole credit) entering 14:00-14:30, one
    condor a session, its stop resting at the broker's model (a limit a tenth of the trigger above).
    `pm-200`'s own floors are 0.01% each side, off in all but name. The script refuses to run if they
    are not.
  - **`floor`**: `n1` with the two floors at 0.35% (call) and 0.30% (put) of spot. Nothing else
    differs. A tick that fails the floor waits for the next, so the floor skips some sessions and
    delays others.
  - **`floor-half`** and **`floor-1.5x`**: both floors scaled by a half and by one and a half. Design
    window only, reported, never judged (the neighbors).
- **The observation:** one session. A session with no entry counts at zero, net and buying power
  alike.
- **The rule (`EFFICIENCY`, judged), `floor` against `n1`, all must hold:**
  - **efficiency:** `floor`'s mean session net over its 99th-percentile drawdown of a 100-session path
    is at least `n1`'s. The drawdown comes from a stationary bootstrap of whole sessions (mean block
    five sessions, 10,000 resamples, seed 111). A ratio only orders arms that earn: an arm whose mean
    is at or below zero never passes this check, and one that earns beats one that does not.
  - **less drawdown:** `floor`'s 99th-percentile drawdown is below `n1`'s.
  - **paired bootstrap:** in at least 95% of 2,000 paired draws, `floor`'s path efficiency (mean over
    the path's worst fall) strictly beats `n1`'s, by the same ordering. Each draw is one path of the
    run's length on the same session indices for both arms (a stationary bootstrap, mean block five
    sessions, seed 111).
  - **each time-half** (design only): the efficiency check holds in each half of the window.
  - **net over buying power:** `floor`'s summed net over its summed buying power (`(width - credit) x
    100` a condor) is at least `n1`'s.
  - **its own net:** `floor`'s mean session net is above zero, and still above zero at 1.5x its fees.
  - At least 100 sessions, or no verdict.
  - **Coverage:** a window missing a result on more than 5% of its trading days (refused by the replay
    or absent from the store alike), or holding a finished session's ledger that cannot be read, is no
    verdict, since the sessions judged are then no longer the declared window. Sessions whose VIX fell
    back to the Cboe daily open are counted and reported. A window where `n1` or `floor` never entered,
    or where a figure the checks read is not a number, is no verdict too: a broken replay, not a result.
- **The holdout** (2025-07-01 to 2026-10-12) is replayed only if `floor` passes the design, with `n1`
  beside it as the paired base. The script reads its own design result through
  `study.holdout_arms.passed` and replays nothing otherwise. It is judged on the same checks without
  the halves. A pass needs both windows.
- **Reported, never judged:**
  - the kit's three bars (`RULE`: capital against the 3-month bill on the buying power held for a day,
    tail, no delta bar) on every arm. Item 84 already failed `n1` on them;
  - per arm: its own mean, t and halves, the fee stress, the stopped share, and the floor refusals MEIC
    recorded, by side: the first floor a tick's last candidate failed (the call's is checked first, so a
    tick failing both counts as a call refusal);
  - how the floor changed the entries against `n1`: the same condor, skipped, moved to a later tick or
    other strikes, or entered where `n1` did not;
  - the two neighbors' efficiency;
  - a sizing read against a capital passed on the local command line only (never in the repo): the
    most whole condors whose 99th-percentile drawdown stays within 30% of it.
- **Rival explanations, each with its check:**
  - *Fewer trades, the same rule:* a cut in size lowers the drawdown and the net together. **Check:**
    efficiency is net over drawdown, so a plain size cut leaves it level and fails the bar.
  - *Luck in the skipped days:* **Check:** the paired bootstrap, each half of the design, and the
    holdout.
  - *Fees:* fewer trades pay fewer fees. **Check:** the floor's own net at 1.5x fees.
  - *A chosen setting:* **Check:** the floors are live's old values, never tuned; the neighbors are
    reported, not used to choose.
- **Declared limits:**
  - Provisional twice: the design window was seen for this question, and MEIC history has not passed
    validation.
  - The replay ticks once a minute, so a floor that clears between minutes is missed.
  - On a quarterly expiry MEIC takes the larger of an arm's call floor and live's own quarterly call
    floor, so while that is the larger the two arms share it there. The value in force is recorded in
    the result.
  - Paper's `live-shadow` follows live's buying-power cap and does not model the resting stop; `n1`
    models the stop and has no cap that binds at one condor.
- **Two runs, not one cut at a split, said out loud.** The one-run rule (2026-11-14) is set aside here
  by the user's choice (2026-11-30). The runner's whole-history run reads and spends the holdout's dates
  before any design verdict exists. Run apart, the holdout is replayed only after a design pass, so
  nothing about it is computed otherwise.
- **Data and results:** `packages/backtest/scripts/meic_otm_floor_item111.py study --window design`,
  queued with `run.py queue-chain` after its smoke. The holdout is queued by hand after a design pass. Licensed: results
  stay under `~/.cherrypick/data/backtest/results/research/item111/`, and this plan records the verdict
  without figures.
- **Forward check:** if both windows pass, `live-plus-otmfloor`'s paper net per session from
  2026-12-01 is read against this study's holdout `floor` mean by `run.py forward-checks`, with
  `live-shadow` beside it: collecting until 60 sessions, then kill at z of -2 or below, drift at -1 or
  below or a paper mean at or under zero, confirm otherwise.
- **Decides:**
  - **A pass:** a proposal to put the floors back on live at a declared boundary, with the kill
    criteria and the buying-power cap re-derived from `floor`'s replay. Nothing changes live by itself.
  - **A fail or no verdict:** live stays without the floors. Whether the `live-plus-otmfloor` paper
    arm keeps running is the user's call.

```register-row
{
  "title": "MEIC's live rule with its OTM floors put back: less drawdown for what it earns?",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "session net in $ at one contract a condor (a session with no entry at zero), floor against n1: pm-200 entering 14:00-14:30, one condor a session, its 2.0x per-side stop resting at the broker's model (n1), and the same with the short call at least 0.35% above spot and the short put at least 0.30% below at the entry tick (floor); judged on the mean over the 99th-percentile 100-session drawdown, the drawdown itself and net over buying power",
  "expected": "the floor skips or delays calm afternoons whose condors are stopped more, cutting the drawdown more than the net: efficiency and net over buying power at least n1's, drawdown below it",
  "sample": "design 2022-05-16..2025-06-30 over the 60 s vendor store, then the holdout 2025-07-01..2026-10-12 only after a design pass; the design window was split by this floor in chat on 2026-11-30 before the rule was fixed, so a pass is provisional; MEIC history unvalidated; < 100 sessions = no verdict",
  "rule": "EFFICIENCY, all must hold, floor against n1: mean session net over the 99th-percentile 100-session drawdown (stationary session bootstrap, mean block 5, 10,000 resamples, seed 111) at least n1's, an arm that does not earn never passing; the drawdown below n1's; the floor's path efficiency strictly ahead of n1's in at least 95% of 2,000 paired draws; the efficiency check in each time-half (design); summed net over summed buying power at least n1's; its own mean net above zero and at 1.5x its fees; more than 5% of the window's trading days without a result, or an unreadable ledger = no verdict. Holdout: the same checks without the halves, read only after a design pass. Reported, never judged: the kit's three bars, the neighbors at half and one and a half the floors, the entry changes, a sizing read against a local capital",
  "mechanism": "a 16-delta short close to spot marks a calm, low-implied-volatility afternoon whose condor is stopped more often for its credit, so refusing it removes more drawdown than net",
  "rivals": [
    {
      "explanation": "fewer trades, the same rule",
      "check": "efficiency is net over drawdown, so a plain size cut leaves it level and fails"
    },
    {
      "explanation": "luck in the skipped days",
      "check": "the paired bootstrap, each design half, and the holdout"
    },
    {
      "explanation": "fees",
      "check": "the floor's own net at 1.5x fees"
    },
    {
      "explanation": "a chosen setting",
      "check": "the floors are live's old values; neighbors reported, never used to choose"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/meic_otm_floor_item111.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_otm_floor_item111_script.py"
  ],
  "retest": null,
  "retest_note": "A pass adds its forward block (live-plus-otmfloor from 2026-12-01 against the holdout floor mean, live-shadow beside it, 60 sessions), as the plan section declares; none is set while the study is open."
}
```

### 112. Item 78's 3-delta put spread in paper, beside the naked weekly put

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

### 113. manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?

*Source: the user, 2026-12-02, reading the evaluation's `CLOSE_LEGS` lines on three condors and asking
whether the rule beats leaving the leg in place. `legs.short_take_profit` buys back a short leg that has
given up 80% of its premium, with the wing that only protected it, while the rest of the trade stays
open. Its evidence grade is `mechanics` ("nothing left to earn"): no test stands behind it. The user
chose efficiency as the bar (2026-12-02), as for item 111: the rule removes risk, so the question is
whether it removes more drawdown than it costs, not whether it makes more dollars. Declared here before
this replay is run.*

**What was seen first, said out loud.**
- **This store's dates, for other exits.** The 2026-10-20 strangle-management test read 45-day SPY
  strangles over 2017-2026 here (its untested-side roll included), and item 53 read 7- to 28-day
  strangles and condors over both windows. No study has closed one leg of a condor and kept the rest.
- **A crash check of this script over 2017's expiries** printed counts only (condors built, drops,
  entry days), no net.
- **The trades that prompted it:** three condors the evaluation flagged, all losing when the rule
  fired. They are not in this store and are not used here.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 59 and 63 (failed): a
45-day IWM condor closed at half its credit or 21 days, and a 7-day time stop on it. Both asked whether
a whole-trade exit earns; neither closed one side. Item 53 (failed) found no exit beating manage's for
short premium opened inside 30 days.

- **Question:** on the same SPY condors, does buying back a short leg at 80% captured, with its wing,
  earn more per unit of drawdown, with a smaller drawdown, than leaving it in place?
- **Where the edge would live:** **the reversal**. When one side is 80% captured while the whole trade is
  under its 50% target, the other side is under pressure, and the market can come back through the
  captured side. Buying it back for the last fifth of its premium removes that risk. If the reversal costs
  more than the buy-backs together, the drawdown falls by more than the net.
- **The trades:** on each standard SPY monthly in the licensed `SPY-monthly-1545.db`, one iron condor
  opened at the 15:45 ET mark of the stored session 45 to 48 days before the expiry, the nearest 45: the
  out-of-the-money call and put whose |delta| is nearest 0.16, two-sided only; long wings at the listed
  strike nearest 1% of the entry spot beyond each short. One contract.
- **The arms**, on the same condors:
  - **`leave`**: manage's whole-trade credit rules as shipped (`rules.DEFAULT_RULES`): the stop at a loss
    of 1x the credit, or half the max loss where that is smaller; the 50% take profit; the 21-DTE time
    exit, closed (a roll is not modelled). `credit.breached` is not modelled (see the limits).
  - **`buyback`**: `leave` plus `legs.short_take_profit` at 80%: a short whose mid has fallen to a fifth
    of its entry mid is bought back with the wing beyond it, while another leg stays open.
  - **`buyback-70`** and **`buyback-90`**: the same at 70% and 90%. Design only, reported, never judged
    (the neighbors).
- **The replay, as manage judges a chain:** on each stored 15:45 mark after the entry, in manage's order
  (a whole-trade close outranks a leg close): the time exit, the stop, the take profit, then the leg rule.
  After a buy-back, the whole-trade rules read the chain's net cash: the credit is the entry's less the
  buy-back, at mid, and the max loss is the open side's width less it. A leg without a two-sided quote
  keeps its last mid, and no trigger but the time exit is read that session. At a forced close it is
  priced adversely: a short at intrinsic plus its entry spread, a long at intrinsic less it, never below
  zero. A leg close that leaves nothing open (both shorts captured on one mark, or the last side's)
  ends the condor that session. Fills at mid with core's fees (`fees.ic_open_fee`, `fees.ic_close_fee`
  by the legs closed) and the suite's slippage (`fees.slippage_dollars`).
- **The observation:** one session. Each arm is marked at every stored session: a session's net is the
  change in the open legs' mid value less the fees and slippage paid that session. A session with
  nothing open counts zero. A condor belongs to the window it was entered in. A half day (a 13:00 ET
  close, before the 15:45 mark) is not a session: nothing enters, marks or exits on one, and it is not
  counted as missing.
- **The rule (`EFFICIENCY`, judged), `buyback` against `leave`, all must hold:**
  - **efficiency:** `buyback`'s mean session net over its 99th-percentile drawdown of a 252-session path
    is at least `leave`'s. The drawdown comes from a stationary bootstrap of whole sessions with a mean
    block of 21 sessions, about one condor's life (10,000 resamples, seed 113). Only an arm whose mean is
    above zero can win this check, and one that earns beats one that does not.
  - **less drawdown:** `buyback`'s 99th-percentile drawdown is below `leave`'s.
  - **paired bootstrap:** in at least 95% of 2,000 paired draws, `buyback`'s path efficiency (mean over
    the path's worst fall) strictly beats `leave`'s by the same ordering. Each draw is one path of the
    window's length, on the same session indices for both arms (mean block 21, seed 113).
  - **each time-half** (design only): the efficiency check holds in each half of the window's sessions.
  - **its own net:** `buyback`'s mean session net is above zero, and still above zero with its fees at
    1.5x and a quarter of each quote's spread as slippage.
  - **No verdict:** fewer than 40 condors or fewer than 10 buy-backs in the window; more than 5% of its
    trading days missing from the store; a compared figure that is not a number; and **neither arm
    earning**. Efficiency cannot order two arms that lose, so that window is no verdict, not a fail, and
    the paired difference and the tails below answer it instead.
- **Windows, one run cut at a split:** condors entered 2017-01-01 to 2021-12-31 are the design, from
  2022-01-01 through the store's last session the holdout. The holdout is read (judged and reported) only
  after a design pass; it is judged on the same checks without the halves. A pass needs both.
- **Net over buying power is reported, not judged** (item 111 judged it). A buy-back lowers the credit
  the remaining side holds, which raises that side's max loss, so `buyback` holds at least `leave`'s
  buying power on every session. The ratio could then pass only by out-earning `leave` in dollars,
  the bar the user declined.
- **Reported, never judged:**
  - per arm: its own mean, drawdown and stress, and its summed net over its summed buying power (each
    session's open max loss, `(wider width - credit) x 100`); per condor its mean net, worst, worst-5%
    mean, win share, exits by reason (the time exit, the stop, the take profit, the legs closing it),
    forced legs;
  - against `leave`, on the same condors: the mean paired difference and its t, and on the condors where
    the leg rule fired (the only ones it changes) the count, the mean difference, how many came out ahead
    or behind, how many `leave` lost, and how many ended by another exit;
  - the two neighbors' efficiency, design only;
  - the kit's three bars (`RULE`: capital against the 3-month bill, tail, no delta bar) on `leave` and
    `buyback`, on the parts the verdict read.
- **Rival explanations, each with its check:**
  - *The rule is a size cut:* closing a side early holds less risk for fewer days. **Check:** efficiency
    is net over drawdown, so a plain cut, which scales both, leaves it level and fails (the efficiency
    check needs at least `leave`'s, and the drawdown check strictly less with it).
  - *Luck in a few reversals:* **Check:** the paired bootstrap, each design half, and the holdout.
  - *Costs:* the buy-back pays two more legs' fees and slippage. **Check:** its own net at 1.5x fees and
    a quarter of the spread.
  - *A chosen threshold:* **Check:** 80% is manage's shipped value, never tuned; the neighbors are
    reported, never used to choose.
- **Declared limits:**
  - SPY only, standard monthlies only (the store holds no weeklies): it says nothing name by name about
    the single stocks and other ETFs manage also judges.
  - One mark a session at 15:45, so a trigger between marks fills at the next one; every arm reads the
    same marks.
  - Early assignment and ex-dividend exercise are not modelled. The 21-day exit keeps most condors clear
    of SPY's quarterly ex-dates.
  - A closed side is never re-opened or rolled toward the money (manage's `roll.untested_side` is off by
    default and is not this rule).
  - In a cash account the buying power of a condor is its wider side, so closing the captured side
    frees none.
  - **`leave` is manage's credit rules less one:** `credit.breached` (on by default) closes a trade whose
    short is in the money once what is left to win falls under half of what is left to lose, judged on a
    Black-Scholes profile. It is not modelled in either arm, and it fires on tested condors, the ones this
    rule touches. Both arms lack it alike, so the paired reading stands, but neither arm is manage
    exactly.
- **Data and results:** `packages/backtest/scripts/short_leg_buyback_item113.py study`, queued with
  `run.py queue-chain` after its smoke (2017's expiries, never a verdict). No fetch: the store is on disk.
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item113/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **A pass:** `legs.short_take_profit` keeps its 80% and its grade moves from `mechanics` to `tested`,
    citing this study.
  - **A fail:** a proposal to turn the rule off by default (an override turns it back on), its grade
    `contested`.
  - **No verdict** (too few buy-backs, or neither arm earning): the rule stays as it is, graded
    `mechanics`, and the README's evidence column cites this study's reported paired difference by
    direction only.

```register-row
{
  "title": "manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?",
  "legacy": false,
  "setup": "leg-management",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "monthly",
  "measure": "session net in $ at one contract (a session with nothing open at zero), buyback against leave on the same SPY monthly condors opened about 45 DTE at 16 delta with wings 1% of spot beyond: manage's whole-trade credit rules (1x-credit stop, 50% take profit, 21-DTE exit) without and with legs.short_take_profit at 80%; judged on the mean over the 99th-percentile 252-session drawdown, the drawdown itself and a paired bootstrap of the two",
  "expected": "buying back a short at 80% captured removes the reversal through the captured side for a fifth of its premium and two legs' costs, cutting the drawdown more than the net: efficiency at least leave's, drawdown below it",
  "sample": "condors entered 2017-01-01..2021-12-31 (design) then 2022-01-01 to the store's last session (holdout, read only after a design pass), from the licensed SPY-monthly-1545 store; this store's dates were read before for other exits (the 2026-10-20 strangle test, item 53); < 40 condors or < 10 buy-backs in a window = no verdict",
  "rule": "EFFICIENCY, all must hold, buyback against leave: mean session net over the 99th-percentile 252-session drawdown (stationary session bootstrap, mean block 21, 10,000 resamples, seed 113) at least leave's, an arm that does not earn never passing; the drawdown below leave's; buyback's path efficiency strictly ahead in at least 95% of 2,000 paired draws; the efficiency check in each time-half (design); its own mean net above zero at 1.5x fees and a quarter of the spread; neither arm earning, more than 5% of trading days missing, or a NaN = no verdict. Holdout: the same checks without the halves, read only after a design pass. Reported, never judged: net over buying power (a buy-back raises the remaining side's, so as a bar it would read dollars), the paired difference on the condors where the rule fired, the tails, the neighbors at 70% and 90%, the kit's three bars; credit.breached is not modelled in either arm",
  "mechanism": "one side 80% captured while the condor is under its 50% target means the other side is under pressure; a reversal through the captured side costs more than the fifth of its premium the buy-back pays, so closing it trims the drawdown more than the net",
  "rivals": [
    {
      "explanation": "a size cut",
      "check": "efficiency is net over drawdown, so a plain cut scales both and leaves it level; the drawdown check then still needs strictly less"
    },
    {
      "explanation": "luck in a few reversals",
      "check": "the paired bootstrap, each design half, and the holdout"
    },
    {
      "explanation": "costs",
      "check": "its own net at 1.5x fees and a quarter of the spread"
    },
    {
      "explanation": "a chosen threshold",
      "check": "80% is manage's shipped value; neighbors at 70% and 90% reported, never used to choose"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/short_leg_buyback_item113.py"
  ],
  "tests": [
    "packages/backtest/tests/test_short_leg_buyback_item113_script.py"
  ],
  "results": []
}
```

### 114. MEIC's condor centred below spot: does a 16-delta condor whose put sits further out than its call earn more than one centred at spot, entered in the same hour?

*Source: the user, 2026-12-02, reading MEIC's paper regime cuts for patterns. Declared here before
any replay reads the question.*

**What was seen first, said out loud.** Everything below is paper's own ledger, read in chat on
2026-12-02. No vendor history has been split by centre offset, so both windows are unseen for this
question.
- **The read that raised it.** Era from 2026-11-03 (20 sessions): in `bp-10k` and `bp-25k`, entries
  whose condor sat below spot did better per trade than entries at spot on the same day, in 12 of 13
  and 13 of 14 sessions (sign test p 0.003 and 0.002). `control` leaned the same way (12 of 16), and
  so did `bp-5k` (8 of 10). These arms trade the same sessions, so it is one observation, not four. It
  was one of 43 paired tests in that artifact, 5 of them below 0.10 against 4.3 expected by chance,
  and was picked as the cleanest after reading them.
- **The era before.** From 2026-08-21 to 10-16, `control`'s below-spot entries beat its at-spot ones
  in 20 of 29 sessions (p 0.06). Paper then chose strikes by the feed's delta, so the two eras do not
  pick strikes the same way. The trend and GEX splits read at the same time reversed between these
  eras. This one did not.
- **When it happens.** In `bp-25k` this era, 61 of its 93 below-spot entries came in the 10:00 hour,
  and almost none after 13:00. Live's 14:00 rule entered at spot in every session but one, which sat
  above. So this is a morning shape, and a filter on live's afternoon condor would have nothing to
  act on. That is why no rule on live is judged here.
- **How near the line.** 454 of 663 below-spot entries across `control`, `bp-10k` and `bp-25k` sat
  within one strike step (2.5 points) of the threshold, where the five-point grid alone can decide
  the class.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 41 and 44, both failed
(the stabilization entry gate, which waits for flat five-minute bars). Their mechanism was the bars'
motion; this one is the condor's shape at the entry tick. Item 111 (open) also reads the shorts'
distance from spot, but per side against a fixed share of spot, on live's afternoon rule; this
reads the two sides against each other, on a morning-heavy sample. The two share no arm.

**How the centre comes about.** MEIC picks each short by delta on its own side, so where the
condor's centre lands is not chosen: it follows from the smile at that tick, and from the strike
grid. The offset is `((short put + short call) / 2 - spot) / spot`, recorded on every entry as
`entry_center_offset_value` (`regime._classify_center_offset`). **Below** means under -0.10%
(paper's `regime_center_offset_pct`, never tuned); **at** means within 0.10% either way. Below spot
means the 16-delta put sits further from spot than the 16-delta call: more room on the put side,
less on the call side.

- **Question:** when the 16-delta condor's centre sits below spot at the entry tick, does it earn
  more than one centred at spot, entered in the same session and hour?
- **Where the edge would live:** the **skew**. The 16-delta put lands far from spot when downside
  protection is priced steeply against upside, so per point of room the put side collects more
  premium than it pays out intraday. A condor built then collects it from further away.
- **The arm, `sampler`:** MEIC's own engine over the 60 s vendor store, with `pm-200`'s strikes,
  credit floor, call-delta ceilings and 2x per-side stop. Between 10:00 and 14:30 it enters a
  condor whenever those gates allow and at least ten minutes have passed since its last entry (a
  refused tick waits for the next), with no overlap or buying-power cap. It samples
  entries: no one would trade it as a rule. It records the offset itself, so MEIC gains no code.
- **The observation:** one session-hour cell holding at least one `below` and one `at` entry. Its
  value is the cell's mean net per trade of `below` less that of `at`. A session's cells are averaged
  into one value. Pairing within the hour, not the day, takes out the time of day (rival 2).
- **The rule, all must hold:**
  - the mean of the session values has t at least 2.0;
  - it is positive in each time-half of the design window;
  - it is positive among sessions that closed above their open and among sessions that closed below
    it, each read on its own (rival 1). The open is the session's first spot sample in the store, the
    close its settlement close there; a session that closed exactly at its open is in neither;
  - it is positive when `below` keeps only entries whose midpoint sits more than 2.5 points (half a
    strike step) further below spot than the threshold, compared in points as offset x entry spot,
    against the same cells' `at` entries (rival 4);
  - it stays positive with fees and slippage at 1.5x;
  - at least 100 sessions hold a cell, and at least 30 in each of the three subsets (up-closing,
    down-closing, beyond the step), or no verdict.
- **Windows, two runs:** design 2022-05-16 to 2025-06-30, holdout 2025-07-01 to 2026-10-12 (the
  backtest's declared windows), over `SPX-60s.db`; no fetch. The holdout is replayed only after a
  design pass, judged on the same checks without the halves, with at least 50 sessions holding a cell
  and 15 in each subset, or no verdict. A pass needs both.
- **Two runs, not one cut at a split, said out loud.** The one-run rule (2026-11-14) cannot hold on
  MEIC's runner: a run reaching the holdout's dates spends them for its spec before any design
  verdict exists, and the spend guard (`tests/test_holdout_spend_guard.py`) refuses a script that
  spends without a design pass on record. So the holdout run is its own, queued by hand after a
  design pass, and spends `sampler`'s holdout alone.
- **Reported, never judged:**
  - `above` against `at`, and thresholds 0.05% and 0.20% (the neighbours);
  - by VIX tercile at the prior close, by year and by entry hour;
  - the share of `below` entries within one strike step of the threshold;
  - the kit's three bars on `sampler` as a whole, for context only.
- **Rival explanations, each with its check:**
  1. *Down days:* a condor with more put room loses less in a selloff, so a sample whose losses came
     on down days favours it, which is the paper era's character. **Check:** the effect must hold
     among up-closing and down-closing sessions apart.
  2. *Time of day:* below-spot entries cluster in the morning, and strike distance and the smile
     both change through the day. **Check:** cells are session-hours.
  3. *Volatility level:* a wider smile in points comes with higher implied vol. **Check:** reported
     by VIX tercile; a pass carried by one tercile is said so in the verdict.
  4. *Strike rounding:* most below-spot entries sit within a strike step of the line. **Check:** the
     effect must hold on entries more than one step past it.
  5. *Picked from many:* one cell of a 43-test read. **Check:** an unseen design window, then the
     holdout.
- **Declared limits:**
  - MEIC history has not passed validation, so a pass is provisional.
  - The replay ticks once a minute; an offset that crosses between minutes is missed.
  - The centre reads the shorts only; wings are fixed width.
  - Delta is computed from mids (`core.chaindelta`) on every history session.
- **Minimum detectable effect:** computed from the design run's spread of session values and
  stated beside the verdict, so a no verdict reads "no effect larger than X".
- **Data and results:** `packages/backtest/scripts/meic_center_offset_item114.py`, queued with
  `run.py queue-chain` after its smoke; the holdout queued by hand after a design pass. Replayed through `runner.run`, so an interrupted run resumes.
  Licensed: results stay under `~/.cherrypick/data/backtest/results/research/item114/`, and this plan
  records the verdict without figures.
- **Decides:**
  - **A fail or no verdict:** the paper split was the era's down days, rounding or noise. Centre
    offset stays a descriptive cut, and nothing is built on it.
  - **A pass in both parts:** the shape carries information. Next is a new item declaring an entry
    rule that uses it, judged on item 111's efficiency bar. That rule cannot be live's 14:00 condor,
    which is almost never below spot. Nothing changes in paper or live by itself.

```register-row
{
  "title": "MEIC's condor centred below spot: does a 16-delta condor whose put sits further out than its call earn more than one centred at spot, entered in the same hour?",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session-hour cell, mean net per trade of entries whose 16-delta condor centre sits more than 0.10% below spot less that of entries centred within 0.10% of spot, in a sampler arm entering 10:00-14:30 whenever its gates allow, at least ten minutes apart on pm-200's strikes, gates and 2x per-side stop; a session's cells averaged into one value",
  "expected": "below-centred entries earn more than at-spot entries of the same session-hour, in up and down sessions alike and beyond strike rounding",
  "sample": "design 2022-05-16..2025-06-30 over the 60 s vendor store, unseen for this question; holdout 2025-07-01..2026-10-12, a second run only after a design pass (the runner spends a holdout before any verdict, so one run cut at a split cannot hold); the question came from paper's regime cuts (2026-11-03..12-02, leaning the same way 08-21..10-16), not part of either window; MEIC history unvalidated; design < 100 sessions holding a cell or < 30 in a subset = no verdict; holdout < 50 or < 15",
  "rule": "All must hold: mean of session values t >= 2.0; positive in each design half; positive among up-closing and among down-closing sessions apart (open = first stored spot sample, close = settlement close, unchanged sessions in neither); positive with below restricted to midpoints more than 2.5 points further below spot than the threshold (offset x entry spot); positive at 1.5x fees and slippage; >= 100 sessions holding a cell and >= 30 in each subset. Holdout: the same checks without the halves, >= 50 sessions and >= 15 a subset. Reported, never judged: above against at, thresholds 0.05% and 0.20%, VIX terciles, years, entry hours, the share within one strike step, the kit's three bars on sampler",
  "mechanism": "MEIC picks each short by delta, so a centre below spot means the 16-delta put sits further out than the 16-delta call: downside is priced steeply against upside, and the put side collects more premium per point of room than it pays out intraday",
  "rivals": [
    {
      "explanation": "down days: more put room loses less in a selloff",
      "check": "must hold among up-closing and down-closing sessions apart"
    },
    {
      "explanation": "time of day: below-spot entries cluster in the morning",
      "check": "cells are session-hours, never whole sessions"
    },
    {
      "explanation": "volatility level",
      "check": "reported by VIX tercile; a pass carried by one tercile is said so"
    },
    {
      "explanation": "strike rounding on the five-point grid",
      "check": "must hold on entries more than one strike step past the threshold"
    },
    {
      "explanation": "picked from many paired tests",
      "check": "an unseen design window, then the holdout"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/meic_center_offset_item114.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_center_offset_item114_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring an entry rule, which carries its own."
}
```

### 115. Does a defined-risk collar on SLV shares improve a long position after costs, against shares alone, a put alone and a covered call?

*Source: the user, 2026-12-03, pricing an SLV collar fresh and asking whether it can be backtested on
data we already hold. Item 55 tested an index collar on SPY shares and confirmed none of its five
tests; this is the same question on a different underlying, where silver's call skew may change what a
call pays for. Declared here before any replay reads it.*

**What was seen first, said out loud.** One live quote on 2026-12-03 priced a collar at a small net
credit, its call further from the money than its put. No history has been read for this question. The
store's SLV coverage was looked at only for presence (expiries listed and strikes a chain), never a
price, and the plan step counts the cycles.

- **Question:** for 100 SLV shares, does a collar do better than holding the shares, than the shares
  with the put alone, and than the shares with the call alone, once return is set against tail risk and
  costs are paid?
- **Where the edge would live:** **a skew-funded floor**. SLV's calls priced richer than its equidistant
  puts on the day it was raised, so the call may pay for the put and more. **What would falsify it:** the
  collar's return-per-tail-risk ratio at or below shares alone, or below the put alone's (the cap is not
  worth the funding), or below the covered call's (the floor is not worth the cost), or a worse tail than
  the comparison arm's, in either window.
- **Look-alikes, said out loud:** item 55 (the index collar, failed on every test); the manage package's
  collar, labeled "no tested edge" for that reason; the flies hedge overlay and the curve and contango
  studies, where a hedge's cost ate its edge.
- **Cycles:** one per Friday weekly expiry (the Thursday where the Friday is a holiday). Each is entered
  at the stored session whose days to expiry are nearest 45 and within 40 to 50 (the further out on a
  tie), at that session's end-of-day quotes, and closed at the first session three or fewer days from
  expiry. An expiry with no such session, or where a leg has no two-sided quote at entry, is dropped from
  every arm and counted by reason.
- **The book:** 100 SLV shares at the entry session's raw close, a delta-one stand-in for a long
  position; no dividend is modeled because SLV pays none.
- **Arms**, on the same cycles:
  - **N:** shares alone (the control);
  - **P:** shares and a long put at the listed strike nearest at or below 0.92 of the entry close;
  - **C:** shares and a short call at the listed strike nearest at or above 1.09 of the entry close;
  - **K:** shares, that put and that call. The strikes are chosen by percent of the entry close, never
    by the credit they bring, so the arm's net is whatever the chain gives.
- **Marks and fills:** the store's end-of-day quote mids. Each option leg at mid with the suite's
  slippage (`fees.slippage_dollars`) and per-leg fees each way; shares at the raw close, no slippage on
  the share leg beyond the suite's stock fee. A leg without a two-sided quote at the close is priced
  adversely (a short at intrinsic plus its entry spread, a long at intrinsic less it, never below
  zero), and the count is reported. Stress: 1.5x fees and a quarter of the spread.
- **Measured:** each cycle's net in basis points of 100 x the entry close (the share move plus the
  options' net of costs), each arm's mean, win share, worst cycle and worst-20% mean, and beside them
  what the options gave up on average and in the cycles where the shares lost. The score is the
  **ratio**: the mean over the absolute mean of the worst 20% of cycles, the denominator never under
  one basis point.
- **Windows:** the backtest config's own, declared once and never tuned: design 2022-05-16 to
  2025-06-30; holdout 2025-07-01 to 2026-10-12 (by entry date), read once and only for a test the design
  passed: a test whose design did not pass is not judged on it, and nothing of the holdout is reported
  for it. Fewer than 40 cycles in a window is no verdict.
- **Pass-or-fail rule:** 3 tests (K against N, K against P, K against C), Holm at 0.05 on the one-sided
  p that K's ratio is not above the other arm's, from a seeded stationary bootstrap of the paired cycles
  (10,000 resamples, mean block of 7 cycles, since a 45-day hold spans about seven weekly entries). In
  the design: the ratio difference above zero under Holm; above zero at the stress; above zero with the
  five cycles on which K gained most removed; and K's worst-20% mean no worse than the other arm's. Then
  in the holdout: the difference above zero at p < 0.05 with the tail no worse. The collar's one word is
  `pass` only when K is confirmed against all three arms. Each arm's own numbers are reported, not judged.
- **Declared limits (B11):** weekly entries overlap, so the independent cycles are about one per 45 days,
  far fewer than the count, and the tests are coarser than their size suggests; once-a-session marks and
  no managing before the close; early assignment is not modeled; strikes by percent, not delta, because
  the end-of-day store carries quotes only; one underlying, one metal, so a pass says nothing about
  other funds; a weekly listed fewer than 45 days out is not enterable at 45, so the nearest within 40
  to 50 is used and the entry count by days-to-expiry is reported; the windows are cut by entry date and a
  cycle is held up to about 45 days, so the last design cycles exit after the split and the holdout's
  prices touch both windows, which makes a design pass and its confirmation slightly more correlated
  than two disjoint spans would be.
- **Data:** the licensed `eod_chains.db` paths for SLV (`fetch-chain-paths`, by this script's `plan`)
  and SLV's raw daily closes from the technicals history store; no other fetch. Results stay under
  `~/.cherrypick/data/backtest/results/research/item115/`; the register records the verdict only.
- **Decides:**
  - **K confirmed against N, P and C:** a proposal, not an arm: it names the edge and the boundary it
    would land on, and a forward check is declared by a new item.
  - **K confirmed against N only:** a vertical or the put alone may be the better hedge; nothing is built.
  - **Nothing confirmed:** the SLV collar stays an untested hedge, and the rule sheet's numbers rest on
    convention alone.

```register-row
{
  "title": "Does a defined-risk collar on SLV shares improve a long position after costs, against shares alone, a put alone and a covered call?",
  "legacy": false,
  "setup": "portfolio-hedge",
  "side": "long",
  "structure": "collar",
  "window": "monthly",
  "measure": "per cycle (one per Friday weekly expiry, entered at 40 to 50 days to expiry, closed three or fewer days before it), the ratio of the mean net to the absolute mean of the worst 20% of cycles, for 100 shares with a put about 8% below and a call about 9% above, against the same shares with no options, with the put alone and with the call alone",
  "expected": "the collar's ratio is above shares alone, above the put alone and above the covered call, because SLV's calls pay for a floor",
  "sample": "design 2022-05-16..2025-06-30 over SLV's end-of-day chain paths, unseen for this question; holdout 2025-07-01..2026-10-12, read once and only for a test the design passed; fewer than 40 cycles in a window is no verdict",
  "rule": "3 tests (K against N, P and C), Holm at 0.05 on the one-sided p that K's ratio is not above the other arm's, from a seeded stationary bootstrap of the paired cycles (mean block 7, 10,000 resamples): a design pass also needs the ratio difference above zero at 1.5x fees and a quarter of the spread, above zero with K's five best cycles removed, and K's worst-20% mean no worse than the other arm's; confirmed only by the holdout's same sign at p < 0.05 with the tail no worse",
  "mechanism": "silver's calls are priced richer than its equidistant puts, so the short call may fund the put with a credit left over, and the cap costs little where the call is rarely reached",
  "rivals": [
    {
      "explanation": "the period's silver trend, not the structure",
      "check": "shares alone and the covered call run on the same cycles; K must beat both"
    },
    {
      "explanation": "a few large moves carry the mean",
      "check": "must hold with K's five best cycles removed"
    },
    {
      "explanation": "overlapping weekly entries inflate the sample",
      "check": "block bootstrap of mean block 7, and the limit is stated"
    },
    {
      "explanation": "costs",
      "check": "must hold at 1.5x fees and a quarter of the spread"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/slv_collar_item115.py"
  ],
  "tests": [
    "packages/backtest/tests/test_slv_collar_item115_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring an entry rule, which carries its own."
}
```

### 116. Does an SLV collar entered only when the call's implied vol is above the put's do better than shares, a put alone, a covered call and the collar entered otherwise?

*Source: the user, 2026-12-03, after item 115's verdict, asking whether the collar would do better if it
were entered only when calls are priced above puts. Declared here before any filtered replay is read.*

**What was seen first, said out loud.** Item 115 failed on every test, and its design window was read:
each arm's numbers over all its cycles. Its holdout was never read. This filter was thought of after
that reading, so the design window is not unseen for this question, and a design pass here is weaker
evidence than a first one. The holdout is untouched and is the confirmation. No cycle's implied vol or
skew has been computed.

- **Question:** on the cycles where the 109% call's implied vol is above the 92% put's, does the SLV
  collar beat shares alone, the put alone and the covered call, and beat the collar on the cycles where
  it is not?
- **Where the edge would live:** **a skew-funded floor**, in the cycles where the skew is on the call
  side. **What would falsify it:** the call-rich collar's ratio at or below any of the three arms' on the
  same cycles, or at or below the collar's own ratio on the other cycles, or a worse tail than the
  comparison arm's, in either window.
- **Look-alikes, said out loud:** item 115 (the same arms and cycles without the filter, failed); item
  55 (the index collar, failed); the gex sign gate, a filter that hurt where it was tried.
- **Cycles and arms:** exactly item 115's: one per Friday weekly expiry, entered at the stored session
  nearest 45 days to expiry within 40 to 50, closed at the first session three or fewer days out, arms
  N, P, C and K with the put at the strike nearest at or below 0.92 of the entry close and the call at
  the strike nearest at or above 1.09, the same marks, fills, fees and stress. The script reuses item
  115's cycle replay and adds only the filter and the fourth test.
- **The filter:** the **skew** of a cycle is the implied vol of its call minus the implied vol of its
  put, each inverted by `bs.implied_vol` from the entry session's quote mid, at that session's close, a
  flat 4% rate, no dividend, years as days to expiry over 365. A cycle is **call-rich** when its skew
  is above zero and **other** when it is zero or below. A cycle where either leg's vol cannot be
  inverted (a mid under intrinsic or at the bound) is dropped from both groups and counted as
  `no_skew`. The 4% rate is declared once, never tuned.
- **Windows:** item 115's, by entry date: design 2022-05-16 to 2025-06-30; holdout 2025-07-01 to
  2026-10-12, opened once and only for a test the design passed. Fewer than 40 call-rich cycles, or
  fewer than 40 other cycles, in a window is **no verdict**, and the 40-cycle floor stays whatever the
  filter keeps.
- **Pass-or-fail rule:** 4 tests, Holm at 0.05: K against N, P and C on the call-rich cycles (the
  paired bootstrap of item 115) and K's ratio on the call-rich cycles against K's ratio on the other
  cycles (the same stationary bootstrap, each group resampled apart, mean block 7, 10,000
  resamples), each test seeded 116 plus its place in the list (116 to 119). In the design each difference above zero under Holm, above zero at the stress, above zero
  with the call-rich K's five best cycles removed, and the call-rich K's worst-20% mean no worse than
  the comparison's. In the holdout, the same without Holm, at p < 0.05. The one word is `pass` only when
  all four are confirmed.
- **Reported, never judged:** the share of cycles that are call-rich, K's net credit on each group, each
  arm's own numbers on the call-rich cycles, and the filter recomputed at a flat 0% and 5% rate.
- **Declared limits (B11):** item 115's, with fewer cycles: weekly entries overlap, so the independent
  call-rich cycles are far fewer than the count, and the holdout is likely to keep fewer than 40 of them,
  which ends in no verdict by the declared floor; implied vol from an end-of-day quote mid is noisy for a
  wide spread; the rate is a stand-in; and the filter keeps the cycles of one regime, so a pass says
  nothing outside the call-rich ones.
- **Data:** item 115's paths and SLV closes, the licensed `eod_chains.db` and the technicals history
  store; no new fetch. Results stay under `~/.cherrypick/data/backtest/results/research/item116/`; the
  register records the verdict only.
- **Decides:**
  - **Confirmed on all four:** a proposal, not an arm: a call-skew gate on an SLV collar, with a forward
    check declared by a new item.
  - **No verdict on the holdout:** the filter is neither shown nor refuted; the design's reading stays a
    hypothesis, and the SLV collar stays an untested hedge.
  - **Failed:** a skew filter does not rescue the collar on this history.

```register-row
{
  "title": "Does an SLV collar entered only when the call's implied vol is above the put's do better than shares, a put alone, a covered call and the collar entered otherwise?",
  "legacy": false,
  "setup": "portfolio-hedge",
  "side": "long",
  "structure": "collar",
  "window": "monthly",
  "measure": "per weekly cycle entered at 40 to 50 days to expiry and closed three or fewer days before it, on the cycles where the 109% call's implied vol (Black-Scholes from the entry mid, a flat 4% rate, no dividend) is above the 92% put's, the ratio of the mean net to the absolute mean of the worst 20% of cycles, for the collar against shares alone, the put alone and the call alone, and against the collar on the cycles where the call's implied vol is not above the put's",
  "expected": "the collar's ratio on call-rich cycles is above shares, the put alone and the covered call, and above the collar's own ratio on the other cycles, because a richer call funds the floor and more",
  "sample": "design 2022-05-16..2025-06-30 over SLV's end-of-day chain paths, read once before for item 115's unfiltered arms; holdout 2025-07-01..2026-10-12, never read, opened once and only for a test the design passed; fewer than 40 filtered cycles, or fewer than 40 unfiltered ones, in a window is no verdict",
  "rule": "4 tests, Holm at 0.05: the collar against shares, the put and the call on the call-rich cycles (the one-sided p from item 115's seeded paired stationary bootstrap, mean block 7, 10,000 resamples) and the collar's ratio on call-rich cycles against its ratio on the other cycles (the same bootstrap with each group resampled apart). A design pass needs each difference above zero under Holm, above zero at 1.5x fees and a quarter of the spread, above zero with the call-rich collar's five best cycles removed, and the call-rich collar's worst-20% mean no worse than the other arm's. Holdout: the same checks without Holm, at p < 0.05. `pass` only when all four are confirmed. Reported, never judged: the share of cycles that are call-rich, the collar's net credit on each group, and the filter at a flat 0% and 5% rate",
  "mechanism": "when calls are priced richer than puts the short call pays for the floor with room to spare, so the collar costs less of its upside for the protection it buys",
  "rivals": [
    {
      "explanation": "call-rich cycles are the up-trending ones, so the arms differ by trend, not skew",
      "check": "shares, the put and the call run on the same call-rich cycles and the collar must beat each; the collar's own comparison across groups isolates the filter"
    },
    {
      "explanation": "a few large moves carry the mean",
      "check": "must hold with the call-rich collar's five best cycles removed"
    },
    {
      "explanation": "a model rate sets the sign of the skew",
      "check": "the filter at a flat 0% and 5% rate is reported beside the judged 4%, never used to choose"
    },
    {
      "explanation": "costs",
      "check": "must hold at 1.5x fees and a quarter of the spread"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/slv_collar_skew_item116.py"
  ],
  "tests": [
    "packages/backtest/tests/test_slv_collar_skew_item116_script.py"
  ],
  "results": []
}
```

### 118. The flyagonal: a call broken-wing butterfly above SPX and a put diagonal below it across a weekend, out at a quarter of its risk

*Source: Steve Ganz on Theta LIVE, 2026-11-30 (https://www.youtube.com/live/VbpSmw959u0), with his
earlier flyagonal videos (https://youtu.be/y_7vCLAcc9c, https://youtu.be/OQj-AWM4Pkk) and Karl Domm's
rebuild of it (https://youtu.be/Bv50uf9sJ-Y), reviewed by the user 2026-12-06. Declared here before any
replay reads it.*

**What was seen first, said out loud.** Only the videos and one Friday's broker quotes, read in chat
on 2026-12-06 to price a single example (2026-12-04's close, after the window ends). No stored history
has been read for this question, so both parts of the window are unseen. His claims, none of them
ours: a high win rate and a large first-year return from 2025-05, then a deep drawdown from the
April rally, and a student's no-adjustment backtest from 2020 that he says broadly agreed.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 35 (the bwb module's put
broken-wing butterfly, weekly), 38 and 91 (weekly calendars), 52 (diagonals across a report) and 54
(the front/back IV ratio), all failed; item 20 (a weekly fly bought with the trend) failed too. None
held a call butterfly above spot and a put diagonal below it as one position, and none crossed a
weekend with the diagonal. So this is a new structure, not a retest. Its butterfly half is close to
item 35's on the other side of spot, which is why rival 3 is checked.

**The trade, as he placed it on 2026-11-30.** SPY at 732.12, eleven days to the short expiry: buy the
734 call, sell two 740 calls, buy the 747 call (Friday Dec 11); sell the 726 put on the Friday, buy
the 725 put on the Monday after (Dec 14). The short calls showed a delta of +0.39 and the short put
-0.40. He takes profit at a quarter of the platform's maximum loss, does not stop, and adjusts by
hand about a third of the time; the strikes that day came from an AI search over many variations.
His stated rule of thumb (wings of 40 and 50-60 points, strikes 10-20 points either side) and his
2025 version (the short put about 3% below, the long at twice the days) are each a different
placement; the user chose the placed trade as the one to judge, by delta, on 2026-12-06.

- **Question:** does the flyagonal as he placed it, opened every week at the same tenor, earn more
  than the bill on the risk it holds, beyond its own delta, after costs?
- **Where the edge would live:** a **risk premium** in two pieces. The butterfly's two short calls
  sell short-dated variance a little above spot, where it is paid for on average. The diagonal sells
  the Friday put and buys the Monday put one strike lower, a weekend apart, which pays only if the
  near expiry is priced richer than the weekend it spans. The quarter-of-risk target and the time
  exit are payoff shaping, measured against holding (rival 4), never counted as the edge.
- **The arm, `placed`:** SPX on SPXW, one unit a week.
  - Entry: the week's first session (Monday, or the next session that week when the Monday is a
    holiday or an early close), at the 12:30 ET bar.
  - Short expiry: the following week's weekly expiry (the Friday eleven days out, or the Thursday
    before a Friday holiday). Long expiry: the next session's expiry after it. A week whose short or
    long expiry falls on an early close is not entered (half days are not traded).
  - Strikes, from the short expiry's chain at the entry bar: two short calls at the call whose delta
    is nearest +0.39, one long call 0.82% of spot below them and one 0.96% above (his 6 and 7 SPY
    points as shares of spot), each the listed strike nearest; one short put at the put whose delta
    is nearest -0.40; one long put on the long expiry 0.14% of spot below it (his one SPY point),
    the listed strike nearest and under the short.
  - Exit: at the first five-minute bar after entry where closing it nets at least a quarter of its
    maximum loss; otherwise at the 15:45 bar three sessions before the short expiry (fifteen minutes
    before an early close), or the first later bar that prices every leg.
  - Maximum loss: the position's worst value at the short expiry with the long put at its intrinsic
    value, less the entry cost. It is both the target's base and the buying power the bars read.
  - Fill: mid with core's slippage (`fees.slippage_dollars`, the SPX verdict fill), core's fee
    schedule; working and mid reported beside it.
- **Windows as a split on one run:** entries 2020-01-06 to 2026-11-02, each week's short expiry on or
  before 2026-11-16 (the stores' last session as declared), cut at 2025-07-01: design before it,
  holdout from it, read only after a design pass. The stores: the full set's SPXW near part (1-7 days
  out, read on the five-minute grid) and middle part (8-90 days out), refreshed nightly; no fetch.
- **The rule, the kit's three bars** (`RULE` in the script): capital (net less the bill on the maximum
  loss held) and delta (net less the entry delta financed on the same capital), each with t at least
  2.0; tail (the 99th-percentile one-year drawdown under a year of mean net, the sample's own trades
  per year, 10,000 resamples, seed 118). The design part needs at least 150 trades, the holdout 40, or
  no verdict. A pass needs every bar in the design part, then in the holdout.
- **Coverage floor:** every leg two-sided at the entry bar, or the week is unpriced; a part where more
  than a tenth of its planned weeks are unpriced is no verdict, said so.
- **Reported, never judged** (each on the same weeks as the judged trade, over the parts the verdict
  read):
  - the working and mid fills; fees and slippage at 1.5x and 2x (`cost_stress`);
  - neighbours: the short calls at +0.34 and +0.44, the short put at -0.35 and -0.45, flagged a
    plateau or a lone peak; the placed trade by share of spot rather than delta;
  - `no_weekend` (the long put on the Friday, a vertical), `no_target` (held to the time exit) and a
    target of a tenth of risk (his 2025 rule), each as a paired difference;
  - the weeks SPX rose and fell, and the third with the smallest and the largest move, apart;
  - how many closed at the target, the year-by-year long run, and the minimum detectable effect.
- **Rival explanations, each with its check:**
  1. *Upward drift:* the butterfly sits above spot, so a rising sample pays it. **Check:** the delta
     bar, and the up and down weeks reported apart; a pass carried by up weeks alone is said so.
  2. *Calm markets:* short variance pays while moves are small and gives it back in a fast one.
     **Check:** the tail bar, and the largest third of moves reported; his own losses came in the
     April rally.
  3. *It is item 35 again:* a short-dated broken-wing butterfly already failed at real quotes.
     **Check:** `no_weekend` takes the diagonal's weekend out, and the neighbours move the calls; a
     pass that lives only in the butterfly is said so.
  4. *The target makes the win rate, not the money:* **Check:** `no_target` on the same weeks; the
     verdict reads net, never wins.
  5. *Chosen from his best trade and his best year:* the shape is read off one trade placed in a
     calm, rising stretch. **Check:** the design window is mostly before he traded it live; the
     holdout overlaps his live record and is read only after a design pass.
- **Declared limits:**
  - No adjustments and no AI strike search; his live trades did both, so this tests the unmanaged
    rule, as the student's backtest did.
  - Delta comes from the store's delta column at the entry bar. The stores hold no underlying, so
    spot is the short expiry's put-call parity forward at the bar. It sits above spot by the carry to
    that expiry (rates less dividends), more since rates rose; the wings and the out-of-the-money test
    are measured from it, and the move is forward to forward on one expiry, so the carry mostly
    cancels there.
  - Bars are five minutes apart; a target crossed between two is taken at the next, at that bar's
    price.
  - The stores keep a band of strikes around the money (the near part narrower than the middle).
    After entry, a long leg past the far out-of-the-money end of the bar's listed strikes is sold at
    nothing; a missing short leg leaves the bar unpriced. A week no bar prices before the short
    expiry's session is unpriced and counted against the coverage floor.
  - The maximum loss takes the Monday put at its intrinsic value, so it overstates the loss a little;
    the capital bar's bill and the target's base are both on that overstated figure.
  - Two positions overlap from the second week's Monday to the first's Tuesday exit; each trade
    carries its own buying power.
  - The holdout is one underlying's short window; the name split does not apply. The study sizes
    nothing, so no maximum size is reported. No input reflects only today's state.
- **Minimum detectable effect:** computed from the design part's spread of net beyond delta and
  stated beside the verdict, so a no verdict reads "no edge larger than X".
- **Data and results:** `packages/backtest/scripts/flyagonal_item118.py`, its chain (plan, smoke,
  study) queued by the research queue once this merges. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item118/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A fail or no verdict:** the flyagonal as placed, unmanaged, has no edge at this tenor; nothing
    is built. Whether his adjustments carry it stays untested, and a strike and tenor sweep is a new
    item only if a neighbour reads clearly better, said out loud as a search.
  - **A pass in both parts:** the structure earns beyond its delta and the bill. Next is a new item
    for a paper arm (a module or an automation) with its forward check declared before it trades;
    nothing trades from this result alone.

```register-row
{
  "title": "The flyagonal: a call broken-wing butterfly above SPX and a put diagonal below it across a weekend, out at a quarter of its risk",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "broken-wing-butterfly",
  "window": "weekly",
  "measure": "per week, the net of one SPXW flyagonal opened at the week's first session at 12:30 ET: two short calls at delta +0.39 with long calls 0.82% of spot below and 0.96% above on the Friday eleven days out, a short put at delta -0.40 on that Friday and a long put 0.14% of spot lower on the next session's expiry; closed at the first five-minute bar netting a quarter of its maximum loss, else at 15:45 three sessions before the short expiry; mid plus core's slippage and fees",
  "expected": "net beyond the bill on its maximum loss and beyond its financed entry delta, with a tail inside the bar",
  "sample": "entries 2020-01-06..2026-11-02 (short expiries by 2026-11-16) over the full set's SPXW near and middle stores, one run cut at 2025-07-01; design >= 150 trades, holdout >= 40, read only after a design pass; unseen for this question; weeks unpriced above a tenth of a part = no verdict",
  "rule": "The kit's three bars (capital and delta t >= 2.0, tail at the 99th percentile, 10,000 resamples, seed 118) in the design part, then the holdout. Reported, never judged: working and mid fills, cost stress, call and put delta neighbours, placement by share of spot, no weekend, no target, a tenth-of-risk target, up and down weeks, quiet and large moves, the long run, the MDE",
  "mechanism": "the butterfly's short calls sell short-dated variance just above spot, and the diagonal sells the Friday put against the Monday put a weekend later; both are paid only if implied variance runs above what the week realises",
  "card": {
    "purpose": "Test a popular two-part SPX income trade, a call broken-wing butterfly above the market with a put diagonal below it, exactly as its author placed it, opened weekly and left unmanaged.",
    "hypothesis": "The short calls and the weekend diagonal collect more premium than the moves they live through cost, so the trade earns more than Treasury bills on its risk, beyond its small delta, after fees and slippage.",
    "hope": "A steady weekly income trade on SPX that holds up outside the calm stretch its author first traded it in.",
    "if_pass": "Declare a paper arm for it, in a module or an automation, with its forward check written before it trades.",
    "if_fail": "Nothing is built; the unmanaged flyagonal joins the failed butterflies and calendars, and only a clearly better neighbour would justify a further search."
  },
  "rivals": [
    {
      "explanation": "upward drift pays a butterfly above spot",
      "check": "the delta bar, and up and down weeks reported apart"
    },
    {
      "explanation": "calm markets pay short variance and a fast move takes it back",
      "check": "the tail bar, and the largest third of moves reported"
    },
    {
      "explanation": "it is item 35's failed broken-wing butterfly again",
      "check": "no_weekend and the call-delta neighbours reported on the same weeks"
    },
    {
      "explanation": "the target makes the win rate, not the money",
      "check": "no_target on the same weeks; the verdict reads net only"
    },
    {
      "explanation": "the shape was read off one trade in a calm, rising stretch",
      "check": "a design window mostly before his live trading, then the holdout only after a design pass"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/flyagonal_item118.py"
  ],
  "tests": [
    "packages/backtest/tests/test_flyagonal_item118_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring a paper arm, which carries its own.",
  "results": []
}
```

### 119. Does the change in the consensus EPS estimate before a report predict the surprise and the move?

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

### 120. Item 27's decay exit read forward in paper, against the fixed target beside it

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

### 121. Weeklyput's experiment as the weekly-put automations, each judged forward on its own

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

### 122. An SPX 0DTE put spread sold at the expected move at 10:00 and held to the close, or taken at a profit target

*Source: a request the user received on 2026-12-07, pointing to a public tastylive video (credited
in strategy-sources.md). The trade as asked: 30 minutes after the open, sell an SPX 0DTE put spread
at the expected move and hold it through the close. The video sells one $20-wide spread a day at
10:00 ET, with the short at several definitions of the expected move (VIX- and VIX1D-based, and a
blend of 0DTE straddle and strangle prices). It closes at a 10%, 25% or 50% profit target or lets the
spread expire, at mid, with no costs. The transcript was read in scratch and deleted after this was
written. Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this
structure and window. The nearest closed evidence:
- **Item 110** (failed) sold a put spread across the weekend's closure. Its fail branch closed the
  one-session SPX premium in both its forms, and asks a return to it for a new mechanism.
- **Item 22** (failed) sold a 10-delta SPX condor across every 1DTE night.
- **Items 23 and 24** (failed) moved MEIC's 0DTE condor to other deltas and other entry slots, the
  10:00 morning slot among the references; mornings trailed the afternoon.
- **Items 77 and 78** (failed) sold a weekly index put and put spread on the three bars.

**Why this is not item 110's or item 22's question.** Those held a position across a closure, where
the premium would be paid for the hours the index cannot trade. This holds no closure: it sells the
session's own remaining variance from 10:00 to 16:00, on one side, at a strike set by the session's
own straddle. Items 23 and 24 sold both sides at a fixed delta with MEIC's per-side stop; this sells
the put side only, unstopped, with the strike set by the move rather than by delta. MEIC's studies
replayed these same 0DTE sessions, so **any pass is provisional**.

- **Question:** does a $20-wide SPX 0DTE put spread, sold at 10:00 ET with its short at the expected
  move, earn on its capital after costs, and beyond what its own delta held in the index earns from
  10:00 to its exit? Held to the close, or taken at 25% or 50% of its credit?
- **Where the edge would live:** the **intraday variance premium** on the put side. The 10:00
  straddle prices the rest of the session; if the index moves less than that on the way down, a put
  sold at the move keeps more than it pays. **Not** the drift: the delta bar takes that out.
- **The entries:** every regular session from 2022-05-16 (item 110's start, and the backtest's
  declared design window's) through 2026-12-04 in `SPX-60s-full.db`, the full set's same-day store.
  A session the store holds no same-day expiry for is a skip, counted. Early closes are left out (half days are not traded). A session's entry
  is its 10:00 ET sample of the same-day expiry.
- **The expected move (the user's calls, 2026-12-07):** 0.85 of the at-the-money 0DTE straddle at
  mid, from the 10:00 chain alone: the call's and the put's mids at the listed strike nearest spot
  that quotes both two-sided, the lower strike on a tie. The 0.85 is the convention behind the
  trading platforms' expected-move figure; the straddle itself is close to the mean absolute move,
  so this sits near two thirds of a standard deviation, not a full one. The video's VIX and VIX1D variants are left out: the store holds no VIX1D,
  and its intraday VIX comes from two sources with no marker of which. The video's blended formula
  is not rebuilt, since its hosts were unsure of its constant.
- **The structure (the video's, nothing tuned):**
  - Sell the highest two-sided put at or below spot less the expected move, and buy the put **20**
    points under it. One spread.
  - The long must be two-sided, both legs must carry a delta, and the credit must lie between zero and
    the width. An entry failing any of these is skipped and counted.
  - No stop and no adjustment.
- **Three arms on the same entries (the user's call, 2026-12-07), Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled. The trade as asked.
  - **`pt25`** and **`pt50`:** bought back at the first minute from 10:01 through 15:59 whose
    buy-back mid is at most 75% (50%) of the entry credit, both legs two-sided; held to the close
    otherwise. The video's middle and top targets. Its 10% target is left out: on a spread this far
    out, a tenth of the credit is mostly costs.
  - Holm's step-down at 0.05 runs on each arm's design p, the larger of its capital and delta p. An
    arm the kit passes but Holm refuses fails, and its holdout is not read.
- **Costs and fills:** the verdict fill. Mid, less core's slippage (`fees.slippage_dollars`) on each
  fill. Core's fee schedule: the open fee, the index exchange and regulatory fees on every leg, none to
  close, $5 per in-the-money leg at settlement. The script states its costs config, so the home config
  cannot move a verdict.
- **What each trade carries to the kit:**
  - its net in whole-position dollars;
  - its buying power, the width less the credit;
  - one day held (the bill on one day's capital);
  - the Treasury 3-month yield before the session as the bill;
  - its **financed delta**, the control: the spread's entry delta in index shares, from each leg's
    stored delta, times the index's move from the 10:00 spot to the arm's exit (the settlement close,
    or the spot at the buy-back minute), plus the bill on the same capital.
- **The rule (`RULE`):** the kit's three bars on each arm over one run, cut at **2025-07-01** (the
  backtest's declared design and holdout split): capital, tail and delta, t bar 2. Fewer than 100
  design trades or 50 holdout trades is no verdict. The tail bar is a year of trades at the sample's
  own rate, 10,000 resamples, seed 122. The holdout is read only after a design pass, Holm included.
  A pass needs every bar in every part read.
- **Coverage floor:** per arm, a part where more than 10% of its sessions could not be priced is no
  verdict for it. A session skipped whole counts against every arm. A session whose expected-move put
  lies past the store's 40 strikes either side of spot is a skip, counted here.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm's sessions, mean net, win share, mean credit and mean expected move, by year (the kit's
    long run);
  - the five worst sessions per arm, each with its financed delta;
  - `pt25` and `pt50` less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle (the full straddle among them),
    and 10 and 30 wide.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose over the window. **Check:** the delta bar.
  - *The tail:* a few sessions that fell through the move decide it. **Check:** the tail bar, and the
    five worst sessions.
  - *A calm span:* **Check:** the design holds 2022's bear market; the holdout holds April 2025's
    selloff; results by year are reported.
  - *Fills:* a far put spread is quoted a few ticks wide, and the targets cross it twice. **Check:**
    the verdict fill concedes slippage on every fill; mid is reported beside it.
  - *A chosen setting:* **Check:** the width, entry time and targets are the video's, the move is the
    plainest one the chain gives, and the neighbors are reported, not judged.
- **Declared limits:**
  - The replay ticks once a minute; a target touched and lost between minutes is missed, and a target
    is filled at the minute's mid less slippage, not at the limit.
  - Delta is the store's: the vendor's at the instant, or computed from mids (`core.chaindelta`) on
    the vendor's Value tier; null where its IV failed, and a leg without one skips the session.
  - Spot is the vendor's underlying on the same instant as each sample.
  - The settlement close is the store's: the index's end-of-day close where the vendor's index tier
    allows it, otherwise the session's last underlying price, each labeled. How many sessions
    settled on each is reported beside the verdict.
  - A position is never open past the session. A settlement close missing from the store skips the
    session, counted.
  - One day of bill on a six-hour hold overstates the bill slightly, against the trade.
- **Data and results:** `packages/backtest/scripts/em_put_spread_item122.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten sessions, then the study). It reads only
  `SPX-60s-full.db` and the Treasury curve. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item122/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass (provisional):** the put side of the intraday premium pays at the move. It becomes a
    proposal, not an arm: an XSP paper automation sized to the 2:1 rule, since a $20 SPX spread risks
    several times the per-trade cap, with a declared forward check. If more than one arm passes, the
    one the paired read favors is proposed.
  - **A fail or no verdict:** what the spread earns at the move is its drift, or nothing after costs.
    With items 23 and 24 this closes the fixed-time 0DTE short premium at 10:00, both sides and the
    put side alone. A return to it needs a new mechanism.
- **Result (2026-12-07): failed, every arm, by the declared rule.** The holdout was not read for the
  verdict.
  - `hold`, `pt25` and `pt50` each failed the capital, tail and delta bars in design.
  - Holding to the close earns about nothing after costs. The profit targets bank a share of the
    credit on most days, still take the near-full loss on the days the put settles in the money, and
    do worse than holding on the same sessions.
  - The fail branch above applies: with items 23 and 24 the fixed-time 0DTE short premium at 10:00 is
    closed, both sides and the put side alone.
  - **No clean holdout is left.** After the design failed, the owner asked for the holdout and the
    combined window to be read beside it. Every arm failed every bar there too, and the study is
    marked `holdout_seen` on its register row.

```register-row
{
  "title": "An SPX 0DTE put spread sold at the expected move at 10:00 and held to the close, or taken at a profit target",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 10:00 at-the-money straddle mid, long 20 points under, sold at 10:00 ET on every regular full session 2022-05-16 to 2026-12-04; held to the close, or bought back at the first minute whose mid is at most 75% or 50% of the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index from 10:00 to its exit",
  "sample": "one run cut at 2025-07-01; < 100 design or < 50 holdout trades = no verdict; > 10% of a part's sessions unpriced = no verdict for that arm; any pass provisional (MEIC's studies read these sessions)",
  "rule": "RULE: the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 122; Holm at 0.05 across the three arms on each design part's larger of capital and delta p; holdout read only after a design pass",
  "mechanism": "the 10:00 straddle prices the rest of the session's variance; if the index falls less than that, a put sold at the move keeps more than it pays",
  "card": {
    "purpose": "Test the 0DTE put spread sold at the expected move at 10:00, held or taken at a profit target, after costs.",
    "hypothesis": "A put spread sold at the session's own expected move earns on its capital and beyond the index drift it carries.",
    "hope": "One of the three exits pays after costs and beyond its delta, in both windows.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule, is proposed with a forward check; nothing changes on its own.",
    "if_fail": "The fixed-time morning 0DTE short premium is closed on the put side too; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index and the index rose",
      "check": "the delta bar against the financed entry delta, 10:00 spot to exit"
    },
    {
      "explanation": "a few sessions through the move decide it",
      "check": "the tail bar and the five worst sessions"
    },
    {
      "explanation": "a calm span",
      "check": "design holds 2022, holdout holds April 2025; results by year reported"
    },
    {
      "explanation": "fills on a far spread, crossed twice by the targets",
      "check": "the verdict fill concedes slippage on every fill; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "width, time and targets are the video's; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/em_put_spread_item122.py"
  ],
  "tests": [
    "packages/backtest/tests/test_em_put_spread_item122_script.py"
  ],
  "results": []
}
```

### 123. Item 122's put spread sold at 14:00, MEIC's live entry time, held or stopped at one, two or three credits

*Source: the user, 2026-12-07, after item 122 failed: move the trade to MEIC's 14:00 live entry and
replace the profit targets with a MEIC-style stop. The user's calls the same day: the short at 0.85
of the 14:00 straddle (item 122's rule), 20 wide, and stops at a loss of one, two and three credits.
Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names two rejected rows with this
setup and structure:
- **Item 122** (failed; its holdout is spent, `holdout_seen`) is this trade at 10:00 with profit
  targets. Its losses came from sessions that settled near the full width, which a target does not cut.
  This item changes two things at once, the time and the exit, and says so: it asks whether the trade
  MEIC's live rule already makes on both sides pays on the put side alone at the move, not which of
  the two changes did it.
- **Item 78** (failed) sold a weekly index put spread on the three bars.
- Also near: **items 23 and 24** (failed) moved MEIC's 0DTE condor to other deltas and other entry
  slots against 14:00; no slot from 12:00 to 13:30 led 14:00.

**Why this is not item 122 again.** Item 122's fail branch closed the fixed-time 10:00 premium and
asked a return for a new mechanism. Two are named here. A 14:00 spread holds two hours of variance, not
six, and the premium left decays fastest in the last two hours. A stop caps a loss that item 122 rode
to settlement. MEIC's studies replayed these same 0DTE sessions, and the owner read item 122's
whole window (the same calendar span) at 10:00 before this was declared, so **any pass is
provisional**.

- **Question:** does a $20-wide SPX 0DTE put spread, sold at 14:00 ET with its short at 0.85 of the
  14:00 straddle, earn on its capital after costs and beyond what its own delta held in the index
  earns from 14:00 to its exit? Held to the close, or stopped at a loss of one, two or three credits?
- **Where the edge would live:** the **late-session variance premium** on the put side, with the
  stop paying for itself by cutting the sessions that fall through the strike. **Not** the drift:
  the delta bar takes that out.
- **The entries:** every regular session from 2022-05-16 through 2026-12-04 in `SPX-60s-full.db`,
  item 122's sessions. A session the store holds no same-day expiry for is a skip, counted. Early
  closes are left out (half days are not traded). A session's entry is its 14:00 ET sample of the
  same-day expiry.
- **The expected move:** item 122's, read at 14:00. 0.85 of the at-the-money 0DTE straddle at mid
  from the 14:00 chain alone: the call's and the put's mids at the listed strike nearest spot that
  quotes both two-sided, the lower strike on a tie.
- **The structure:** item 122's.
  - Sell the highest two-sided put at or below spot less the expected move, and buy the put **20**
    points under it. One spread.
  - The long must be two-sided, both legs must carry a delta, and the credit must lie between zero
    and the width. An entry failing any of these is skipped and counted.
  - No adjustment, and no profit target.
- **Four arms on the same entries (the user's calls, 2026-12-07), Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled. The time change alone.
  - **`stop1`**, **`stop2`** and **`stop3`:** bought back at the first minute from 14:01 through
    15:59 whose buy-back mid is at least 2, 3 or 4 times the entry credit, both legs two-sided: a loss
    of one, two or three credits before costs. Held to the close otherwise. MEIC's live rule stops a
    side when its cost reaches 0.95 of the whole condor's credit, near a loss of one side credit on a
    balanced condor, so `stop1` is its nearest single-side form.
  - Holm's step-down at 0.05 runs on each arm's p, the larger of its capital and delta p. An arm the
    kit passes but Holm refuses fails.
- **Costs and fills:** the verdict fill. Mid, less core's slippage (`fees.slippage_dollars`) on each
  fill, the stop's buy-back included. Core's fee schedule: the open fee, the index exchange and
  regulatory fees on every leg, none to close, $5 per in-the-money leg at settlement. The script
  states its costs config, so the home config cannot move a verdict.
- **What each trade carries to the kit:** item 122's. Its net in whole-position dollars; its buying
  power, the width less the credit; one day held; the Treasury 3-month yield before the session as the
  bill; and its **financed delta**, the control: the spread's entry delta in index shares, from each
  leg's stored delta, times the index's move from the 14:00 spot to the arm's exit (the settlement
  close, or the spot at the stop's minute), plus the bill on the same capital.
- **Windows (the suite's split, the user's rule of 2026-12-07):** the store starts on 2022-05-16,
  after the 2020-01-01 split, so this study has **no design part**. Every session is holdout, judged
  once, on one run: `splits: []`.
- **The rule (`RULE`):** the kit's three bars on each arm over the one part: capital, tail and
  delta, t bar 2. Fewer than 100 trades is no verdict. The tail bar is a year of trades at the
  sample's own rate, 10,000 resamples, seed 123. A pass needs every bar, Holm included.
- **Coverage floor:** per arm, a part where more than 10% of its sessions could not be priced is no
  verdict for it. A session skipped whole counts against every arm. A session whose expected-move put
  lies past the store's 40 strikes either side of spot is a skip, counted here.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - each arm's sessions, mean net, win share, mean credit and mean expected move, and how many were
    stopped, by year (the kit's long run);
  - the five worst sessions per arm, each with its financed delta;
  - each stop arm less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - each arm by MEIC's VIX band on the session's D-1 Cboe close (the owner's call, 2026-12-07): low up
    to 18, elevated up to 25, high up to 35, crisis above, MEIC's defaults. Never judged, and never
    used to pick sessions: a band filter would be a new study;
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle, and
    10 and 30 wide.
- **Rival explanations, each with its check:**
  - *Drift:* the spread is long the index and the index rose over the window. **Check:** the delta bar.
  - *The tail:* a few sessions that fell through the strike decide it. **Check:** the tail bar, the
    five worst sessions, and the stop arms against `hold` on the same sessions.
  - *A calm span:* **Check:** the window holds 2022's bear market and April 2025's selloff; results
    by year are reported.
  - *Fills:* a stop buys back into a widening market. **Check:** the verdict fill concedes slippage on
    the stop's own minute's quotes; mid is reported beside it.
  - *A chosen setting:* **Check:** the time is MEIC's live entry, the strike, width and costs are
    item 122's, the stops are three declared levels under Holm, and the neighbors are reported, not
    judged.
- **Declared limits:**
  - The replay ticks once a minute; a stop is checked at each minute's mid and filled at that
    minute's mid less slippage, not at a resting stop's price. A move through the stop between
    minutes fills late, against the trade.
  - Delta, spot and the settlement close are the store's, as item 122 states them; how many sessions
    settled on each close is reported.
  - A position is never open past the session. A settlement close missing from the store skips the
    session, counted.
  - One day of bill on a two-hour hold overstates the bill, against the trade.
  - The owner has seen this window's sessions at 10:00 (item 122, every part); nothing from that
    reading sets a value here beyond the user's choice of time and exit.
  - With no design part there is no earlier read to tune against, and none to confirm a pass
    against: a pass is one read of the whole window, and stays provisional.
- **Data and results:** `packages/backtest/scripts/pm_put_spread_stop_item123.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten sessions, then the study). It reads only
  `SPX-60s-full.db`, the Treasury curve and Cboe's published VIX closes (the local market-files copy,
  for the bands). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item123/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass (provisional):** the put side of the late-session premium pays at the move. It becomes a
    proposal, not an arm: an XSP paper automation sized to the 2:1 rule, with a declared forward
    check. If more than one arm passes, the one the paired read favors is proposed. MEIC's live rule
    does not change on it.
  - **A fail or no verdict:** with item 122 this closes the 0DTE put spread at the expected move at
    10:00 and 14:00, held, at a target or stopped. MEIC's condor is not judged here and does not
    change. A return to it needs a new mechanism, such as a filter on which sessions to sell.
- **Result (2026-12-07): failed, every arm, by the declared rule,** judged once on the whole window.
  - `hold` failed the capital, tail and delta bars. `stop1`, `stop2` and `stop3` passed the delta bar
    and failed the capital and tail bars.
  - Against item 122 on the same sessions, the 14:00 entry leaned better than 10:00 without a
    significant difference. The stops left the mean about where holding put it, and cut the yearly
    drawdown, which is why they clear the delta bar; none earns enough on its buying power to carry
    that drawdown.
  - Reported, never judged: by MEIC's VIX band on the D-1 close, the low band earned least and the
    elevated and high bands carried the result.
  - The fail branch above applies: with item 122 the 0DTE put spread at the expected move is closed
    at 10:00 and 14:00, held, at a target or stopped. A return needs a new mechanism; a VIX-band
    filter would be a new declared study, and this reading of the bands cannot choose its band.

```register-row
{
  "title": "Item 122's put spread sold at 14:00, MEIC's live entry time, held or stopped at one, two or three credits",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 14:00 at-the-money straddle mid, long 20 points under, sold at 14:00 ET on every regular full session 2022-05-16 to 2026-12-04; held to the close, or bought back at the first minute whose mid is at least 2, 3 or 4 times the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "the spread earns on its capital and beyond its own delta held in the index from 14:00 to its exit",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part, the store starts 2022-05-16); < 100 trades = no verdict; > 10% of sessions unpriced = no verdict for that arm; any pass provisional (MEIC's studies and item 122 read these sessions)",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 123; Holm at 0.05 across the four arms on each arm's larger of capital and delta p",
  "mechanism": "two hours of variance priced by the 14:00 straddle decay fastest late in the session, and a stop cuts the sessions that fall through the strike before they settle near the width",
  "card": {
    "purpose": "Test item 122's put spread moved to MEIC's 14:00 entry, held or stopped at one, two or three credits, after costs.",
    "hypothesis": "A put spread sold at the session's own expected move late in the day, with a stop, earns on its capital and beyond the index drift it carries.",
    "hope": "A stopped arm pays after costs and beyond its delta, in both windows, where item 122's morning spread did not.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule, is proposed with a forward check; MEIC's live rule does not change.",
    "if_fail": "The 0DTE put spread at the expected move is closed at both times and with every exit tried; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the drift: the spread is long the index and the index rose",
      "check": "the delta bar against the financed entry delta, 14:00 spot to exit"
    },
    {
      "explanation": "a few sessions through the strike decide it",
      "check": "the tail bar, the five worst sessions, and each stop arm against hold on the same sessions"
    },
    {
      "explanation": "a calm span",
      "check": "the window holds 2022 and April 2025; results by year reported"
    },
    {
      "explanation": "a stop buys back into a widening market",
      "check": "the verdict fill concedes slippage on the stop minute's own quotes; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "the time is MEIC's live entry, strike, width and costs are item 122's, three stops under Holm; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/pm_put_spread_stop_item123.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pm_put_spread_stop_item123_script.py"
  ],
  "results": []
}
```

### 124. Item 123's put spread sold only when the prior session's VIX closed above 18, on sessions no study has read

*Source: the user, 2026-12-07, after item 123 failed and its VIX-band reading (reported, never judged)
showed the low band earning least. The user's calls the same day: judge the filter on the store's
unread 2020 to 2022 same-day sessions, trade only above MEIC's low band (D-1's Cboe close above 18),
and keep all four of item 123's exits. Declared here before any of it is computed. No new fetch.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row with this
setup and structure. Near it, by hand:
- **Item 123** (failed) is this trade on every session. Its fail branch named a filter on which
  sessions to sell as the next mechanism, and said its own band reading could not choose the band.
  The floor here was chosen after that reading, so it is judged only on sessions that reading never
  touched.
- **Item 122** (failed) is the trade at 10:00 with profit targets.
- **Item 78** (failed) sold a weekly index put spread on the three bars.

**Why this is not item 123 again.** The trade, strike, width, exits and costs are item 123's
unchanged; only the sessions differ. Item 123 read 2022-05-16 to 2026-12-04, and the band it points to
was seen there. This item judges the filter on the same-day sessions before that window, which the
store holds and no study has read: items 122 and 123 are the only studies on `SPX-60s-full.db`, and
both start on 2022-05-16.

- **Question:** when Cboe's VIX closed above 18 the session before, does item 123's $20-wide SPX 0DTE
  put spread, sold at 14:00 ET at 0.85 of the 14:00 straddle, earn on its capital after costs and
  beyond what its own delta held in the index earns from 14:00 to its exit? Held to the close, or
  stopped at a loss of one, two or three credits?
- **Where the edge would live:** the **late-session variance premium** on the put side when implied
  volatility is high enough that the straddle overprices the last two hours, with the low-VIX
  sessions, where the credit is thin against the costs, left out. **Not** the drift: the delta bar
  takes that out.
- **The sessions:** every regular full session from 2020-01-02 through 2022-05-13 (early closes left
  out; half days are not traded) on which the store lists a same-day SPXW expiry. Most Tuesdays and
  Thursdays in the span listed none; the store's `vendor_unlisted_days` decides, and a day it records
  is not a session and is not counted as a skip.
- **The filter:** a session is traded only when Cboe's VIX close on the trading day before it is
  above 18, the top of MEIC's low band. The close is known before the entry. A session at or below
  18, or without a prior close, is set aside, counted, and never a skip.
- **The entry, expected move and structure:** item 123's. The 14:00 ET sample of the same-day
  expiry; 0.85 of the at-the-money straddle at mid; sell the highest two-sided put at or below spot
  less the expected move and buy the put **20** points under it. The long must be two-sided, both legs
  must carry a delta, and the credit must lie between zero and the width; an entry failing any of
  these is skipped and counted.
- **Four arms on the same entries, item 123's, Holm-adjusted together:**
  - **`hold`:** held to the session's close and cash-settled.
  - **`stop1`**, **`stop2`** and **`stop3`:** bought back at the first minute from 14:01 through
    15:59 whose buy-back mid is at least 2, 3 or 4 times the entry credit, both legs two-sided: a loss
    of one, two or three credits before costs. Held to the close otherwise.
  - Holm's step-down at 0.05 runs on each arm's p, the larger of its capital and delta p. An arm the
    kit passes but Holm refuses fails.
- **Costs and fills:** item 123's. The verdict fill is mid less core's slippage
  (`fees.slippage_dollars`) on each fill, the stop's buy-back included, with core's fee schedule. The
  script states its costs config, so the home config cannot move a verdict.
- **What each trade carries to the kit:** item 123's: net in whole-position dollars, the width less
  the credit as buying power, one day held, the Treasury 3-month yield as the bill, and the financed
  entry delta from the 14:00 spot to the arm's exit as the control.
- **Windows (the suite's split):** every judged session is after the 2020-01-01 split, so this
  study has **no design part**. Holdout, judged once, on one run: `splits: []`. Item 123's sessions
  (2022-05-16 to 2026-12-04) are replayed in the same run under the same filter and reported beside the
  verdict, never judged.
- **The rule (`RULE`):** the kit's three bars on each arm over the one part: capital, tail and
  delta, t bar 2. Fewer than 100 trades is no verdict. The tail bar is a year of trades at the
  sample's own rate, 10,000 resamples, seed 124. A pass needs every bar, Holm included.
- **Coverage floor:** per arm, a part where more than 10% of its traded sessions could not be priced
  is no verdict for it. A session skipped whole counts against every arm. Sessions the filter sets
  aside and days with no same-day expiry are not in the count.
- **Minimum detectable effect:** computed by the run from the spread of its own trades' excess over
  the financed delta (`planned_mde`), stated beside the verdict, so a no verdict reads "no edge larger
  than X".
- **Name split:** not applicable, one index.
- **Reported, never judged:**
  - how many sessions the filter set aside, and why;
  - each arm's sessions, mean net, win share, mean credit, mean expected move and stops, by year
    (the kit's long run);
  - each stop arm less `hold` on the same sessions (mean and t), which decides which arm a pass
    proposes when more than one passes;
  - each arm by MEIC's VIX band on the D-1 close among the traded sessions (elevated, high, crisis);
  - mid beside the verdict fill;
  - how many sessions settled on the index's close and how many on the last underlying price;
  - neighbors, never used to re-choose a setting: the short at 0.70 and 1.0 times the straddle, and
    10 and 30 wide;
  - item 123's window under the same filter: each arm's summary, by year, by band and paired against
    `hold`.
- **Rival explanations, each with its check:**
  - *The floor fitted to item 123's sessions:* the band was picked after seeing them. **Check:** the
    verdict reads only sessions before them, which no study has read.
  - *Drift:* the spread is long the index. **Check:** the delta bar.
  - *The tail:* the window holds the 2020 crash and the 2022 selloff, both high-VIX spans the filter
    keeps. **Check:** the tail bar, the stop arms against `hold` on the same sessions, and results by
    year and by band.
  - *Fills:* a high-VIX stop buys back into wide markets. **Check:** the verdict fill concedes
    slippage on the stop minute's own quotes; mid is reported beside it.
  - *A chosen setting:* **Check:** every setting but the floor is item 123's, the floor is MEIC's own
    band edge, the four exits sit under Holm, and the neighbors are reported, not judged.
- **Declared limits:**
  - The judged sessions are mostly Mondays, Wednesdays and Fridays, the days that listed a same-day
    expiry; item 123's window has every weekday. A weekday effect is not separated.
  - The two windows mix the bands differently. The floor sets aside far fewer of the judged sessions
    than of item 123's, and the judged window holds many more crisis-band sessions (2020's crash) than
    item 123's handful. The verdict leans on bands item 123's reading barely sampled, so it tests the
    filter less sharply than that reading suggests; results by band are reported.
  - The replay ticks once a minute; a stop is checked at each minute's mid and filled at that
    minute's mid less slippage. A move through the stop between minutes fills late, against the trade.
  - Delta, spot and the settlement close are the store's, as item 123 states them.
  - One day of bill on a two-hour hold overstates the bill, against the trade.
  - The floor was chosen after item 123's band reading; nothing else from items 122 and 123 sets a
    value here.
  - With no design part a pass is one read of the judged window, with nothing earlier to confirm it
    against.
- **Data and results:** `packages/backtest/scripts/pm_put_spread_vix_item124.py study`, queued with
  `run.py queue-chain` (a smoke over the first ten traded sessions, then the study). It reads only
  `SPX-60s-full.db` (quotes, spot, closes and its unlisted days), the Treasury curve and Cboe's
  published VIX closes (the local market-files copy, for the filter). Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item124/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A pass:** the put side of the late-session premium pays at the move when VIX is above MEIC's
    low band. It becomes a proposal, not an arm: an XSP paper automation sized to the 2:1 rule,
    trading only above the floor, with a declared forward check. If more than one arm passes, the one
    the paired read favors is proposed. MEIC's live rule does not change on it.
  - **A fail or no verdict:** with items 122 and 123 this closes the 0DTE put spread at the expected
    move, filtered by VIX or not. No module or automation changes.
- **Result (2026-12-07): failed, every arm, by the declared rule,** judged once on the whole run.
  - `hold` failed the capital, tail and delta bars. `stop1` passed the capital and tail bars and
    failed the delta bar. `stop2` and `stop3` passed the capital bar and failed the tail and delta bars.
  - Reported, never judged: VIX was above the floor on most of the judged sessions, so the filter set
    few aside, and the filtered stops read close to item 123's unfiltered stops on the same sessions.
    The floor added nothing measurable there.
  - After the run, items 122 and 123 and a 16-delta condor at 10:00 were replayed over the same
    sessions for a local report. These sessions are now read for the 0DTE put spread at the expected
    move, at both times and with every exit tried, and for that condor.
  - The fail branch above applies: with items 122 and 123 the 0DTE put spread at the expected move is
    closed, filtered by VIX or not. No module or automation changes.

```register-row
{
  "title": "Item 123's put spread sold only when the prior session's VIX closed above 18, on sessions no study has read",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "put-credit-spread",
  "window": "0dte",
  "measure": "SPXW same-day put spread, short the highest two-sided put at or below spot less 0.85 of the 14:00 at-the-money straddle mid, long 20 points under, sold at 14:00 ET on every regular full session 2020-01-02 to 2022-05-13 that lists a same-day expiry and whose prior session's Cboe VIX close is above 18; held to the close, or bought back at the first minute whose mid is at least 2, 3 or 4 times the credit; net after core's fees and slippage on the width less the credit, against the entry delta financed on the same capital",
  "expected": "on sessions after a VIX close above 18, the spread earns on its capital and beyond its own delta held in the index from 14:00 to its exit",
  "sample": "one run, all holdout under the suite's 2020-01-01 split (no design part), judged on 2020-01-02..2022-05-13, sessions no study has read; item 123's 2022-05-16..2026-12-04 under the same filter reported, never judged; < 100 trades = no verdict; > 10% of traded sessions unpriced = no verdict for that arm",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 124; Holm at 0.05 across the four arms on each arm's larger of capital and delta p",
  "mechanism": "when implied volatility is high the 14:00 straddle overprices the last two hours, and leaving out the low-VIX sessions drops the ones where the credit is too thin to carry the costs",
  "card": {
    "purpose": "Test item 123's put spread only after a prior VIX close above MEIC's low band, on sessions no study has read.",
    "hypothesis": "Late-day put premium sold at the expected move pays when volatility is elevated, where across every session it did not.",
    "hope": "A filtered arm pays after costs and beyond its delta on the unread sessions, and leans the same way on item 123's.",
    "if_pass": "A paper automation on XSP, sized to the credit-spread rule and trading only above the floor, is proposed with a forward check; MEIC's live rule does not change.",
    "if_fail": "The 0DTE put spread at the expected move is closed, filtered by VIX or not; no module or automation changes."
  },
  "rivals": [
    {
      "explanation": "the floor was fitted to item 123's sessions",
      "check": "the verdict reads only the 2020-2022 sessions before them, which no study has read"
    },
    {
      "explanation": "the drift: the spread is long the index",
      "check": "the delta bar against the financed entry delta, 14:00 spot to exit"
    },
    {
      "explanation": "a few high-VIX sessions through the strike decide it",
      "check": "the tail bar, each stop arm against hold on the same sessions, results by year and by band"
    },
    {
      "explanation": "a stop buys back into a wide high-VIX market",
      "check": "the verdict fill concedes slippage on the stop minute's own quotes; mid reported beside it"
    },
    {
      "explanation": "a chosen setting",
      "check": "every setting but the floor is item 123's, the floor is MEIC's own band edge, four exits under Holm; neighbors reported, never judged"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/pm_put_spread_vix_item124.py"
  ],
  "tests": [
    "packages/backtest/tests/test_pm_put_spread_vix_item124_script.py"
  ],
  "results": []
}
```

### 125. The skate band's range: back-to-back blocks of true range against the rolling high-low, on the 14-day put and call

*Source: the user, 2026-12-08, after a scratch comparison of three band formulas: "spec out a study
so we can quantify this." The owner's calls of the same day: the 14-day weekly; puts and calls, each
judged alone; the 30-day HV one-sigma band reported only; one holdout part from 2021, with no design
part (below). Declared before any option price is read for it.*

- **Question:** does a 14-day skate put, or covered call, struck at a band built from back-to-back
  blocks of true range earn more after costs than the same trade struck at `technicals skate`'s
  current band, on the same names and entry days?
- **Where the edge would live:** **strike placement**, a sharper reading of how far a stock travels
  in the days to expiry. The block band reaches back ten holding periods where the current band
  reaches ten sessions past one, so it is slower to shrink after a quiet fortnight. If option
  prices do not already carry that difference, strikes at the block band give up less to breaches
  than they lose in premium. Against it: the two strikes are often the same or one listing apart,
  and a strike that is breached less often is usually one that pays less.
- **What was seen before declaring, said out loud:** a scratch run on 2026-12-08 (split-adjusted
  daily bars from the history store, 161 names of the skate universe, 2012 on) read how often each
  formula's band was breached at two haircuts and at matched distance, over both windows. At matched
  distance the block band was breached a little less on both sides at 5 to 20 sessions, and by less
  at 40. No option price was read. The breach side of this question is therefore partly seen in the
  holdout; only the premium side is fresh. The same session tried to match the band to two published
  readings of the educator's own band on one stock and day, and neither formula matched: the block
  band is our reading of a description, not the educator's indicator.
- **Look-alikes:** item 25 (the skate put's expiry and management: no verdict on any arm); the
  2026-10-18 skate wishlist study (the current band sits about where delta puts it, and beats delta
  near the money but not far out); items 57, 69 and 78 (weekly index puts, struck by delta). No
  rejected look-alike in the register (`hypotheses --similar`, 2026-12-08).
- **Rival explanations, each with its check:**
  - *Distance, not formula:* the block band may simply sit further out on average. **Check:** both
    bands at the same haircut fixed before the run, each difference judged against its financed
    delta difference (the delta bar), so a strike further out that earns less premium is priced;
    each band's mean distance from the close reported beside the verdict.
  - *Drift:* a short put is long the stock, a covered call short its upside. **Check:** the delta
    bar on the paired difference.
  - *A few market days decide it:* breaches cluster on the same sessions across names. **Check:**
    the judged unit is the expiry cycle, every name's difference on that expiry summed, never the
    single trade.
  - *A few names:* **Check:** the per-name sign count of the difference reported beside the verdict.
  - *Costs:* **Check:** the difference at 1.5 and 2 times the costs reported beside the verdict.
  - *The haircut:* **Check:** fixed at the band's own 0.75 here; 0.65 and 0.85 reported as
    neighbours (plateau or lone peak), never judged.
- **The structure:** per name and side, one position at a time.
  - **Entry:** at the close of the first session, while flat, with a weekly expiry 12 to 16
    calendar days out; that expiry is the trade's. N is the trading sessions from entry to expiry
    (`core.calendar`), half days counted as sessions and never entry days.
  - **Current band:** the close ± 0.75 × the 10-session average of the highest high less the lowest
    low over N sessions (`technicals.skate.smoothed_range`).
  - **Block band:** the close ± 0.75 × the mean of ten back-to-back N-session true ranges ending at
    the entry session, each the larger of its blocks' highest high and the close before the block,
    less the smaller of its lowest low and that close.
  - **Reported only:** the 30-day HV one-sigma band, the close × (1 ± HV × √(N/252)), HV the sample
    deviation of 30 daily log returns × √252 (a public TradingView covered-call strike script's
    stated method; its source not read).
  - **Strike:** a put at the first listed strike at or below the lower band, a call at the first at
    or above the upper band. Where both bands pick one strike the pair's difference is zero, and it
    counts.
  - **Earnings:** a stock whose report falls on or before the expiry is not entered, for either
    band; an unknown date is not clear (item 25's reading of Dolt's `earnings_calendar`). Funds are
    exempt.
  - **Splits:** an entry whose span holds a split is not taken (`study.splits`).
  - **Exit:** held to expiry, settled at the expiry close's intrinsic value with the $5 settlement
    fee; the shares are not kept. The covered call is measured as the short call alone: the shares
    are the same under both bands.
- **Costs:** the broker's fees from `core.fees`; the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid), a quarter reported as the stress, mid as context. A leg
  that fails `core.legbars`' spread bar on its entry session drops the pair under both bands.
- **Arms:** **judged:** `put:block-current` and `call:block-current`, each one row per expiry: the
  sum across names of the block trade's net less the current trade's, `bp` the current trades'
  capital (a put's strike × 100; a call's shares at the entry close × 100), `rate` 0 (both bands
  hold the same capital), `financed` the difference in financed entry delta. **Reported:** each
  band's own trades per side under the same bars, and the HV band against the current one.
- **Window:** one run, every cycle from 2021 on, judged once as holdout (`RULE` splits `[]`, as
  items 123 and 124). The names are the skate universe's stocks as listed on the declaration day
  (options-tradable, leveraged and other funds out). There is no design part: the store's chains
  before 2021 are fetched no further, and the 14-day ones it holds are too few cycles to judge
  (clarified below). Fewer than 100 expiry cycles is no verdict for that side.
- **Pass-or-fail rule** (`RULE` in the script): per judged side, the kit's capital, tail and delta
  bars on the cycle rows, t bar 2, the tail a year at the sample's own rate over 10,000 resamples,
  seed 125; Holm at 0.05 across the two sides on each side's larger capital and delta p; a part
  where more than 10% of eligible pairs cannot be priced is no verdict for that side.
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor for the 14-day
  weekly is dropped under both bands, and counted.
- **Minimum detectable effect:** computed by the study from the read cycles' own spread
  (`core.robustness.planned_mde`) and reported beside the verdict under the results directory (a
  licensed figure, so not here). A no verdict then reads "no difference larger than" it.
- **Name split (B9):** not judged. The judged unit is the cycle summed across names; each side's
  difference by `name_half` is reported beside the verdict.
- **Robustness (B13), reported beside a pass and never used to re-choose:** the haircut neighbours,
  costs at 1.5 and 2 times, the drawdown range of the cycle rows. `max_size` does not apply: the
  difference is not a position.
- **Declared limits (B11):** daily closes only, so a gap through the strike inside a session is seen
  at the close; early assignment not modelled; a position open at a name's last bar settled at its
  last close; the holdout universe is today's skate list (hindsight, reported apart); the block band
  is our reading of an unpublished formula; the breach side was seen first (above); no design part,
  so a pass is one look, not a design pass confirmed.
- **Forward check:** there is no paper arm. A pass changes a read surface (below), and its forward
  check is declared in that change before it ships, on the skate screen's own settled record.
- **Data:** the 2021-on paths the store does not hold are fetched through the chain (`plan`, a 20-path sample and its smoke, the fetch, the study). The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass on a side:** `technicals skate`'s band for that side moves to the block band at a
    declared boundary, which moves the Skate tab and manage's wheel and PMCC checks; the forward
    check above ships with it.
  - **A fail or no verdict:** the current band stays, and the block band is recorded as no better
    for the 14-day weekly.

- **Clarified 2026-12-08, while building the replay, before any fetch or run**
  (`packages/backtest/scripts/skate_band_formula_item125.py`). Where the declaration was silent or
  the build found it could not be done as written:
  - **Report dates.** Dolt's `earnings_calendar` starts in 2020. The
    dates are Yahoo's (through yfinance, from late 2014) joined with Dolt's, read once by `plan`
    into the results folder; the study reads only that file. Item 25's reading of "unknown" stands.
    With the window from 2021, Dolt covers it; the join stays so a date one source misses is held.
  - **Splits** are read from the history store's adjustment factors (the bars `technicals skate`
    bands on): an entry whose factor changes before its expiry is not taken. The bands are figured
    on the split-adjusted bars and turned back into the session's own prices.
  - **The expiry** is the one Friday-cycle expiry 12 to 16 calendar days out (a holiday Friday's
    Thursday), the standard monthly included, fetched where the store does not hold it. An expiry the vendor answers empty is
    not listed: not entered, and the name waits until after it, so the schedule never reads a price.
  - **What is fetched** is each entry session's chain on its expiry alone; the settlement is the
    history store's close on the expiry session.
  - **A name-year below the store's quality floor** (`storequality.meets`, at least 60% two-sided and
    15 strikes, item 101's floor) is not entered. A year from 2021 on that the store had not read when
    `plan` ran is entered and fetched, then held to the same floor by the study on the chains it
    fetched for that name-year: one below it is dropped under both bands, not eligible, and named
    in the result.
  - **No design part (the owner's call, 2026-12-08).** The `plan` dry run, which reads no price,
    found the 2016-2019 part held too few expiry cycles for the 100 floor: a certain no verdict
    that would never read the holdout. The design part is dropped, as the suite's rule allows when
    there is too little pre-2020 data, and the study is judged once on every cycle from 2021. 2020
    goes with it: the current subscription cannot fetch it, and the store holds it as thinly as the
    design years. The window is set after a look at how many cycles exist, never at a price.
  - **Coverage:** an entry whose chain was never answered, or where the current or the block band's
    leg cannot be priced, is skipped for that side and counts against the 10% floor; an unlisted one
    is not eligible. The HV band's leg is priced where it can be and never drops or skips a pair.
  - **Costs at 1.5 times are reported, not gated** (the owner's call, 2026-12-08): the costs
    largely cancel in a difference of two trades on one name and day. The kit's bars on the
    difference at 1.5 and 2 times are shown beside the verdict and never change it.

```register-row
{
  "title": "The skate band's range: back-to-back blocks of true range against the rolling high-low, on the 14-day put and call",
  "legacy": false,
  "setup": "strike-selection",
  "side": "neutral",
  "structure": "short-put-and-covered-call",
  "window": "weekly",
  "measure": "per expiry cycle, the sum across names of a 14-day weekly short put (lower band) or covered call's short call (upper band) struck at the back-to-back true-range block band less the same trade struck at technicals skate's current band, both at a 0.75 haircut, held to expiry and settled at intrinsic, net after core's fees and the suite's slippage model, over the current trades' capital, against the difference in financed entry delta",
  "expected": "the block band's strikes keep more of their premium than the current band's, beyond the difference in their delta",
  "sample": "one run, every expiry cycle from 2021 judged once as holdout (no design part: the store's pre-2021 14-day chains are too few cycles), over today's skate universe; < 100 expiry cycles = no verdict; > 10% of eligible pairs unpriced = no verdict for that side",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per side on the cycle rows, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 125; Holm at 0.05 across the two sides; coverage max skipped share 0.10",
  "mechanism": "a range averaged over ten holding periods forgets a quiet fortnight more slowly than one averaged over ten sessions, so its strikes sit wider when the stock is about to move again, and option prices may not carry the difference",
  "card": {
    "purpose": "Find out whether the skate screen's band should be built from back-to-back blocks of true range instead of the rolling high-low.",
    "hypothesis": "Strikes at the block band give up less to breaches than they lose in premium, against the current band on the same names and days.",
    "hope": "On the 14-day put or call, the block band earns more after costs and beyond its delta, on the skate universe from 2021.",
    "if_pass": "The skate screen's band for the passing side moves to the block band at a declared boundary, which changes the Skate tab and manage's wheel and covered-call checks, with a forward check on the screen's settled record.",
    "if_fail": "The current band stays on the Skate tab and in manage, and the block band is recorded as no better for the 14-day weekly."
  },
  "rivals": [
    {
      "explanation": "distance, not formula: the block band may sit further out on average",
      "check": "both bands at a haircut fixed before the run, the difference judged against its financed delta difference; each band's mean distance reported"
    },
    {
      "explanation": "drift: a short put is long the stock and a covered call short its upside",
      "check": "the delta bar on the paired difference"
    },
    {
      "explanation": "a few market days decide it, since breaches cluster across names",
      "check": "the judged unit is the expiry cycle summed across names, never the single trade"
    },
    {
      "explanation": "a few names decide it",
      "check": "the per-name sign count reported beside the verdict"
    },
    {
      "explanation": "costs",
      "check": "1.5 and 2 times the costs reported beside the verdict"
    },
    {
      "explanation": "a chosen haircut",
      "check": "fixed at the band's own 0.75; 0.65 and 0.85 reported as neighbours, never judged"
    },
    {
      "explanation": "the breach rates were seen first",
      "check": "said in the declaration; the verdict reads option prices no look has read"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/skate_band_formula_item125.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skate_band_formula_item125_script.py"
  ],
  "results": []
}
```

## Not worth revisiting

Each of these came up again in the review and is already answered:

| Idea | Why not | Evidence |
|---|---|---|
| Debit-first fly building (videos 4, 8) | Payoff shaping that pays fees on extra legs | Flies debit-first arms: −$35 gross against $1,979 of fees |
| A cheap single long as a hedge | Paid twice, recovered little | Flies hedge overlay: +$803 → −$4,813 |
| Roll-for-a-credit, never close (video 17) | Wins most weeks, keeps the tail | pmcc roll policy lost to holding on 5 of 6 symbols; a 25-delta SPY spread never collects ⅓ of the width |
| "Risk-free" transforms (videos 4, 13) | Accounting: spends booked profit as the floor | Flies' `outright` honesty rule |
| Pin flies with 1,000%+ average wins (video 5) | Implausible expectancy; fair at mid otherwise | Expected-move fly study |

## Process

- **No module changes come out of this plan directly.** Each test is read-only. It reuses an existing
  replay where one fits, and writes its results under `~/.cherrypick`. That's mandatory for anything
  derived from ThetaData.
- **Declare the pass test before running.** Each "build only if" above is the starting point; tighten
  it before looking at results, as the quote-history replay's decision check did.
- **A positive result becomes a proposal, not an arm.** It names the edge, the evidence and the
  boundary it would land on. Window, stop or entry changes in a running module are
  measurement-affecting and batch to a declared boundary.
- **Record every result in the module's history or experiment log, negative or not.** A clean
  negative closes the question for the next review.
