# 16. Put credit spreads on liquid metals and bitcoin funds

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
