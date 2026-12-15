# 127. Each name's own IV rank as an entry filter for monthly short puts and put spreads on options-tradable names

*Source: the user, 2026-12-09, after item 92's rebuild: "what changes would you make to get a more
clear read?", then "declare it, IV rank only. I'll take all of your new item recommendations." A
retest of item 92's IV-rank arms on other names, with each name's own implied vol in place of a vol
index, one row per entry, and the filter's own test as the judgment. Realized-under-implied is not
carried over: the user asked for IV rank only. Declared before any option price is read for it.*

- **Question:** on the owner's monthly cycle, managed by the owner's credit-trade rules, do the short
  puts and put credit spreads a name's own IV rank keeps earn more on their buying power than the ones
  it skips on the same names and cycles, and do the kept entries earn above the bill and beyond their
  delta?
- **Where the edge would live:** **implied vol that is high for the name itself.** Selling premium when
  a name's options are dear against their own past year should collect more than the moves that
  follow, if high implied vol overstates the coming move more often than low implied vol does. Against
  it: high implied vol often comes before a real move (a report, a sell-off), and the kept entries may
  only carry more delta into a falling market.
- **What was seen before declaring, said out loud:**
  - Item 92's result, rebuilt on 2026-12-09: every arm failed in design on both of its rules. Its
    design judged one row a month pooled over four funds, so it could detect only a large edge.
  - Item 92's result files had shown holdout figures before (its `holdout_seen` mark of 2026-11-30).
    - So its four funds (SPY, QQQ, IWM, GLD) are left out here, and its threshold of 30 is kept as
      declared there, not re-chosen.
  - This store's path dates for the candidate names (which monthly expiries hold a path, and from when),
    and the technicals liquidity verdict of 2026-12-09. No quote, price or outcome was read.
- **Look-alikes (`hypotheses --similar`, 2026-12-09):** item 92 (failed; retested here on other names,
  with each name's own IV); item 77 (rejected; a weekly index put under the three bars, unfiltered).
  Item 92 also said that, if every arm failed, single names would not be pursued on this question.
  The user asked for this retest on 2026-12-09, so it is said here.
- **Names (`NAMES` in the script):**
  - **The 28 names** are those whose monthly paths from 2016 the store already holds (fetched for other
    studies), less item 92's four funds, kept where the technicals liquidity verdict of 2026-12-09 says
    `tradable`.
  - AAPL, AMD, AMZN, BAC, CAT, COST, CVX, DIS, GOOGL, HD, JPM, KO, MCD, MSFT, NVDA, PEP, PG, TJX, TSLA,
    UNH, V, WMT and XOM are stocks. SLV, SMH, SOXL, TLT and TQQQ are funds.
  - CL, JNJ and KMB had the paths but read `thin`, so they are out.
  - Today's list is hindsight (B11), and a point-in-time bar is applied at each entry (below).
- **The base trade (`SPEC`), item 92's, its functions copied so a change to one study cannot move the
  other:**
  - **Cycle:** each monthly expiry from 2016-03-18 to 2026-11-20 (when the third Friday is a holiday,
    the Thursday before it, the date the store holds it under).
  - **Entry:** the first trading session 60 calendar days before the expiry, or the next, and none under
    45 days. One entry per name per cycle, read at the session's close from the end-of-day chain.
  - **Structures:**
    - a **short put nearest 16 delta**, cash-secured;
    - a **put credit spread, short nearest 20 delta and long nearest 10 delta**.
    - Deltas are Black-76 at r = 0 off the chain's mids and parity forward (`study.chains`).
  - **Point-in-time liquidity:** the short leg's bid-ask at entry must be inside `core.legbars`' spread
    bar (10% of its mid, or a nickel), or the entry is skipped and counted. Open interest is not in the
    store, so it is not checked.
  - **Management, the owner's credit-trade rules:**
    - take profit at 50% of the credit;
    - stop when the loss equals the credit, or at 50% of max loss on a spread whose credit stop cannot
      fire;
    - close at 21 days to expiry; no rolls;
    - read at each close, and a session without a mark holds.
  - **Money:** mid with core's slippage model (the verdict fill), core's option fees, settlement and
    assignment fees, every column apart.
- **The filter (`SPEC["iv"]`), read on the session before entry:**
  - **The reading:** each session, the mean of the Black-76 implied vols of the out-of-the-money put and
    call nearest the forward, on the monthly expiry nearest 30 days out (14 to 66 days), from the name's
    own chain.
  - **The rank:** that session's reading placed in the readings of the 252 trading sessions ending with
    it, (last − low) / (high − low) × 100. It needs a reading that session and at least 200 in the year;
    otherwise the entry is skipped and counted. A name's first year of paths only builds its readings.
  - **Judged:** rank ≥ 30. **Reported only:** ≥ 50, ≥ 70, and the unfiltered base.
- **Arms:** judged `put-ivr30` and `spread-ivr30`; reported only: `put-base`, `spread-base`,
  `put-ivr50`, `put-ivr70`, `spread-ivr50` and `spread-ivr70`.
- **Windows:** one run, split at **2020-01-01** (the suite's split). Design runs from each name's first
  rank (about 2017) to 2019, and the holdout from 2020. The holdout is read only after a design pass of
  both rules: the kit opens its bars' holdout on the bars alone, so the script closes it again
  (`withhold`) unless the filter's design passed too, and the bars then give no verdict. A reported arm
  reads only the parts its structure's judged arm read.
- **The rule, two literals in the script; a pass needs both:**
  - **`FILTER_RULE`, the test:**
    - per entry, net over buying power, the entries the rank keeps against those it skips on the same
      structure and names;
    - the difference of means at one-sided **t ≥ 2.0**, standard errors clustered by cycle (CR1), in
      the design part;
    - the difference must also be above zero in each design time-half (cut at 2018-07-01) and in each
      name-half (`core.robustness.name_half`, B9);
    - after a design pass of both rules, the holdout difference must be above zero;
    - fewer than 100 entries on either side in the design, or 60 in the holdout, is no verdict.
  - **`RULE`, the floor:**
    - the kit's three bars on the kept entries, one row per entry: capital (net less the 3-month bill on
      the buying power over the days held), tail (10,000 resamples, seed 127, a year at the sample's
      own rate) and delta (each entry's delta financed on its own buying power);
    - **t ≥ 1.0**; fewer than 100 design or 60 holdout entries is no verdict.
    - Rows of one cycle move together across names, so the kit's t overstates here. That is why these
      bars are a floor (the kept trades earn above the bill and beyond their delta) and the filter rule,
      clustered by cycle, is the test.
  - **Two arms:** t 2.0 sits above Holm's one-sided bar for two (0.05 / 2, about t 1.96), so Holm never
    binds.
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor in the store's quality
  report as the study finds it (60% two-sided, 15 strikes a chain) is dropped from both kept and
  skipped, and named in the result. The few paths the chain fetches fall in name-years the report has
  already read.
- **Reported, never judged:**
  - per arm and part: entries, win rate, mean and total net, mean return on buying power, credit, days
    held and exits by kind;
  - every name, each name-half and every year;
  - each arm without 2020-02 to 2020-04;
  - entries with a report in the 30 days after entry apart from those without;
  - the filter's design difference on entries with no report in those 30 days;
  - the reported arms under the same bars;
  - `long_run`.
  - Each is cut to the parts its verdict read.
- **Rival explanations, each with its check:**
  - *Delta, not premium (a filter that keeps falling markets' entries):* the delta bar on the kept
    entries; kept against skipped in return on buying power.
  - *Reports:* high implied vol 30 days out is often a coming report. **Check:** the filter's difference
    reported on entries with no report in the 30 days after entry, and the two groups apart. Report
    dates are Yahoo's joined with Dolt's, read once by `plan`, their file's hash in the result's
    `inputs`; an entry whose report dates do not bracket its 30 days is reported in a group of its own.
  - *One crash and its rebound:* the tail bar; each arm reported without 2020-02 to 2020-04.
  - *A few names:* both name-halves must agree in design, and every name is reported.
  - *The management, not the filter:* kept and skipped run the same management.
- **Minimum detectable effect:** computed at the cycle, the unit that bounds the power, on the filter's
  own statistic: each design cycle's mean return on buying power over the kept entries less that over
  the skipped ones, by `core.robustness.planned_mde` (paired, within the cycle), and reported beside
  the verdict under the results directory (a licensed figure, so not here).
- **Robustness (B13), reported beside the verdict and never used to re-choose:** the ranks of 50 and
  70 as the threshold's neighbors; the kept entries' costs at 1.5 and 2 times (`cost_stress`, 1.5
  times the declared stress a pass must survive); the bootstrap of their own drawdown and losing streak
  (`drawdown_range`); each year's worst drawdown (`long_run`); the name-halves. `max_size` is not
  reported: each entry is one contract, and sizing to the account is the suite's credit-spread rule.
- **Declared limits (B11):**
  - Exits are read once a session, at the close, and early assignment is not modelled (an upper bound
    for the short put).
  - The names are today's list (hindsight).
  - The design years were mostly calm, and leveraged funds (SOXL, TQQQ) carry their own decay.
  - A name's first year only builds its readings, so its design is shorter.
  - Rows of a cycle are not independent, which the filter's clustering reads and the floor's t does
    not.
  - The store's paths were fetched for other studies, so their start dates vary. A path is used from
    66 days before its expiry.
- **Forward check:** none at declaration. A pass changes an engine gate (below), and its forward check
  is declared in that change before it ships.
- **Data:** the vendor's end-of-day chains.
  - `plan` declares, per name and monthly expiry, a path the store already holds whole from 66 days
    before the expiry, else that path. The chain's fetch rows fetch only the few the store lacks,
    mostly the early years of SOXL, TQQQ, AMD, SMH and TSLA.
  - `plan` also reads the report dates once.
  - The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A judged arm passes:** a gate on a name's own IV rank (the engine has only `vol_index_rank` today)
    is proposed for that structure, enrolled with its forward check, and the income and wheel screens
    may show the rank beside their candidates.
  - **Both fail or no verdict:** IV rank, the vol index's or the name's own, is not used as an entry
    filter for monthly short premium in the suite, and the bot builder's IV-rank condition stays out of
    the engine.

```register-row
{
  "title": "Each name's own IV rank as an entry filter for monthly short puts and put spreads on options-tradable names",
  "legacy": false,
  "setup": "variance-premium",
  "side": "bullish",
  "structure": "short-put",
  "window": "monthly",
  "measure": "per entry, net over buying power of the monthly short puts (16 delta, cash-secured) and put spreads (20/10 delta) entered 60 days out and managed by the owner's credit-trade rules, on 28 options-tradable names from the vendor's end-of-day chains, the entries each name's own 30-day at-the-money IV rank (252 sessions) keeps at 30 or more against those it skips, standard errors clustered by cycle; the kept entries also under the kit's three bars",
  "expected": "entries made when a name's own implied vol ranks high in its year earn more on their buying power than those made when it ranks low, and earn above the bill and beyond their delta",
  "sample": "one run, split at 2020-01-01; design from each name's first rank (about 2017) to 2019, holdout from 2020; under 100 entries a side in design or 60 in the holdout = no verdict",
  "rule": "FILTER_RULE: kept less skipped net over buying power, one-sided t >= 2.0 clustered by cycle in design, above zero in each design time-half and name-half, then above zero in the holdout; RULE (the floor): the kit's capital, tail and delta bars on the kept entries, one row per entry, t bar 1.0, min_n 100, holdout 60, tail a year at the sample's rate, 10,000 resamples, seed 127; a pass needs both",
  "mechanism": "high implied vol against a name's own past year may overstate the coming move, so short premium sold then may collect more than the moves that follow",
  "card": {
    "purpose": "Find out whether a name's own IV rank picks the months when selling a monthly put or put spread pays, so the suite knows whether to add it as an entry gate.",
    "hypothesis": "Monthly short puts and put spreads entered when a name's own IV rank is 30 or more earn more on their buying power than those entered when it is lower, on the same names and cycles, and earn above the bill and beyond their delta.",
    "hope": "The kept entries beat the skipped ones in the design, in both time-halves and both name-halves, and again in the holdout from 2020.",
    "if_pass": "A gate on a name's own IV rank is proposed for the automation engine for the passing structure, enrolled with its forward check, and the income and wheel screens may show the rank.",
    "if_fail": "IV rank is not used as an entry filter for monthly short premium in the suite, and the bot builder's IV-rank condition stays out of the engine."
  },
  "rivals": [
    {"explanation": "delta, not premium: the filter keeps entries that carry more delta into a falling market", "check": "the delta bar on the kept entries; kept against skipped in return on buying power"},
    {"explanation": "reports: high implied vol 30 days out is often a coming report", "check": "the filter's difference reported on entries with no report in the 30 days after entry"},
    {"explanation": "one crash and its rebound", "check": "the tail bar; each arm reported without 2020-02 to 2020-04"},
    {"explanation": "a few names decide it", "check": "both name-halves must agree in design; every name reported"},
    {"explanation": "the management, not the filter", "check": "kept and skipped run the same management"},
    {"explanation": "item 92's result was seen first", "check": "said in the declaration; its four funds are left out and its threshold of 30 kept, not re-chosen"}
  ],
  "scripts": [
    "packages/backtest/scripts/ivr_single_names_item127.py"
  ],
  "tests": [
    "packages/backtest/tests/test_ivr_single_names_item127_script.py"
  ],
  "results": []
}
```
