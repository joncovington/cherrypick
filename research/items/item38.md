# 38. The calendars module's own rule at real quotes: does the weekly SPY double calendar earn after costs, entered Monday or the Friday before?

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
