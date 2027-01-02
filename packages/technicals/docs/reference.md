# technicals reference

The store and adjustment, Dolt-reading, unsolved and scheduling sections at the end are the full text
behind CLAUDE.md's condensed rules, under the same headings.

## Solved rules (keep the numbers; re-score, do not re-litigate)

- **Stage** (`stage.py`, `score-stages`; stages decoded from ticker colours by `editions.py`): **a
  channel breakout on the price ratio** (adjusted close / dividend-adjusted SPY). A leader's ratio is
  above every ratio of the prior 20 sessions (early), of the prior 20 and 41 (building), of the
  prior 20, 41 and 62 (confirmed); a laggard's is below every one of the prior 14, 30 and 62. No
  margins, no one-day condition. Scored on all 24 editions
  (the answer key ends at session 2026-10-22, so these are final): fit half (10 sessions through
  10-02) 97.3% same side, 97.5% same stage, 5.9% extra; later half (14 unseen) **99.4% side, 97.3%
  stage, 3.9% extra**. The rule before (`EXCESS_RULE`: excess returns over 10/30/63 sessions,
  margins 1/2/2%, plus the one-day move on the same side) scored 97.6/82.4/73% and 98.3/78.1/88%.
  The "~30% structural extras" once put down to the vendor's universe varying by day were the
  rule's. Reading "each of the prior N" as the one ratio N back loses (94% side, 77% stage, extras
  2x listings, later half). `score-stages --rule excess` re-scores the old rule.
- **Rotation** (`rotation.py`, `score-rotation`): the daily quadrant. Relative
  strength against SPY, or AOR for the 13 funds the vendor types "Asset"; its level is relative
  strength over its own 63-session average, its momentum that level against itself 10 sessions back,
  each read against 1, and every fund is placed (the vendor's daily view has no neutral band). 411 of
  496 placements exact on 18 editions (83%); out of sample, 80% of 163 and 93% of the sector funds.
  The banded rule before it (`BANDED_RULE`, 3%/1% bands) scored 55% and ran weeks late.
  `editions.decode_rotation` finds headings **by markup, never by phrase** (the paragraph above
  uses the same words).
- **Breadth** rebuilds the daily chart from prices: over the 24 edition sessions our bullish share
  (every candidate) correlates 0.98 with the vendor's stated counts (leaders 0.997, laggards 0.95);
  the excess rule managed 0.91 (0.90, 0.85) on the same sessions, 0.93 on the sixteen of Sept 2-24.
- **Indicators** (`indicators.py`): SMA, EMA, WMA, sd, Wilder's RSI, Lambert's CCI (period 14),
  each undefined until its window is full.
- **Trend scores** (`trend.py`, `score-trends`): `2[close > short SMA] + 2[close > long SMA] +
  [short SMA > long SMA] + 2[close > long WMA] - 3`, 20/50 short-term and 50/200 long, and -4
  outright when the close is below both SMAs and under the lower 20-session Bollinger band
  (population sd, 2 wide). Exact on 99.7% of ~81,000 short-term and 99.6% of ~64,000 long-term days,
  label 99.8%.
- **Sentiment** (`trend.sentiment`): Bullish above both the 50 SMA and 200 WMA, Bearish below both,
  Neutral between — 149/149 on vendor bars, 82/82 on ours. `score-trends` counts a capture whose
  session our store has not landed as not yet landed, never scores it.
  **Trap: captures list daily trend scores NEWEST-first (105 of 121), so `series[-1]` is the oldest
  day. Sort by date first** (`chart.py` does).
- **Level grid** (`levels.py`, `score-levels`): every vendor level is the high or low of the window
  as printed, or a point on a grid anchored at that low with step = the "nice" number nearest **by
  ratio** to (high - low) / 100. **The window is a calendar year, not 250 sessions** (`levels.year_window`): bars dated on or after the same date a year back, both ends
  inclusive, from the day the levels were computed -- for a capture the **UTC** date it was fetched
  (`levels.capture_as_of`; later than its session after midnight UTC and at weekends), for our chart
  the session. A name listed under a year gets all its bars. The 250 came from weekend-fetched 09-25
  captures. Over all 737 agreeing captures it places 3,738 of 3,761 levels (250 sessions: 3,490);
  through 10-02 1,090/1,093 (250: 1,064), after 2,648/2,668 (250: 2,426). ET or exclusive ends
  score lower. Left: ZS and TSM, whose range / 100 (2.224, 2.234) sits just under the 2.236 ratio
  midpoint, so we take 2.0 and the vendor 2.5 -- across every x1.25 step pair the vendor's switch
  falls between 1.107x and 1.112x the lower step, not at 1.118x; not refitted -- and three names
  whose history in our store is shorter than the vendor's (ECHO, P, DRAM). `score-levels --every`
  scores every capture, `--sessions 250` the old rule (`levels.SESSION_WINDOW`).
- **Gap levels** (`levels.gap_edges`): every vendor gap level is an edge of a true two-bar gap whose
  later bar is in the same calendar-year window, dated on the edge's own bar; the TOP edge is gap
  support and the BOTTOM gap resistance, whichever way it gapped. 1,277/1,277 over every agreeing
  capture (250 sessions: 1,276).
- **Rank 1-10** (`levels.rank_score`, `score-rank`): the decile of a name's percentile, across the
  **WHOLE US-listed market** (~8,500 names trading $100k a day, split-affected dropped), of
  `0.5 x 21-session return + 126-session return`. 52 of 62 exact, all within one. The landing stores
  only nine cut-offs per session (`rank_cutoffs`, last 15 sessions); report, chart files and
  `score-rank` all use them, and a session without cut-offs falls back to ranking within the store.
  Not dividend-adjusted across the market (a point or so on six months).
- **Scan rules** (`signals.py`, `score-signals`). Trend
  following: CCI(50) > 0, close below the 26 EMA, RSI(14) <= 50.5 (bearish mirrored, >= 50.5).
  Counter-trend: the mean of RSI(10) and RSI(40) <= 35 / >= 70, **options-liquid names only** — our
  proxy for the vendor's liquidity rank (gone with it): >= 200 option contracts a day on our public
  security list (`signals.LIQUID_CONTRACTS`), an unrated name counting as liquid. CCI rally: short
  trend <= -2, sentiment Bearish, CCI(5) from above +100 to at or below it. CCI dip unchanged
  (yesterday's CCI(5) below -100, today's back above, short trend >= 3). On all 17 saved lists (the
  last is session 2026-10-23, so final): fit (5 lists through 10-02) recall 95.0%, precision 79.4%;
  later (12 unseen) **recall 92.5%, precision 81.3%**. The rules before (`FIT_2026_09_29`, trend
  labels and RSI(14)) scored 87.5/65.3% and 86.7/64.9%; `score-signals --rules fit-2026-09-29`.
  **The scorer dates each idea by its `dateOfScan`**, not the folder (three ideas were saved a
  session late), and scores only sessions with a list of their own.
- **Analyst revisions** (`revisions.py`, `score-revisions`): a tag is an upgrade or downgrade, an
  initiation on a side, or a target move of 5%+, from **that session's events only** (every matched
  tag had lag zero). 32 of 37 board tags agree, 1 extra in 77 untagged rows; all five misses are the
  source's (an event Yahoo lacks, or DOCS's target swapped). Events are Yahoo's per-firm history,
  fetched by `scripts/fetch_analyst_revisions.py` into `market-report/analysts/revisions.db`
  (append-only, `first_seen_at`/`last_seen_at`), nightly at 20:15 ET from 2026-10-17 (the
  orchestrator's `technicals-revisions`) for every stored name and every income screener name. An edition with no revision tag on any row
  is reported as `method_absent`, never scored. Which firm the tag names is not
  reproduced.
- **The signal board** (`board.py`, `board`, `score-board`): each listed stock's count of
  methods agreeing on one side, the board's rule read off the 15 saved boards (every row's tags are
  on its own side, 0 of ~430 against; every row has 3+). Counted: stage, sector rotation (into =
  leading, out = lagging or weakening, on the name's sector fund), fundamentals, fundamentals vs
  price, the trend scan (counter-trend never counts) and the session's revisions.
  - **Fundamentals** is our score (`fundamentals.market_percentiles(..., by_industry=True)`: four
    measures ranked against the name's industry peers, `peer_groups` -- Yahoo's industry, its sector
    where fewer than five -- margin twice) placed across every name with estimates and a price on
    the newest weekly snapshot; compelling is the top quarter, weak the bottom 35%. **Industry peers
    are the user's choice: a company against its competitors, not an exact match of
    the vendor** -- by sector, banks, insurers and brokers were one group. A bank-specific variant
    (price-to-book and ROE) reproduced no better and was left out.
  - **Fundamentals vs price**: that place against our 1-10 rank -- fundamentals ahead at the median
    or better with rank 6 or less, price ahead at the median or worse with rank 7 or more.
  - On the boards: stage 69/73 found (11 extra in 130 rows), revision 33/38, rotation 89/96,
    fundamentals 74/95 (13 extra; 59/95 at 8 by sector), fundamentals vs price 29/50 (7 extra; under
    half by sector) and scan 9/16 (the two trend-following rules over the session and the one
    before, read off the saved scan lists). Fundamentals, fundamentals vs price and the scan are
    marked approximate; 114 of 130 rows land on the board's side. Not counted: the three flow tags.
    Re-scored on every saved board with the refit stage and scan rules: stage 114/115
    at 5 extra (109 at 14 before), scan 17/21 at 1 extra (12 at 6 before), 163 rows on the board's
    side (161 before).
  - A tie has no side. The history store is topped up each morning for it (`history land` 06:20,
    `history fundamentals` 06:25 ET); the board is written at 06:45 ET to
    `data/technicals/board/<session>.json`; record-only.
- **Bearing** (`compass.py`, `score-bearing`): our name for the vendor's direction read. It is a
  lookup on (1M trend, 6M trend, score tier 1-4 / 5-6 / 7-10) fitted on the dashboard's security
  list, which `scripts/fetch_vendor_edition.py` keeps once a session in
  `market-report/vendor-securities/`. On the 2026-10-07 list, 90.3% on held-out symbols (strong bull
  95%, strong bear 99%). The label names other than strong bull and bear are ours, inferred.
  `score-bearing` fits on earlier lists and scores the latest; it needs two lists.
- **Income screens' expiry and strike** (`screeners.py`, `score-screeners`; final record, seven
  sessions 2026-10-07 to 10-16):
  expiry nearest 30 days (short puts) / 45 (covered calls, credit spreads) — 100% wherever a chain
  listing was recorded. Strike by Black-Scholes |delta| on each strike's own broker IV at 4%: short
  put nearest 0.40 (91% monthly, 77% weekly), covered call nearest 0.165 (72% / 50%); spread short
  = first strike out of the money (208/209), long nearest 0.25 (65%), credit ≥ 33.1% of the width
  (234/234).
  The misses are one strike either side: the vendor's own chain deltas at its picks centre on 0.400
  and 0.157, so the rule is right and the residual is the IV input and the list's 15:49 ET build
  time against our 19:00 chain. Tried and worse: the broker's own delta, one IV per expiry, the IV
  index, a delta cap or floor, a one-SD move. Returns: mid ÷ share price, × 365 ÷ days (100% of
  short puts; ~98% of covered calls — the rest divide by price less mid, condition unknown).
  **Which names make each list is not here**; the spread list's selection is open. The
  per-session files are in `screeners/`. Nothing reads them: the income tabs read `income-lists`, so the
  job follows `market_report.collector`, the only source of a new list. The last session scored is
  2026-10-23.
- **Our income lists** (`incomelists.py`, `income-lists`): the short-put and covered-call
  lists the Screeners page shows in place of the vendor's. From the afternoon income chains
  (`fetch_screener_greeks.py income`, the tradable names and the passing reference funds), each
  option priced from its mid (Black-Scholes IV and delta at 4%), the strike nearest 16 delta -- a put
  on the cycle monthly, a call on the reading's covered-call expiry -- kept only within 0.05 of it, the
  history replay's tolerance. Rule numbers are `cherrypick.core.incomerules`', shared with manage.
  The price is the working one, the return over the cash it ties up (strike for a put, share price
  for a call), rows by symbol. From version 6 each row's `trade` holds one contract to expiry after
  the opening fee: the net credit, breakeven, most it makes, a 20% fall, a share at zero and the
  model's chance of ending past the strike. A call is read with its 100 shares, from the list's own
  price. **No edge**: the rule is the least-bad of two studies that found none.
  The fetch always quotes the two listed strikes nearest one standard deviation out (`aimed_strikes`),
  so thinning cannot skip the 16-delta strike.
  `--intraday` builds the lists from a reading taken earlier in the day (`fetch_screener_greeks.py income
  --intraday`) into `income-lists/intraday/`. The afternoon's list is the recorded one: manage, the liquidity
  verdict, the history and the day picker read only that, and never look in an `intraday` folder.
- **Our jade lizard list** (`jadelizards.py`, in the same `income-lists` file from version 4): on the
  `cs` block's 30-45 day monthly (45-60 fallback marked), a short put nearest 0.25 delta within the
  lists' tolerance and a call spread one listed strike wide, the farthest whose total working credit
  still covers its width (no upside risk; none clears it, no row). Each row holds two forms: `classic`
  (the put cash-secured) and `defined`, the widest listed long put that keeps max loss,
  (put width - credit) x 100, within `MAX_LOSS` ($350). Credits per share at the working price, before
  fees; max loss, cash secured and the cash-secured hold (`cash_required`, (strike - credit + call width)
  x 100, the broker's IRA hold) per contract. The pick and the figures are `cherrypick.core.jadelizard`,
  shared with manage. Each form's `trade` (from version 8) is that contract after its opening fee:
  credit, most it can lose, breakevens, the buying power it uses (before the fee), the P&L with the share over both calls
  (`kept_above`, under zero where the credit only just covers the width) and the points its line turns
  at; the put carries its IV and its chance of ending under the strike. An early-close session builds no rows (`half-day
  session`). Which form an account takes is manage's (`candidates.lizard_fit`). **No tested edge**:
  item 140 failed.
- **Our debit-spread list** (`debitspreads.py`, in the same `income-lists` file from version 5): the
  credit-spread list's fresh setup entries bought instead of sold, a call spread on a long setup and a
  put spread on a short one, on names whose own IV rank as of the session is under 20. The long is the
  out-of-the-money option nearest 0.45 delta on the 30-45 day monthly (28-63 fallback, marked). A row
  carries every width out to the short strike nearest 0.25 delta (item 172's short leg) whose max profit
  is at least the debit, at the working price and before fees, and drops none for its dollar size: the list cannot see an account, and manage states what one
  debit spread may cost (`debit_spread_budget`). Each width's `trade` (from version 9) is one contract after
  its opening fee: cost, most it can make, breakeven, how far the share must move to reach it, and the chance
  of ending past the strike sold. Earnings in the trade are flagged, not dropped. No rows
  on a half day. No tested edge: no setup passed item 17, and item 172 failed these entries on a low IV rank.
- **Our credit-spread list** (`creditspreads.py`, in the same `income-lists` file from version 2): the four chart setups' open positions entered on one of the last 5 closes, walked over
  the history store as item 17's study walks them, a long setup a put spread and its mirror a call
  spread, on the income chains' `cs` block (the 30-45 day monthly, both sides, unthinned). The short
  is nearest 0.40 delta within 0.05; the pick is the user's rule, the widest long giving 30-40% of the
  width at the working price, null when none does (often). Every row carries the width table item 17
  scored (1/2/3/5 strikes, 0.25/0.5/0.75 of the move). Each priced spread carries `trade` (version 7,
  `trade_terms`): one contract to expiry in whole dollars after the opening fee (`fees.ic_open_fee`), its credit,
  the most it can lose, what a broker holds, breakeven and dollars risked for each dollar of credit; the sold strike
  carries `prob_past`, the model's chance of ending past it. The rule reads the credit before the fee.
  `rule.max_loss` is where the console's loss limit starts, and drops no row. **No tested edge**: item 17 found no
  setup, side, short or width that passed. No history store, no list (never an empty one).
- **The fair-value file** is `packages/fundamentals`' (see its `CLAUDE.md`). The income lists read its file by path
  (`paths.fair_value_dir()`), never by import: fundamentals reads this package for prices.
- **The security list** (`securities.py`, `securities`): every listed symbol's type
  (Nasdaq Trader's directory), options (any OCC volume in 20 sessions) and a liquidity rank that is
  **ours**: 2 at 200 contracts and $100M of stock a day, 1 at 2,000 and $300M. The dollar volume
  is the broker's daily candles' (`dollarvolume.py`, written by `scripts/fetch_dollar_volume.py`),
  not Dolt's, so the list builds without Dolt; the two agreed
  to a median ratio of 1.0000 and on 889 of 890 rank-1-or-2 names (CTVA the one apart). **The
  candle must be the extended-hours one**: the SDK's default is regular hours, a median 0.40 of
  the consolidated volume, and halved the rank-1-or-2 set; a test pins the flag. Against the
  vendor's 2026-10-16 list: types 98.2%, options 96.7%, its rank-1-or-2 set at 78% precision and
  78% recall — the vendor's rank is not volume alone, and these inputs get no closer. **Which list
  readers get is `cherrypick.core.vendor`'s switch (`market_report.collector`)**: the vendor's while
  it is on and at most four days old, else this one; `securities/current.json` names the choice
  for the console, and `securities.latest` is every Python reader's door. Never read a security
  list from its folder directly. The public list carries no direction read, so the screener greeks
  plan covers both sides of its names.
- **The stage lists** (`stagelists.py`, `stage-lists`): the vendor's six stage
  watchlists (Early Breakout ... Early Breakdown) rebuilt from the stage rule on one close,
  **options-tradable names only** (the vendor's are mostly not: 34 of its 98 Early Breakouts on
  10-16). On the vendor's 10-16 lists (the only ones saved), 100% same side and 96% same stage
  with the channel rule (99% and 76% with the excess rule before it, which promoted a name to
  confirmed a step sooner). The vendor's watchlists carry no date, so each session is scored against
  the vendor's filed under it and the one before, to learn which close its evening lists describe.
  Mirrored to the broker's `cherrypick ...` watchlists, on every configured login, by `scripts/sync_stage_watchlists.py --apply`:
  by hand, or each trading morning right after the build when the orchestrator's
  `technicals.stage_watchlists` is on (off by default).
- **The earnings calendar** (`earnings_calendar.py`, `earnings-calendar`): every announcement in the next 30 days, joined from local data
  and the local Dolt.
  - **Date and time:** a confirmed broker date wins, then Dolt's, then a broker estimate. The time of
    day comes from the broker (with its own date), then the timings file
    (`scripts/fetch_earnings_times.py`), then Dolt; the latter two only for a date within a day. All
    three agreed on every name two of them timed. The timings file is Nasdaq's public calendar, and
    Yahoo's for any date Nasdaq did not answer (each date names its source, which becomes the
    row's `timing_source`); where both timed a name they agreed on all 134.
  - **The usual time:** where none gives one, the company's last timed report is kept as a marked
    estimate (`usual_timing`; right 97% of the time on Dolt 2022-26). It never sets the entry
    session or the reaction day.
  - **Direction and strength: OURS** (`our_reads`, the user's choice): Bearing and our
    1-10 score from the store's bars, read on its last bar, which at 19:10 is the PREVIOUS close (the
    same one the vendor's list describes). A name with no bars has no read, so it drops out of the
    strong-read view. The vendor's values are kept as `vendor_edge`/`vendor_strength` and never shown
    or filtered on.
  - **IV rank: the BROKER's**, and it picks the spread's side against the cut. It can read above 100.
    The vendor's is kept as `vendor_iv_rank`, unused; a name with no broker rank gets no suggestion.
  - **Expected move:** the broker's earnings rule, 0.85 × the at-the-money straddle on the first
    expiry after the reaction day, the straddle read off that expiry's IV. One SD
    (price × IV × √(days/365), the vendor's figure; days from the close the price is) is kept beside
    it. The first LISTED expiry can be a monthly weeks out (286 of 649 moves on the 10-20 calendar),
    so each row carries `event_expiry_days` and the tabs flag one past `EARNINGS_WEEK_DAYS` (7) as a
    fortnight's or month's move; the record states its inside-the-move share over those within a week
    too. Which expiry to use is the user's call, unchanged.
  - **History:** each name's past reports (the report dates, the reaction day's bar, the full ATM
    straddle on the first expiry after it) are written to `earnings-calendar/history/<SYMBOL>.json`
    by `scripts/fetch_earnings_history.py`, for the console's earnings rows.
  - **Spread:** the navigator spread, as target strikes.
  - **Sector:** Yahoo's (`scripts/fetch_sectors.py`, `paths.yahoo_sectors`), relabelled to the
    vendor's eleven sector names so the spelling never changed, else the vendor's frozen map
    (`fundamentals.sector_sources`). `sector_source` says which. Yahoo is first, because the vendor's map stopped at its last edition while Yahoo's file
    is refreshed nightly. Of the 521 names both held, they disagreed on one
    (FISV: the vendor's Consumer Discretionary, Yahoo's Technology). One of the report's names (WBD)
    has no Yahoo sector and keeps the vendor's. The calendar, the signal board, the report's sector
    measures (`report._sectors`) and the B5 slices all read this one function. `fetch_sectors.py`
    asks for every calendar name and universe candidate.
  - **Checked against the vendor's page** for Oct 20-21, while its reads still led: its 12 names,
    same date, direction and strength; moves within 0.42 points on average. History found no edge in
    the spread.
- **Out of sample**: bars 99%+ on 73 of 79 names; the grid places all 375 levels.

## Outputs (Phase 7)

- **Chart files** (`chart.py`): `data/technicals/charts/<SYMBOL>.json` plus `index.json`, written by
  `report`: last 250 sessions of adjusted bars (the grid's whole calendar year when longer), the
  level grid, CCI 14 and 5, RSI 14, both trend scores, scan matches per session. Where the vendor chart was captured the file carries its levels
  (each marked whether our grid produces it; gap levels marked against our gap edges,
  `chart_version` 2), trend grades, rank and bar agreement. The console's daily chart (`/charts/chart?tf=1d`) draws
  **our grid's extremes, never levels claimed as the vendor's** — it is built to show where we
  differ. Per-session matches come from `signal_days` (one pass); a test pins it equal to
  `signals.readings` on every day and fails when the CCI-5 lag breaks. ~15 MB per session, overwritten.
- **Entry/exit setups** (`setups.py`, `chart_version` 6; the reasoning and the measurements are in
  [docs/setups.md](setups.md)): four textbook setups (trend following, pullback, mean
  reversion, breakout) and their short mirrors, each walked over the whole history as one position,
  written into each chart file with the lines their rules read. **No vendor data in them**: the
  vendor only checks our trend scores and rank. Our own support and resistance (`swings.py`: swing
  points, 10 bars either side, the two nearest per side) are the chart's default levels and the
  watchlist's. They are what the chart's arrows show; the scan
  matches are listed but no longer drawn. Not fitted and not scored for outcomes. **SPX's breakout
  volume is SPY's** (`chart.VOLUME_PROXY`, by date), and the file names it in `volume_source`. The
  pullback's RSI is a dip within 5 sessions because on the entry bar it could not fire; the
  parameters are constants in `setups.py`, and changing one changes what every arrow means.
- **Setups watchlist** (`watchlist.py`, [docs/setups-watchlist.md](setups-watchlist.md)):
  `charts/setups-index.json`, written by `chart.write_all` from the chart files it just wrote, so it
  cannot disagree with them. One row per setup position, long or short, open or traded in the last
  20 sessions, with our 1M/6M trend and five-step label, `trend_agrees`, RS (our rank -- a
  whole-market decile, NOT vs SPY), 1M vs SPY in points, our own nearest levels, the dollar volume
  at entry and `options_tradable`. **The study's confirmed rule** (`chart.TESTED`, `mr-300m`) is
  walked with the study's own code into each chart file's `tested` and gets its own rows, marked
  `tested`; they overlap the setup's rows, so a reader shows one kind or the other.
  **Options-tradable** is the liquidity verdict's `tradable` (below). A chart file's earlier label (`tradable.py`: weekly
  options plus $100M a day in the stock, from the name's latest IV-rank reading no older than 10
  days) is superseded by it. tastytrade's rating is part of neither, because the rating marks a name
  down for its share price. A cash index is judged by its weeklies.
- **Liquidity verdicts** (`liquidity.py`, `liquidity` command, nightly 18:57 ET) hold a name that
  fails the options-tradable test **illiquid until the monthly sweep** (the first trading day of the
  month). **A name that passes it is `thin`, not `tradable`, until its cycle-monthly
  options are confirmed liquid** on the median of its last five income readings (at least three): an
  ATM spread at most 7.5% of mid, the chain's open interest worth at least $250M and its volume at
  least $5M (contracts x 100 x spot; a contract count repeats the share-price bias). A thin name is
  measured every session and admitted the night it clears; no screener lists it (stage lists,
  skate, short puts, covered calls, credit spreads, the earnings calendar and so its forward
  record and spread readings, the setups table's default, manage's
  candidates). Each income reading stamps the verdict it was measured under (`liquidity`), which
  manage reads. The test's dollar volume is the candle file's for every name (not the store's bars or Dolt's). It judges the store's names, the screener names and every **liquid optionable** name (`securities.liquid_optionable`: the current security
  list's rank 1-2 optionable names, else the shipped `seed_universe.json`) -- the income lists'
  universe, which a fresh install (no universe builder, no vendor lists) would otherwise lack; the
  IV-rank fetch reads the same names. Every broker-spending script skips those names (universe measurement, the IV-rank fetch,
  the screener spread readings and greeks, the earnings moves), and no listed view names them:
  chart files, the picker, the watchlist, and the report's lists. Their bars stay in the store and
  every count still includes them -- breadth, sector net, rank cut-offs -- because the engines are
  scored against the vendor's tables, which are mostly illiquid names. Benchmarks, rotation funds
  and cash indexes are reference series and are never judged.
- **The historical study** (`history.py`, `universe.py`, `study.py`, `tuning_names.py`; plan and
  reasons in [research/signal-log-plan.md](../../../research/signal-log-plan.md), Phase 1, analysis plan v2).
  - **`history.db`** is Dolt's whole daily history from 2011, every name, in `eod.db`'s schema. It
    is a research store, rebuildable from Dolt and read by nothing nightly, so `store.adjusted_bars`
    reads it unchanged.
  - **`study run`** scores the eight setups over a universe chosen as of each day from the session
    before (price ≥ $5, 50-session median dollar volume ≥ $20M, on RAW bars). Fills are at the next
    open. The baseline is a seeded random one, 20 same-date and 20 same-name entries held to the
    setup's own exit through `setups.exit_from`. The test is calendar-time and one-sided, with Holm
    across the eight. Costs (Corwin–Schultz spread, 1%/yr borrow on shorts) were declared before the
    first run.
  - **The four tuned setup-sides** (both pullbacks, both breakouts) count only before `TUNING_END`,
    or on names outside the frozen `tuning_names.NAMES`.
  - Results go to `study/history-results-<stamp>.json`.
  - **Round 3** (`round3.py`, `study round3`) scored two infographic setups (Supertrend + Vortex;
    squeeze + RSI divergence), long and short. Each was tested against a random baseline and one
    matched to the state its trigger fires in. Nothing passed (docs/setups.md, "Round 3").
    - Their rules are `setups.STUDIED`: study-only, and kept out of `SETUPS`/`RUN`, so the chart
      and round 1 are unchanged.
    - `Readings` carries the Vortex and RSI divergence they read.
  - **Round 4** (`round4.py`, `study round4`) scored the vendor's relative-strength breakout (price
    and price/SPY at a 21-session high), with and without its 1.5x volume rule. It was tested only
    on the $20M-$300M slice an exploratory look never saw. Both are worse than random entry
    (docs/setups.md, "Round 4").
    - Its rules read SPY as well as the name, so they live in `round4.py`, not `setups.RULES`.
      `setups.STUDIED` holds only their records.
  - **Round 5** (`round5.py`, `study round5`) tested the 1-10 score inside the vendor's
    fundamentals: a low score under compelling fundamentals with a bullish trigger, and the
    mirror for shorts. Each was compared with the same label and trigger at the other scores.
    Nothing passed. A low score was worse on the trend trigger (docs/setups.md, "Round 5").
    - `fundamentals.py` is the score: four measures from Dolt's weekly consensus estimates
      (`estimates`, `quarters` in `history.db`, landed by `history fundamentals`), each a
      percentile within the market report's sector map. That map lists only today's names.
    - The 1-10 score on history is rebuilt as `land.land_rank_cutoffs` builds it live.
  - **Rounds 6 and 7** (`round6.py`, `round7.py`, the frozen `bearing_table.py`): a revision inside
    the strong bearing, and entering a bearing at all, each against its declared baseline. Nothing
    passed; the bearing is a weak filter, not a signal (docs/setups.md, "Round 6", "Round 7").
  - **Dolt's split table misses many splits before 2014** (KO, NKE, GILD, TJX, IBB, BEN, DUK...;
    254 suspects on in-universe days). `history.suspected_actions` flags an unexplained 40%+ jump
    whose opening gap is a clean split ratio. The study excludes positions and draws held through
    one, and entries in the 120 sessions after. Never feed `history.db` to anything that assumes
    Dolt's splits are complete.
  - The `peaks` table (each name's largest dollar-volume day) lets the study skip names that could
    never qualify. Never find it with `GROUP BY` on `bars`: that walks the index and fetches 29M rows
    one by one.
  - **`setups.RULES` / `run` / `exit_from`** are the one implementation of each setup's entry, exit
    and target; `exit_from` must reproduce every exit the walk makes (a test, and an audit on every
    chart name).
- **Report** (`report.py`): one session's stages by sector, 10-session breadth, rotation, scan
  signals, RS leaders and (v2) largest movers with volume against the 50-session average, into
  `data/technicals/report-<session>.json`. **Nothing downstream recomputes them.**

## The market report: what runs

The market report is the morning's read of the whole market: the pre-open pack
(`packages/overview`) plus this package's end-of-day readings, both shown on the console's Morning
tab. It runs on broker, public and local Dolt data only. The split follows the suite's fences:
anything that reaches the network is a script in `scripts/` that writes a dated file under
`~/.cherrypick/data/`; the engines here are pure functions over those files and the stored bars;
overview stays credential-free and network-free.

- **The pack's market readings** (overview, pack v4): the pre-market tape (the index futures, crude
  and Brent from `scripts/refresh_futures_contracts.py`'s contract map, plus NDX, DJX and IWM as
  quote-only legs; IWM stands for the Russell 2000 because the stream carries nothing for that
  index); the weekly expected move (VIX over the square root of 52) beside 10-session realised
  volatility; VIX, VVIX, VXN and SKEW as percentiles of their past year, from Cboe's daily files
  because the stream's SKEW is intermittent; the prior session's Treasury par curve with its spreads
  and changes; a 30-day constant-maturity 25-delta risk reversal from Cboe's delayed SPX chain
  (kept apart from SKEW and never shown under that name); the coming week's releases (BEA always,
  FRED when a key is stored, plus the FOMC dates; no consensus estimates); and the week's earnings
  with the implied move. `scripts/fetch_market_files.py` writes the files (18:45 ET, retry 07:45),
  `scripts/fetch_earnings_moves.py` the earnings moves (the earnings module's expiration rule and the
  suite's 0.85 x straddle expected move).
- **The end-of-day report** (`report`, 06:30 ET): breadth, stages by sector, rotation, leaders and the
  scan signals, plus `movers` (report version 2): the session's eight largest gains and losses with
  volume against each name's 50-session average. The narrative script reads the movers, the pack's
  calendar and `scripts/fetch_headlines.py`'s titles (08:45 ET; six RSS
  feeds; title, link and time only, no article bodies); a mover with no reported reason is marked
  unexplained. Headlines and prose stay in `scripts/morning_narrative.py`, never in a package.
- **The chart view** (`/charts/chart?tf=1d`, `chart.py`): our candles, levels, CCI and signal marker
  for a name.
- **The stock universe** (`scripts/build_stock_universe.py`: `harvest`, `measure`, `build`,
  `watchlist`; 11:00, 14:00 and after the close; off by default, `market_report.universe`). Candidates
  are the stocks (not funds or indexes) whose median OCC volume over the last 20 stored sessions is at
  least 10,000 contracts a day, plus the underlyings the follow feed trades. A candidate is kept only
  when it is very liquid by measurement inside regular hours: the stock's spread within 0.05% of mid
  or a cent; the worse of its at-the-money call and put on the standard monthly expiry nearest 30
  days (never a weekly) within 3% of mid or five cents; and a median of 10,000 option contracts a day
  over the last ten sessions. Each needs three sessions; fewer is pending, never a pass. A name moving
  to the monthly is judged on its monthly readings once it has three. tastytrade's liquidity rating is
  recorded beside the verdict and decides nothing. `universe/universe.json` lists every name with its
  reasons, in or out. The members are mirrored to a private tastytrade watchlist named
  `cherrypick universe` (`watchlist`, own switch `market_report.universe_watchlist`, off by default):
  the suite's one scheduled write to the broker account, never an order. It previews unless
  `--apply`, replaces only the list it created, reads it back after a write and warns on a difference,
  records each run (`watchlist-sync.json`, and every change or refusal in `watchlist-syncs.jsonl`), and refuses to cut more than half the names at once;
  SPX, NDX, SPY, QQQ and IWM are pinned. The stage counts of this universe are compared with the
  vendor's as rates, never totals, because the two universes differ.
- **Sectors** use Yahoo's taxonomy with GICS names for Consumer Discretionary, Consumer Staples and
  Financials; `universe/sectors.json` is rebuilt each evening and warns when a label is unknown or a
  name changes sector, and `universe/sectors.manual.json` fills gaps. `scripts/fetch_sectors.py`
  fills names the map lacks.
- **The asset-class benchmark is AOR**, not VBINX: Dolt carries it and it is an ETF like every other
  rotation entry. Its stock sleeve is global where a 60/40 built from SPY and AGG would be US-only.
- **No trade ideas.** The report is read-side and places nothing; a report that suggests a trade
  would say so.
- **Not run:** the vendor-fed collectors (editions, chart pages, screeners; `market_report.collector`,
  off) and everything scored against them are described in the engines' entries above. Large options
  trades (flow) are not part of the report (issue #998).

## The skate screen

A screen for short options sold where the seller does not want assignment: covered calls above a
name's recent range and cash-secured puts below it, on the options-tradable names. "Skate" means
collect the premium and avoid assignment (the other objective, getting assigned on purpose at a price
a valuation likes, is not built). It is a read surface, the console's Skate tab; it places no order
and opens no paper position, and it needs none of the income lists. The method's credit is in
[strategy-sources.md](../../../docs/strategy-sources.md). Once a skate trade is open in the real
account, the wheel view in `packages/manage` follows it.

**The band** is our own reconstruction of a range band, named for what it is. Range = highest high
less lowest low over N sessions (N = the trading days to expiry; this fitted the published examples
better than average true range), smoothed by a 10-day simple average; upper band = close + haircut x
range, lower band = close - haircut x range. Two bands are computed for every name, side and Friday
expiry out to 63 days: **fixed** (haircut 0.75 at every expiry) and **by expiry** (a schedule in
config, 0.65 for expiries of 14 days or fewer and 0.75 beyond; a row says so when both land on the
same price). For each band the **skate rate** is the share of past days on which the same band, at the
same strike offset, held to the close N sessions later, over 11 years and the last 3, on a grid of
strikes from 2% inside the band to 5% past it, so the quote step reads the rate at whatever listed
strike it quotes. A strike is not chosen by delta: on average the band matches delta and does not beat
it, but the gap between the two is systematic (where delta's implied odds were low history did
better, where they were high history fell short), so history minus implied is the screen, not the band
alone. An expiry whose band has fewer than 250 windows to judge it on is dropped.

`python -m cherrypick.technicals skate` (job `technicals-skate`, 06:45 ET) writes
`data/technicals/skate/<date>.json`, the plan for the quote step with the history each row is judged
by. It needs only the history store, the verdicts, the broker earnings dates and the chain listings.
An expiry that spans a stock's report is dropped (shorter ones stay), and so is a stock whose report
date is unknown, since unknown is never clear; funds, which never report, are exempt. Sessions to
expiry come from `cherrypick.core.calendar.trading_days_between`.

`skate.py` records history on **split-adjusted, never dividend-adjusted** prices
(`skate.price_bars`): an option's strike stays put when the price drops on an ex-date, so a
dividend-adjusted series would show calls breached that were not. Leveraged, inverse and
volatility funds are dropped by the declared `leveraged_funds.json` (name rule confirmed against
Yahoo's fund category, each entry's `evidence` saying which); its tests fail when a known fund is
removed. An expiry that spans a stock's report is dropped, the shorter ones kept, and the band file
records each name's trailing dividend yield.

**The quotes and the score** (`skate.score`, `best_expiries`, `select`) are read by
`scripts/fetch_screener_greeks.py skate` (jobs `report-skate-quotes-1/2`, 12:00 and 15:05 ET). It is
its own mode and its own jobs, not a pass inside the screener `measure`, so a failure cannot touch the
screener legs. Quotes come in regular hours because an after-close book runs wide. Stage one quotes
every name-side once, on its cycle monthly (or, where a report comes first, its furthest expiry before
it), at each band's strike and one either side. Stage two quotes every weekly to 63 days for the 60
name-sides whose tradable band strike has the widest history-minus-implied gap. Both read each band
moved to the run's price (`skate.shift_for`: band + spot - the band day's close), so a name that has
moved through its band since the close is not quoted on a strike already in the money. The broker's
REST quotes carry no IV, so implied volatility is solved from the mid by `cherrypick.core.bs` (r = 4%,
the name's trailing dividend yield), and the implied skate is 1 - N(d2) for a call and 1 - N(-d2) for a
put, since a skate is judged at expiry (delta is N(d1), the wrong odds). The run writes
`screener-greeks/skate/<date>/<HHMM>.json`. The score: the morning's bands snapped to listed strikes;
history at the strike read off
the band's curve, implied odds from an IV solved at the mid, skate yield, hard filters (two-sided,
tight, open interest) and soft thresholds as a marker. Each leg also carries the fee to open one
short contract (`cherrypick.core.fees`), the net premium and net yield, and the band's history
window count; these are shown only -- the best expiry, `select` and the forward record stay on the
gross, and ranking by net is the user's decision.

Skate yield is premium / capital x 365 / days (capital is the strike for a put, the shares for a
call): a comparison figure, never a median across mixed durations. The **hard filters** hide a row
(open interest at least 100, the leg bars' spread, no earnings in the cycle); the **soft thresholds**
(skate rate at least 84% over the history and 80% over the last 3 years, skate yield at least 6%;
config `skate.soft`) only mark it, so a "passing only" toggle is the one way they narrow the list.
Per name-side and band the best expiry is the one with the most premium per day on the bid among legs
that pass the hard filters, shown beside the monthly. That best expiry is **not a tested edge**: the
put at 14 days against the monthly, held, closed at half credit or rolled (research item 25) gave no
verdict, so the monthly stays the default. `skate.mark_both_sides` marks a name whose call and put
both pass every soft threshold. The Skate tab is described in the
[screeners guide](../../../docs/guide/screeners.md) and
[console pages](../../console/docs/pages.md).

**The forward record** (`skate_record.py`, run by the `technicals-skate` job after the bands, or alone
as `python -m cherrypick.technicals skate-record`; a failure is reported and never fails the bands)
keeps what the tab showed and reads what happened. A row is a session's newest scheduled quote run, per
name-side and band: the band's pick on its best expiry, only when it passed the hard filters. A strike
is kept once, the first session it was shown, since the same strike seen again is the same bet and
counting it daily would shrink the noise the test is judged by. Recording starts at 2026-10-20, the
first session whose picks were scored against the run's price (a boundary: earlier sessions are not in the record). The outcome is read from split-adjusted
closes: `skated` (the close at expiry on the safe side), `tested` (skated, but a bar reached the strike
on the way; counted as skated in the test, as the skate rate counts it) or `through` (finished past
it). The declared test: rows with history minus implied above 5 points must skate more often than their
implied rate, and more often than rows below zero, each by more than the binomial noise (one-sided
z > 1.645: the row count's own Poisson-binomial spread against implied, a two-proportion z against the
below-zero rows), judged per band once 20 distinct expiry dates have settled, weeklies included, about
five months at the screen's weekly-heavy picks. Until then the record says it is not yet decision-grade
and the tab says the gap is a history estimate. Both bands are recorded, so the same record answers
whether the by-expiry band's closer short-dated strikes skate at their implied rate and whether their
extra premium per day survives the extra tests. The reading is `skate/record.json` beside the bands,
with the rows in `record.db`.

**What the screen leaves out.** Placing, rolling or closing anything (the suite places no discretionary
order); support and resistance levels, which the technicals
do not reproduce; and what a breach costs, since a skate rate is a frequency and weighing the loss needs
licensed option prices that stay local.

## Tool Reference

| Command | Purpose |
|---|---|
| `python -m cherrypick.technicals land [--symbols ...]` | Land bars, splits, dividends and IV from the local Dolt clones. Incremental; idempotent. |
| `python -m cherrypick.technicals status` | What the store holds, and the last landing. |
| `python -m cherrypick.technicals liquidity` | Judge every name liquid or not from local data; the illiquid are skipped by broker-spending scripts and hidden from listed views until the monthly sweep. |
| `python -m cherrypick.technicals bars SYMBOL [--raw] [--last N]` | Adjusted (or raw) bars and IV rank (ours, or tastytrade's where Dolt has none). |
| `python -m cherrypick.technicals check-vendor [--all]` | Historical (captures end 2026-10-23): our adjusted bars against every vendor capture; non-zero exit on any disagreement. |
| `python -m cherrypick.technicals check-landed` | The symbols whose bars end before the rest of the store; exits 65 when a cash index is one |
| `python -m cherrypick.technicals check-adjust [--symbols ...] [--tolerance X] [--all]` | The live tripwire: steps in the ratio of our adjusted closes to Yahoo's (`scripts/fetch_yahoo_adjusted.py`), each with its date, size, likely cause and both sides' events; exits 65 on an undeclared step, 1 on a stale Yahoo file. |
| `python -m cherrypick.technicals stages [--session D]` | Every candidate's stage on a session. |
| `python -m cherrypick.technicals score-stages` | Stage rule against every saved edition: side recall, stage agreement, extra rate, counts. |
| `python -m cherrypick.technicals rotation [--session D]` | Every rotation fund's state on a session. |
| `python -m cherrypick.technicals score-rotation` | Rotation rule against every saved edition. |
| `python -m cherrypick.technicals breadth [--sessions N]` | Daily leaders, laggards, net and bullish share. |
| `python -m cherrypick.technicals score-trends` | Trend scores vs every capture: exact, label, within-one. |
| `python -m cherrypick.technicals score-levels [--every] [--sessions 250]` | Vendor levels we place (grid and gap edges) on names whose bars agree to the cent; every capture, or the old session-count window. |
| `python -m cherrypick.technicals score-level-selection` | Where vendor levels sit among grid points, each measure against chance. |
| `python -m cherrypick.technicals score-rank` | Our 1-10 rank (stored whole-market cut-offs) vs the vendor's. |
| `python -m cherrypick.technicals score-signals` | Our six scan rules vs every saved scan list. |
| `python -m cherrypick.technicals score-revisions` | The analyst-revision rule vs every saved board: agree, opposite, missed, not in source, extra. |
| `python -m cherrypick.technicals stage-lists [--session D]` | Our six stage lists on one close, tradable names only, in `stage-lists/<session>.json`, scored against the vendor's watchlists filed under that session and the one before. |
| `python -m cherrypick.technicals board [--session D]` | Write one session's signal board (each stock's count of agreeing methods). |
| `python -m cherrypick.technicals score-board` | The board's six methods vs every saved board: found, tagged, extra; rows on the board's side. |
| `python -m cherrypick.technicals securities [--session D]` | The public security list from local files, `securities/current.json` naming the list readers use, and the public list scored against the vendor's of that day where one is saved. |
| `python -m cherrypick.technicals score-bearing` | The bearing lookup fitted on earlier security lists, scored on the latest. |
| `python -m cherrypick.technicals seed-universe [--write]` | Where the income lists' universe comes from tonight (the security list's rank 1-2 optionable names, or the shipped seed when none is built); `--write` regenerates `seed_universe.json` from the newest PUBLIC list -- tickers only, never the vendor's list, never a figure. |
| `python -m cherrypick.technicals income-lists [--day D] [--source FILE]`, or `--intraday` | Our own short-put and covered-call lists from the newest afternoon income chains: the strike nearest 16 delta within 0.05 (`cherrypick.core.incomerules`), at the working price, earnings against each trade's expiry; from version 2 also the credit-spread list, which has no tested edge (`creditspreads.py`), from version 4 the untested jade lizard list (`jadelizards.py`), from version 5 the debit-spread list, which has no tested edge (`debitspreads.py`), from version 6 each put and call after its opening fee, from version 7 each credit spread, from version 8 each jade lizard form, from version 9 each debit spread width; `income-lists/<session>.json` (`.trial.json` with `--source`). With `--intraday`, today's refreshed reading into `income-lists/intraday/<session>.json`; with none today it exits 1 and writes nothing. |
| `python -m cherrypick.technicals score-screeners [--rescore]` | The income screens' expiry, strike and return rules vs every saved list with its broker chain; one file per session in `screeners/`, totals printed. |
| `python -m cherrypick.technicals skate [--day YYYY-MM-DD]` | The skate screen's fixed and by-expiry range bands for every options-tradable name, side and weekly expiry to 63 days, with each band's skate curve over history; `skate/<day>.json`. |
| `python -m cherrypick.technicals earnings-calendar [--day D] [--dry-run]` | The next 30 days' announcements for the console's earnings tab; one file per session in `earnings-calendar/`, a rerun replacing it. Reads the local Dolt. |
| `python -m cherrypick.technicals study round7 [--workers N] [--count]` | Round 7: entering a bearing (frozen `bearing_table.py`) against random entry; `--count` gives frequencies only. |
| `python -m cherrypick.technicals study round6 [--workers N] [--count]` | Round 6: a revision inside the strong bearing, against the same bearing without one; `--count` gives frequencies only. |
| `python -m cherrypick.technicals history land` | Land Dolt's whole daily history (2011 on, every name) into `history.db`. Incremental. |
| `python -m cherrypick.technicals history fundamentals` | Land Dolt's next-year EPS and sales estimates and quarterly income statements into `history.db` (round 5's inputs). The annual statements the fair-value build reads land in `packages/fundamentals`. |
| `python -m cherrypick.technicals history check` | `history.db` against `eod.db` on the overlap, to the cent, and price jumps no split explains. |
| `python -m cherrypick.technicals study run [--workers N]` | The historical study under analysis plan v2; writes `study/history-results-<stamp>.json`. |
| `python -m cherrypick.technicals study round2 --stage A\|B [--workers N]` | Round 2's declared improvements, discovery on half A, confirmation on half B. |
| `python -m cherrypick.technicals study round3 [--workers N]` | Round 3: Supertrend + Vortex and squeeze + RSI divergence, long and short, against the random and the matched baseline; writes `study/round3-<stamp>.json`. |
| `python -m cherrypick.technicals study round4 [--workers N]` | Round 4: the relative-strength breakout, with and without volume, on the $20M-$300M slice; writes `study/round4-<stamp>.json`. |
| `python -m cherrypick.technicals study round5 [--workers N]` | Round 5: the 1-10 score inside the fundamentals label, against the same label and trigger at the other scores; writes `study/round5-<stamp>.json`. |
| `python -m cherrypick.technicals report [--session D]` | Write one session's report readings and per-name chart files. |

**Entry context (B4).** `entrycontext` tags a ledger's closed trades with SPX against
its 50/200-day, the name's ATR %, relative volume, sector, entry time and holding period, always
as of the close BEFORE the entry session (a test breaks it to `<=` and fails). It reads; nothing
trades on it. The `environment` column is `core.environment`'s label (B8), never a
per-study regime. The CLI also tags `event_day`: the entry day's scheduled events from
`core.events`, reduced by `event_label` to one of `FOMC`, `CPI`, `NFP`, `other_major`, `opex` or
`none`, in that order, and `unknown` where the local calendar files cannot speak for the day. A
calendar fact known before the open, so it keeps the rule above.

**Slice report (B5).** `slices` runs `core.slices` over an arm's trades with this
package's entry context: mean R per cell, n, interval, cells under 30 greyed. In-sample description
only; a cell is never a gate, and a good one is declared in the research register and tested.
It also cuts by weekday and event day. Those are whole-day cuts, so each ranked
cell carries a `placebo`: its per-session mean against random sets of as many sessions
(`core.stats.day_placebo`), where `beaten_by` near 0.5 is what chance gives. A whole-day cell is
also greyed under 10 sessions, since an arm that enters many times a day can fill one with hundreds
of trades from two days; every cell carries its `sessions`.

## The store holds raw; adjusted is computed

`bars`, `splits`, `dividends` and `iv` hold what Dolt states, upserted wholesale so an upstream
correction replaces the old row. Adjusted is `adjust.adjust` on read, so it rebuilds from raw and a
restated dividend changes every reading at once.

**The adjustment is the vendor's, matched not assumed**: proportional dividends (bars before an
ex-date scaled by `1 - D / prior raw close`) and splits (`for / to` on price, inverse on volume).
MSFT matches on all 753 sessions; ANET within a cent where a pre-split division lands on a half
cent. So adjusted prices are stored and returned **unrounded**; rounding is a display decision.
`check-vendor` repeats the comparison; a few OPEN prices differ by tens of cents (the sources
disagree on which print is the open) — a known source difference, not a defect. **`check-vendor`
is historical**: the captures stopped on 2026-10-23, so it compares against a frozen set and
cannot see a new event.

**The live tripwire is `check-adjust`** (`adjust_check.py`). Each evening
`scripts/fetch_yahoo_adjusted.py` keeps a year of Yahoo's adjusted closes for every stored name
(`market-report/adjusted/yahoo.db`, each name replaced whole, since every dividend restates the
past). Each morning after the landing the check reads the ratio ours / Yahoo's, which must be flat
between corporate actions whatever its level.
- **A step** is the median of the five sessions before against the five from (`WINDOW`), placed
  where the means' difference peaks. It fails beyond `TOLERANCE`, 0.2%, read off the first run (933
  names: flat to 0.0005 on 90%, exactly flat on the median name); near the newest session the
  windows shrink and the bar is 10%, so a split Dolt missed is seen the morning after. A smaller
  step two sessions from either end is read one session further in, and dated where the ratio moved, so
  a declared step keeps its date as it reaches the start of Yahoo's year. Yahoo states
  closes to the cent and ours are unrounded, so the bar is never below twice half a cent at the
  window's lowest close (`YAHOO_TICK`): about 1% at $1, under 0.2% from $5, so only names near a
  dollar (PLUG, AMC, SPCE) read a wider bar, and a split on them is still many times it.
- **A missed move beyond 3x is a series restart, not a step** (`series_break` starts our series
  over on it), so the restart is read from the raw closes (`series_restart`); a test fails without it.
- Each step names its cause from its size and both sides' events within three sessions. **Yahoo
  states a spin-off as a split** of the price ratio (BDX 1272:1000).
- **Three causes never fail, by declared rule**, and are listed: `dividend: ours only` (Yahoo's
  chart misses dividends, 57 names on the first run -- ACN's 2026-01-13 1.63 is in neither its
  events nor its adjusted closes); `small split: ours only` (scrip dividends and small
  consolidations Yahoo does not adjust for: PHG, NGG, FER, TRI, OPEN); excursions (two steps that
  undo each other within ten sessions, no event; "undo" within the bar either was read at, the
  cent floor included). A split both sides list on one day with ratios
  within 0.25% (`SPLIT_ROUNDING`: Yahoo states SCCO's 1.0106 stock dividend as 101:100) is one
  event, so the step is classed by its dividends.
- Everything else fails unless declared with its reason: `KNOWN_DIVIDEND_NAMES` excuses only a
  name's differing dividend amounts (the CAD-dividend names and four ADRs; a split on them still
  fails), `KNOWN_STEPS` one dated step. A Yahoo file more than five days behind the store is `stale`
  and fails, so a fetch that stopped cannot pass as a clean check.
- **What the declared names are:** spin-offs we do not model, ticker changes, and the other cases
  above; all other stored names agree with Yahoo. The check is shown to fail on the real store:
  dropping a known 2:1 or 10:1 split from a copy flags that date at 2.0 / 10.0 and exits 65.

**Every comparison with a capture adjusts AS OF the capture's last session**
(`store.adjusted_bars(..., as_of=)`: bars, splits and dividends through that day). A capture states
prices as adjusted then; a dividend since re-scales every earlier bar of ours. Compared as of
today, a name that went ex after its capture agreed on 0 bars and placed none of its levels (an adjusted-as-of-today
comparison misses every name that went ex after its capture). The chart file, `check-vendor`
and the trend/level scorers all use it; a test fails if the chart file stops.

**Three Dolt defects are corrected before adjustment** (`adjust.dedupe_splits`,
`adjust.series_break`): a split of 6:5 or more either way whose ex-date gap (prior raw close to raw
open) is nearer no move than its ratio is dropped (`adjust.contradicted`: SKYD's 2:1, ENVX's 5:4;
smaller splits cannot be judged from a day's move and are kept, and real reverse splits that gap off
their ratio, CHPT and FCEL, stay nearer it); of two same-ratio splits within 20 days only the one the
raw prices jump on is kept; a one-day move beyond 3x either way (a ticker that changed hands) starts
the series over. Real large moves (GME, MRNA) are kept.

**A split Dolt misses is fetched once, by hand.** Dolt can hold only some of a fund's splits
(three of TQQQ's eight), and tastytrade has no split endpoint. `scripts/fetch_split_history.py SYMBOL` reads a
public split-history page into `market-report/splits/split_history.db` (`split_history`), checking
each row against the clone's raw overnight jump: `verified` 1/0/NULL. `store.splits` adds the
verified and uncheckable rows to Dolt's, and `dedupe_splits` keeps one of any pair both state; a
contradicted row is never applied. Not scheduled — run it for a symbol when its adjusted series
shows a fake split-sized crash.

**Dividends: two sources, reconciled.** Dolt alone matched only 86.8% of prices (gaps, zeros, wrong
amounts). `scripts/fetch_dividends.py` fetches tastytrade's per-symbol history (paced, a week
between refreshes); `dividends.reconcile` merges: same event within three days, gaps filled from
either side, tastytrade's amount when within 3x, and a gross outlier on either side losing to the
name's usual payout (the median within two years, never all history). 36 of 40 then match at 99%+.
**Tastytrade states some names' pre-split history on today's share basis** (AAPL, BKNG, AVGO, WMT,
not the sector funds), so an amount is restated by its later splits only where Dolt confirms it, or
confirms the sum of a payout's same-date parts (TPL, COKE);
exact repeats inside one source are one event, and same-date parts that sum to the other source's
amount are one payout (GFI). Where Yahoo's amount for the date matches one same-date entry and not
their sum, the others are dropped (`dividends.drop_ruled_out`: EWZ's 2026-12-15). An event pairs with the
closest amount within three days. A Dolt entry left over beside a paired event is a repeat, and is dropped,
where it states either side's amount within 2% (TTE's 2026-07-01 beside 06-30); one stating another amount
is kept, since it may be a payout tastytrade lacks. One payout tastytrade states at two precisions is one
event (`merge_repeats`). **Yahoo breaks a large tie**: a pair more than 1.2x apart
takes the side Yahoo's amount for the event (`store.yahoo_dividends`, a year of it, put back on its
own date's basis through Yahoo's split list) is within 5% of -- a special payout (CME's annual
variable, ITUB's extraordinary) or a whole history on another basis (HON's tastytrade amounts are
twice Dolt's back to 2009). PBR is excluded by name (`dividends.THIRD_EXCLUDED`): Yahoo mixes its
per-share and per-ADR amounts. The cost is that `check-adjust` cannot flag an event Yahoo decided;
`check-vendor` on every capture is unchanged by it. That takes 207 of 218 captured names to 99%+. What still fails is not reconcilable from these two sources: CAD/CHF amounts (SU, ENB, CCJ,
ALC), spin-offs neither models (APTV, LEN, ILMN), and the vendor's own misses (AU, MU). Those names
are left out of fits that need exact cents.

## Reading Dolt: the query shape is the whole cost

`ohlcv` and `volatility_history` lead their keys with `date`, so a symbol-filtered query walks the
table. Read in **month-wide date windows with no symbol filter**, keep wanted symbols in Python.

- **A symbol Dolt does not list is reported (`not_in_dolt`), never planned** — otherwise it looks
  new every run and re-reads three years each morning.
- **Every read is incremental**: ten days behind a symbol's newest bar (so restatements land), three
  years for a new symbol (the vendor chart's depth), IV likewise over a year.
- **The report names what was left behind** (`land.standing`): `behind` is each symbol whose newest bar
  is before the newest stock bar, `stopped` the ones more than ten days before it (bought or delisted),
  `indexes_behind` any cash index, however old. `check-landed` exits 65 on the last. It is a step of its
  own because a failed landing stops the morning run.

**What it lands** (`symbols.all_symbols()`): every universe **candidate** (not only members — the
stage engine is scored against the vendor's whole table), the 35 rotation ETFs (every fund the
vendor's rotation placed across Sept 21-25, plus XLK, XLV, XLC), the benchmarks (SPY, AOR, AGG,
RSP, QQQ, DIA, IWM), and the newest earnings calendar's optionable names rated liquidity 1 or 2
(`earnings_names`: the calendar's read is ours, so it needs their bars). Dolt carries
no SPX; SPY stands in for it in every engine.

**The cash indexes (`symbols.INDEXES`, SPX) are charted, never measured.** Their bars come from the
broker's daily candles, which `scripts/fetch_index_bars.py` writes to `market-report/index/bars.db`
at 06:00 (a session missing from the daily series is rebuilt from hourly candles only when those
reproduce the daily bars they overlap; `source` says which). `land_index_bars` lands them before
Dolt is touched, with no volume. `store.stocks` excludes them, so an index never enters breadth,
stages, ranks or scoring though the universe lists SPX as a candidate; its chart carries no rank
(a decile of stocks) and null volume.

## Unsolved — measured, not approximated

- **IV rank does not match, and the formula is not why.** The vendor ranks an IV series neither Dolt
  nor tastytrade carries (correlation ~0.65 either way). `store.iv_rank` is ours first, tastytrade's
  where Dolt has no IV (ADRs), naming which in `source` — **a coverage fallback agreed with the
  user, not a claim to match the vendor**. Fetched by the `technicals-iv-rank` job after the close,
  one reading per symbol per session, liquidity rating included for a later `liquidityRank` look.
- **Level selection** (`level_selection.py`, `score-level-selection`): the report can place levels
  exactly but **cannot pick them, and does not approximate it**. Known: levels sit where price spent
  little time (crossing-profile minima, 2-3x chance; touch counts point the wrong way); dated bars
  are swing highs ~82% (supports included), swing lows 0.5%; a level's identity is its date and its
  price is re-derived nightly on the grid (a histogram of bars overlapping each cell fits best);
  the "stale" AMD and MU sets once read as the vendor not recomputing every name nightly were the
  250-session window -- every AMD and MU capture fits the calendar year from its fetch date -- so
  nothing yet says a set is computed on any day but the fetch's; polarity/role reversal is at chance. Price and date do not
  determine each other by any rule tried (~35-37%). **What would settle it is a fixed panel
  re-captured every evening**, turning it into a differential problem; not more fitting.
  - **Which of its levels the vendor's chart DRAWS is a separate, solved question**
    ([vendor-view.md](vendor-view.md)): the two nearest of its support list and of its
    resistance list, never a gap level (`chart.vendor_view`, `VIEW_PER_SIDE`). The chart file
    flags each level `vendor_view`; the console does not show it.
- **Which gaps are drawn**: an unfilled gap mostly needs to be near one current ATR wide (F1 0.91),
  both edges when wider; a crossed gap keeps at most its POST-gap edge; no feature tried says which.
  TradingView's "closed once entered" convention does not fit.

## Scheduling

Every job named below except `technicals-income-lists` and the late `-earnings-calendar` pass runs as a
step of the orchestrator's `morning-data` or `evening-data` pipeline (`orchestrator/jobspec.PIPELINES`):
in order, each no earlier than its time here, a failed landing stopping the steps that read it. The
`*_at` keys are the earliest a step may start. See
`docs/operations.md#pipelines`.

`technicals-land` (06:15 ET daily, after the 05:30 Dolt pull; config block `technicals`), enabled
with Dolt set up. The sql-server it reads is kept by earnings' declared `dolt_service`, with or
without the earnings module on (`orchestrator.config.dolt_hosts`), so switching earnings off does not stop the Dolt-reading jobs
here. The income lists' inputs --
`-dollar-volume`, `-securities`, `-liquidity`, `-iv-rank` -- read no Dolt and need only the block's
switch.
`technicals-iv-rank` runs after the close on trading days. `technicals-screeners` (06:40 ET,
`screeners_at`) scores every saved screener session with its broker chain, after the previous
evening's late greeks run; a scored session is skipped. It runs only while `market_report.collector`
is on (off unless the vendor collector is in use). `technicals-skate` (06:45 ET, `skate_at`)
writes the skate screen's bands from `history.db`, then the forward record
(`skate_record.py`: what the tab showed, what happened at expiry, the declared test; a failure there
is reported and never fails the bands).

The rest run daily under the same `technicals` block (times ET, each overridable by its `*_at` key):
`technicals-index-bars` 06:00, `-history` 06:20, `-fundamentals` 06:25 (the fair-value file is
packages/fundamentals', read here by path), `-report` 06:30,
`-stage-lists` 06:35, `-stage-watchlists` 06:40 (off unless `technicals.stage_watchlists`; writes the broker's `cherrypick ...` watchlists), `-board` 06:45, `-adjust-check` 06:55 (with the
landing; exit 1 is the watchdog's failed-job warning), and `-land-check` last (off with
`technicals.index_bars`); in the evening `-sectors` 18:40,
`-yahoo-adjusted` 19:45 (Yahoo, no credential; both follow `technicals.adjust_check`),
`-dollar-volume` 18:35 (the one that needs no Dolt: it follows the block's own switch),
`-income-lists` 15:10 (after the 14:45 income chains, no Dolt; off with `market_report.income`),
`-earnings-times` 18:45, `-securities` 18:48, `-iv-rank` 18:50, `-liquidity` 18:57,
`-earnings-calendar` 19:10 (and a late pass at 23:40), `-earnings-history` 19:20 (`technicals.earnings_history`, on by default), `-dividends` 19:30, `-revisions` 20:15.
