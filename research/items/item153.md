# 153. Item 97's breakdown call spread held to settlement, read once from 2020

Declared 2026-12-15, before any outcome of it is computed. A retest of item 97's raw rule with no
stop: a same-day SPX call spread sold when a 30-minute bar breaks below the previous session's low,
held to settlement. Items 97 and 130 read 2022-05-16 to 2026-11-20 of the plain store for this arm,
and item 130's report showed the held arm's results year by year, so **a pass is provisional by
declaration**. The full set's same-day store now reaches back to 2020-01-03, so the same rule is
read on a longer window, once, with no split. It is an **`indicator-rule`** item.
`research/items/item97.md` holds the rule's source and how the signal is read.

- **Question:** does the breakdown call spread, held to settlement, earn after costs on the capital
  it ties up over every session held from 2020, and does it beat the same spread sold at a random
  time on a random session?
- **The signal and the structure:** item 97's, unchanged (the script's test holds the signal, the
  structure and the firing minute equal to item 97's). On 30-minute bars the close crosses below
  the previous session's low by 0.03% more, with the 3-bar rate of change below zero and the close
  below the 20-bar EMA; no entry after 15:00 ET. Sell a same-day call spread, the short the listed
  call nearest 0.30 delta, the long exactly 15 points higher or no trade, one contract. No target,
  no stop, no filter, every weekday; one trade a session.
- **The replay:** the spread is an automation replayed by `cherrypick.automations.driver`, the
  engine paper runs: strikes, fills and fees are paper's arithmetic. The verdict fill is the
  suite's slippage model; the mid is reported beside it.
- **Settlement:** the official SPX close for every session: the public daily SPX file where it
  holds the day, else the store's own close when its source is the index's end-of-day print. The
  store's last-underlying-print closes are never used. Every session of the window has an official
  close; the count without one is reported and is expected to be zero.
- **Data:** `SPX-60s-full.db`, every stored exchange trading day from 2020-01-03 to 2026-12-11. No
  fetch. The store must stay licensed through the run. Only sessions with a same-day SPXW expiry
  are stored, and the signal needs the trading day before to be stored too, so the early years
  hold fewer entries than the later ones.
- **Fixed points:** the 15-point wing is the source's and is not scaled to the index level.
- **Windows:** one run, one read, no split (`splits: []`).
- **The rule, two literals in the script; the arm passes only on both:**
  - **`RULE`, the three bars** on the arm's trades: capital, the net less the 3-month bill on its
    buying power (the wing less the credit) over one day, one-sided t at 2.0 or more; tail, 10,000
    draws, seed 153, the sample's own trades a year, at two years of mean net; delta, the net less
    the spread's entry delta (the store's leg deltas) financed on the same capital to the
    settlement price, t at 2.0 or more. Fewer than 150 trades is no verdict. A trade whose entry
    delta cannot be read is left out and counted: more than 5% of the entries is no verdict.
  - **`CONTROL_RULE`, against chance:** the arm's trades against its placebo's per-session means
    (Welch, normal tail). The placebo sells the same spread at a fixed minute drawn from the arm's
    own entry minutes over the window, 20 draws on every session, seed 153, never only the
    sessions the signal fired on. The mean difference above zero at one-sided t at 2.0 or more over
    the window, and above zero in each half of it (split 2023-07-01). Fewer than 150 arm trades is
    no verdict.
- **Minimum detectable effect:** set by the trade count, which the signal decides; the run reports
  it from its own trades.
- **Reported, never judged:** every year; the window at the verdict fill and at the mid; the part
  items 97 and 130 read apart from the part they did not; exits by kind; fees and slippage;
  sessions, firings and entries; each session's skip reason; entry minutes; the placebo's own
  summary; and the long run's VIX band split and tail beside SPY's.
- **Rival explanations, each with its check:**
  - *It is the time of day:* the placebo draws its minute from the arm's own entry minutes.
  - *It is the structure, whatever the trigger:* the placebo keeps the spread and its exit.
  - *It is the sample's drift:* the delta bar against the spread's own financed delta.
  - *It is the years already read:* the unread part reported apart; a pass is provisional.
  - *It is the settlement print:* every session settles at the official close.
  - *It is the source's selection:* only the raw rule is judged, against a placebo.
- **Declared limits:** one-minute samples, so the previous session's low is its lowest one-minute
  close and a bar's high and low are its minutes' closes; the first bar opens on 09:31; the
  0.30-delta strike reads the store's delta; the placebo's Welch t treats sessions as independent;
  the placebo pool is the whole window's entry minutes, so a drift in entry times across years is
  not matched year by year.
- **Expected, recorded before the run:** no strong view. Item 97 did not pass on the later years;
  a bearish spread entered on weakness has a small sample and a fat right tail.
- **Data and results:** `packages/backtest/scripts/breakdown_call_spread_held_item153.py`. Results
  stay under `~/.cherrypick/data/backtest/results/research/item153/`, and the register records the
  verdict without figures.
- **Decides:**
  - **A pass:** a paper arm in automations as its forward check, off until a `forward` block is
    declared. Nothing live.
  - **A fail on the tail bar alone, with the arm's tail ratio under SPY's over the same window:**
    the same paper arm as a forward check, recorded as a fail.
  - **Any other fail, or no verdict:** the breakdown rule is closed; the source's filtered version
    is not tested.

```register-row
{
  "title": "Item 97's breakdown call spread held to settlement, read once from 2020",
  "legacy": false,
  "setup": "indicator-rule",
  "side": "bearish",
  "structure": "call-credit-spread",
  "window": "0dte",
  "measure": "per trade, the net over the spread's buying power less the 3-month bill on it for a day: on 30-minute bars a close below the previous session's low by 0.03% more, with the 3-bar rate of change below zero and the close below the 20-bar EMA, no entry after 15:00; sell the same-day SPX call nearest 0.30 delta and buy the call 15 points higher, one contract, held to the official close; replayed by the automation driver",
  "expected": "no strong view: item 97 did not pass on the later years, and the sample is small with a fat right tail",
  "sample": "one run over every stored trading day of the full set's SPX same-day store from 2020-01-03 to 2026-12-11, no split; items 97 and 130 read 2022-05-16 to 2026-11-20 of it, so a pass is provisional; under 150 trades is no verdict; more than 5% of entries without a readable delta is no verdict",
  "rule": "RULE: splits [], the kit's capital and delta bars at t bar 2, the tail bar (seed 153, 10,000 resamples) at two years of mean net, min 150 trades, coverage 5%; CONTROL_RULE: the arm against a placebo of the same spread at minutes drawn from its own entry minutes, 20 draws on every session, Welch t at 2 or more over the window and the difference above zero in each half (split 2023-07-01); a pass needs both",
  "mechanism": "a 30-minute close under the prior session's low marks a session that keeps falling or stalls, so a call spread sold then expires worthless more often than its premium prices",
  "card": {
    "purpose": "Read item 97's breakdown call spread, held with no stop, on every session since 2020 and on the bars every new study is judged by.",
    "hypothesis": "A call spread sold on a break below the prior day's low earns more than the bill on its capital and more than the same spread sold at a random time.",
    "hope": "Enough trades over a window with both falling and rising years to say whether the signal adds anything to the spread.",
    "if_pass": "A paper arm is added to automations as a forward check, switched off until its forward block is declared; nothing live changes.",
    "if_fail": "The breakdown rule is closed, unless it fails only on the tail bar with a tail better than the index's, when the paper arm still runs as a forward check."
  },
  "rivals": [
    {"explanation": "it is the time of day", "check": "the placebo draws its minute from the arm's own entry minutes"},
    {"explanation": "it is the structure, whatever the trigger", "check": "the placebo keeps the spread and its exit"},
    {"explanation": "the sample's drift", "check": "the delta bar against the spread's own financed delta"},
    {"explanation": "the years already read carry it", "check": "the unread part reported apart; a pass is provisional"},
    {"explanation": "the settlement print", "check": "every session settles at the official close"}
  ],
  "scripts": [
    "packages/backtest/scripts/breakdown_call_spread_held_item153.py"
  ],
  "tests": [
    "packages/backtest/tests/test_breakdown_call_spread_held_item153_script.py"
  ],
  "results": [],
  "retest": null,
  "retest_note": "A retest of item 97's held arm on the full set's store from 2020, one read with no split, every session settled at the official close; items 97 and 130 read the later part of the window, and item 130's stop variant is not re-read."
}
```
