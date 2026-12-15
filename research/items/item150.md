# 150. Item 98's published 10:30 SPX condor, read once over every stored session from 2020

Declared 2026-12-14, before any outcome of it is computed. A retest of item 98, whose window
(2022-05-16 to 2026-11-13, cut at 2025-07-01) left its filtered arm short of the trades a verdict
needs. The full set's same-day store now reaches back to 2020-01-03, so the same rule can be read
on a longer window, once, with no split. It is an **`entry-filter`** item. Nothing about the rule,
the arms or the replay changes from item 98; `research/items/item98.md` holds the rule's source and
what it leaves unsaid.

- **Question:** does the condor as stated earn after costs on SPX same-day options over every
  session held from 2020, and do its filters pick better days than the ones they skip?
- **The rule as stated (`ic60`):** every weekday at 10:30 ET, a same-day SPX iron condor, the shorts
  about 60 points either side of spot, $15 wings, one contract; entered only with VIX 17 to 30, SPX
  no more than 1% above the previous close and between 1.25% below and level with today's open, and
  a credit of at least 6% of the risk; skipping the last trading day of the month and the
  manufacturing PMI day; out at 75% of the credit, else held to settlement; no stop.
- **The replay:** item 98's three automations, arm for arm (the script's test holds them equal),
  replayed by `cherrypick.automations.driver`, the engine paper runs.
  - **`ic60`:** the rule as stated. The only arm judged.
  - **`ic60-every-day`:** the same structure, credit floor and exit on every session, no market
    filter and no event skip. Its trades on the sessions `ic60` did not enter are the skipped days.
  - **`ic60-hold`:** `ic60` held to settlement. Reported only.
  - **Data:** the full set's SPX same-day store, `SPX-60s-full.db`, every stored exchange trading
    day from 2020-01-03 to 2026-12-11. The store must stay licensed through the run.
  - **VIX at the entry minute:** from the vendor's SPX one-minute store where it holds the session
    (from 2022-05-16). A session it does not hold takes the previous session's Cboe close, which is
    what the engine does for a store with no VIX reading. Those sessions are counted, and `ic60`'s
    trades on them are reported apart from the rest.
  - **Fixed points:** the 60 points and the $15 wing are the source's and are not scaled to the
    index level, so in 2020 the shorts sit further out in percent than they do now. That is the
    rule as stated; the VIX band split and the years show where the trades fall.
- **Windows:** one run, one read, no split (`splits: []`). Item 98 read 2022-05-16 to 2026-11-13
  of these sessions and its result is known, so **a pass is provisional by declaration** and is
  checked forward before anything trades.
- **The rule, two literals in the script; a pass needs both:**
  - **`RULE`, the three bars** on `ic60`'s trades, one a session: capital, the net less the 3-month
    bill on its buying power (the widest wing less the credit) over one day, one-sided t at 2.0 or
    more; tail, 10,000 draws, seed 150, the sample's own trades a year, at two years of mean net;
    delta, the net less the structure's entry delta financed on the same capital to the settlement
    price, t at 2.0 or more. Fewer than 100 trades is no verdict. A trade whose entry delta cannot
    be read is left out and counted: more than 5% of the entries is no verdict.
  - **`FILTER_RULE`, the filters against the days they skip:** `ic60`'s trades against
    `ic60-every-day`'s trades on the sessions `ic60` did not enter (Welch, normal tail): the mean
    difference above zero at one-sided t at 2.0 or more over the window, and above zero in each half
    of it (split 2023-07-01). Fewer than 100 `ic60` trades is no verdict.
- **Minimum detectable effect:** set by the trade count, which the filters decide and which is not
  known before the run; the floor of 100 trades is the least the tail bar reads.
- **Reported, never judged:** per arm, every year; the window at the verdict fill and at the mid;
  exits by kind; fees and slippage; each session's last reason; the skipped days' own summary;
  `ic60-hold` beside `ic60`; the sessions gated on the previous close; and the long run's VIX band
  split and tail beside SPY's.
- **Rival explanations, each with its check:**
  - *It is the structure, whatever the day:* `FILTER_RULE` against the same structure on the days
    the filters skip.
  - *It is the years item 98 already read:* a pass is provisional; the years are reported.
  - *It is the coarser VIX reading before 2022-05-16:* those sessions' trades reported apart.
  - *It is the sample's drift:* the delta bar against the structure's own financed delta.
  - *It is mid fills:* the verdict reads the suite's slippage; the mid is reported beside it.
- **Declared limits:** one-minute samples (a target touched inside a minute is seen at its close);
  no 09:30 print, so the open is the 09:31 sample; the previous close stands in for VIX at the
  minute before 2022-05-16; the event calendar's rule days for PMI; the Welch t treats sessions as
  independent; no stop, as stated, so a single day can lose the whole width less the credit.
- **Expected, recorded before the run:** a fail, as item 98 expected: a condor this far out collects
  little, and settings chosen on the source's own trades rarely survive a new sample.
- **Data and results:** `packages/backtest/scripts/filtered_condor_reread_item150.py`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item150/`, and the register records the
  verdict without figures.
- **Decides:**
  - **A pass:** propose it as an automation in its own group, off, with a `forward` block declared
    before it trades.
  - **A fail or no verdict:** the template is closed; nothing is built.

```register-row
{
  "title": "Item 98's published 10:30 SPX condor, read once over every stored session from 2020",
  "legacy": false,
  "setup": "entry-filter",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per trade, the net over the condor's buying power less the 3-month bill on it for a day: ic60, at 10:30 ET a same-day SPX condor with the shorts nearest 60 points either side of spot and 15-point wings, one contract, entered only with VIX 17 to 30, SPX at most 1% above the previous close and between 1.25% below and level with today's open, credit at least 6% of the risk, skipping MonthEnd and PMI-Mfg, out at 75% of the credit or settled, no stop; replayed by the automation driver",
  "expected": "a fail: a condor this far out collects little, and settings chosen on the source's own trades rarely survive a new sample",
  "sample": "one run over every stored trading day of the full set's SPX same-day store from 2020-01-03 to 2026-12-11, no split; item 98 read 2022-05-16 to 2026-11-13 of it, so a pass is provisional; under 100 trades is no verdict; more than 5% of entries without a readable delta is no verdict",
  "rule": "RULE: splits [], the kit's capital and delta bars at t bar 2, the tail bar (seed 150, 10,000 resamples) at two years of mean net, min 100 trades, coverage 5%; FILTER_RULE: ic60's trades against the every-day arm's trades on the sessions ic60 skipped, Welch t at 2 or more over the window and the difference above zero in each half (split 2023-07-01); a pass needs both",
  "mechanism": "a calm-to-soft first hour with VIX moderate marks a session that stays inside a 60-point band into the close, so a condor sold then expires worthless more often than its premium prices",
  "card": {
    "purpose": "Give item 98's published morning condor the longer window its first read lacked, on the bars every new study is judged by.",
    "hypothesis": "The condor as its source states it earns more than the bill on its buying power, and its filters pick better days than the ones they skip.",
    "hope": "A clear answer either way on a template the first read left without a verdict.",
    "if_pass": "It is proposed as an automation in its own group, switched off, with a forward check declared before it trades.",
    "if_fail": "The template is closed and nothing is built in automations."
  },
  "rivals": [
    {"explanation": "it is the structure, whatever the day", "check": "the filter rule against the same structure on the skipped days"},
    {"explanation": "the years item 98 already read carry it", "check": "a pass is provisional and every year is reported"},
    {"explanation": "the coarser VIX reading before the minute store begins", "check": "those sessions' trades reported apart"},
    {"explanation": "the sample's drift", "check": "the delta bar against the structure's own financed delta"},
    {"explanation": "mid fills", "check": "the verdict reads the suite's slippage; the mid is reported beside it"}
  ],
  "scripts": [
    "packages/backtest/scripts/filtered_condor_reread_item150.py"
  ],
  "tests": [
    "packages/backtest/tests/test_filtered_condor_reread_item150_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 98 on the full set's store from 2020, with no split and the tail bar at two years of mean net; item 98 read the later part of the same window."
}
```
