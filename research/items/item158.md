# 158. Item 42's break-even condor alone, read once from 2020 on the three bars

Declared 2026-12-15, before any outcome of it is computed. A retest of item 42's `be` arm only: the
gated arms, the placebo and the 10-point reference are not re-read. Item 42 judged `be` on its own
session mean and t over a design window with a holdout, every session counted at zero when it did
not enter, and found it failed, over the wide store from 2022-05-16. The suite now judges a premium
structure by the study kit's bars on the capital it ties up, read once over the whole history with
no split. This item reads `be` that way over every session the full set's SPX store holds from 2020,
which keeps the same 40 strikes each side and is kept current.
`research/items/item42.md` and `research/breakeven-condor.md` hold the source and the structure.

- **Question:** does the break-even condor as the source describes it earn after costs, more than
  the bill on the capital its condors hold, over every stored session from 2020?
- **Where the edge would live:** premium: hourly 12-delta condors whose per-side stop at the whole
  credit turns one tested side into a near-flat trade, so surviving trades outweigh double stops.
  Not a signal.
- **Look-alikes:** item 42 (the same arm; failed) is the row this retests. Item 41 (the same rule at
  10-point wings; failed); items 23 and 24 (MEIC's live rule).
- **The structure (`be`, item 42's, nothing tuned):** `be-hourly-1x` as the source doc gives it:
  item 41's `be10` arm with the wing searched over 25, 30, 35 and 40 points and the credit
  equalized across the two sides, no stabilization gate. Replayed by the backtest's own MEIC runner
  (MEIC's engine), so every entry, stop, fill, fee and settlement is MEIC's arithmetic. The script
  builds the arm from item 41's script, one definition, and refuses if that arm ever gains the gate.
- **Settlement:** the store's daily close: the official SPX close where the settlement correction
  replaced the vendor's last print, and the index's end-of-day print elsewhere. No session settles
  at the last underlying print.
- **Costs:** the suite's fee schedule, as MEIC's replay books it.
- **Data:** `SPX-60s-full.db`, the full set's same-day SPX store at one minute with 40 strikes
  each side, every complete session from 2020-01-03 to its last. No fetch. Only sessions with a
  same-day SPXW expiry are stored, so the early years hold fewer sessions than the later ones. The
  result records the span.
- **Windows:** one run, one read, no split (`splits: []`). Item 42 read 2022-05-16 to 2026-10-30
  of these sessions for this arm, from another store of the same strikes, so **a pass is
  provisional by declaration**; the sessions before 2022-05-16 are the part it never read.
- **The rule (`RULE`), the kit's bars on `be`'s sessions:**
  - one observation is a session the arm entered: its net after fees, the buying power of every
    condor it opened that session summed (the wing less the credit, times 100, times the quantity,
    as items 73 and 154 count it), and the 3-month bill on that for one day. A session with no
    entry holds no capital and is not an observation;
  - capital: the net less the bill, one-sided t at 2.0 or more;
  - tail: 10,000 draws, seed 158, the sample's own sessions a year, at two years of mean net;
  - no delta bar: a condor is entered near delta-neutral, so financing its delta is the bill the
    capital bar already charges (items 151 and 154);
  - fewer than 100 sessions is no verdict;
  - coverage: a stored session the replay refused is skipped and counted; more than 5% of the
    stored sessions is no verdict.
- **Minimum detectable effect:** from the run's own spread of session nets, recorded in the local
  result.
- **Reported, never judged:** the sessions item 42 never read (before 2022-05-16) apart; costs; the median session's buying power; condors a session; the
  worst session; each refused session's reason; and the long run's VIX band split and tail beside
  SPY's.
- **Rival explanations, each with its check:**
  - *Summed buying power overstates the capital:* the hourly condors are not all open at once
    after a stop; summing is the conservative count, and the median session's buying power is
    reported.
  - *Fees eat the premium:* the verdict is after MEIC's own fees, reported beside it.
  - *The tail:* the tail bar and the worst session.
  - *The years item 42 read carry it:* a pass is provisional; the sessions from 2020 to 2022-05-13
    are reported apart.
- **Declared limits:** item 42's: one-minute samples; the source's 5-cent buy-back, hand-managed
  longs and dynamic stop tightening are not modelled; one session is one observation.
- **Expected, recorded before the run:** a fail. Item 42 failed on its own bar over nearly the
  same sessions, and the capital bar is the harder one.
- **Data and results:** `packages/backtest/scripts/meic_be_condor_item158.py`. Results stay under
  `~/.cherrypick/data/backtest/results/research/item158/`, and the register records the verdict
  without figures.
- **Decides:**
  - **A pass:** `be` earns a paper arm in MEIC at a declared boundary, with a `forward` block
    declared before it trades. Nothing live.
  - **A fail or no verdict:** the break-even condor stays closed as a MEIC arm.

```register-row
{
  "title": "Item 42's break-even condor alone, read once from 2020 on the three bars",
  "legacy": false,
  "setup": "entry-time",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "0dte",
  "measure": "per session the arm entered, MEIC's own replay net after fees of item 42's be arm (hourly 12-delta SPX condors, 25 to 40 point wings with credit equalized, a per-side stop at the whole credit) over the summed buying power of that session's condors less the 3-month bill on it for a day",
  "expected": "a fail: item 42 failed this arm on its own bar over nearly the same sessions",
  "sample": "one run over every complete session of the full set's SPX same-day store from 2020-01-03 to its last, no split; item 42 read 2022-05-16 to 2026-10-30 of them, so a pass is provisional; under 100 sessions is no verdict; more than 5% of the stored sessions refused is no verdict",
  "rule": "RULE: splits [], the kit's capital bar at t bar 2, the tail bar (seed 158, 10,000 resamples) at two years of mean net, no delta bar, min 100 sessions, coverage 5%; reported, never judged: costs, median buying power, condors a session, the worst session, refusals, the part before 2022-05-16 apart, the VIX band split and the SPY reference",
  "mechanism": "a per-side stop at the whole credit turns a tested side into a near-flat trade, so the surviving sides' premium outweighs the double stops",
  "card": {
    "purpose": "Read item 42's break-even condor again on the measure the suite now uses: its gain over the capital it ties up.",
    "hypothesis": "Hourly condors with a stop at the whole credit on each side earn more than the bill on the buying power they hold.",
    "hope": "A clean answer on whether the strategy as its author describes it earns its capital, without the gate arms clouding it.",
    "if_pass": "A paper arm of it is added to MEIC at a declared boundary, as its forward check; nothing live changes.",
    "if_fail": "The break-even condor stays closed as a MEIC arm, and nothing changes."
  },
  "rivals": [
    {"explanation": "summed buying power overstates the capital", "check": "the conservative count, with the median session's buying power reported"},
    {"explanation": "fees eat the premium", "check": "the verdict is after MEIC's own fees, reported beside it"},
    {"explanation": "the tail", "check": "the tail bar and the worst session"},
    {"explanation": "the years item 42 read carry it", "check": "a pass is provisional; the part before 2022-05-16 reported apart"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_be_condor_item158.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_be_condor_item158_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 42's be arm alone on the study kit's bars over the full set's store from 2020, one read with no split; item 42 judged it on its own session mean over a design window and holdout of the wide store from 2022-05-16."
}
```
