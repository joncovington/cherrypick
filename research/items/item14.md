# 14. Selecting credit spreads: which names, which side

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
    mean reversion, long, on names trading $300M a day ([setups.md](../../packages/technicals/docs/setups.md),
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
