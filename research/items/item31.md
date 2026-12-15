# 31. The earnings module's paper rule: does any strategy it opens earn after costs?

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
