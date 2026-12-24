# 172. A debit spread against the credit spread on the same chart-setup entries, when a name's own IV rank is low

*Source: the owner, 2026-12-24. A debit-spread list is being specified for the Screeners page: a
debit vertical in a chart setup's direction on names whose own IV rank is low, beside the
credit-spread list that sells the other side of the same setups. The owner asked whether the debit
side does better than the credit side when the rank is low, added a 0.30-delta long to the two long
deltas proposed, and chose the names the same day. Declared before any option price is read for it.*

- **Question:** on the chart setups' entries where a name's own IV rank is under 20, does a debit
  spread in the setup's direction earn more on its risk than the credit spread the list would sell on
  the same entry, at a long delta of 0.30, 0.45 or 0.60, and does that debit spread earn above the bill
  and beyond its delta?
- **Where the edge would live:** **the price of the options, given the same direction call.** Both
  structures bet on the setup's direction and both are held to the expiry, so what separates them is
  what they are long and short of. The credit spread is short the strikes near the money; the 0.30
  debit spread is long a strike out of the money and gains most from a large move; the 0.60 debit
  spread sits close to the credit spread's payoff from the other side. If a low rank means options are
  cheap against the movement that follows, the debit spreads should beat the credit spread there, the
  0.30 one most. Against it: item 17 found no setup that paid as a credit spread, so the direction
  call itself has no tested edge; items 92 and 127 found the rank did not pick when selling paid; and
  by put-call parity a debit and a credit vertical at the same strikes are the same trade, so any
  difference here comes from the strikes each one uses.
- **What was seen before declaring, said out loud:**
  - Item 17's result: no setup, side, short or width passed as a credit spread, on the wider universe.
  - Items 92 and 127 (failed): IV rank as a filter for monthly short premium.
  - The count of chart-setup signals on the 32 names from 2017, read from public daily bars only:
    about four thousand, a little over half of them bearish. No option price or outcome was read.
  - The store's path dates for the 32 names, as item 171 read them.
  - The screener's readings on 2026-12-23 (which names had a fresh setup and a low rank that day).
    They are not in the study's window.
- **Look-alikes (`hypotheses --similar`, 2026-12-24):** none returned. Named by hand: item 17 (failed;
  the same setups as credit spreads, re-read here as the comparator on fewer names), item 14 and item
  15 (credit spreads on selected names), items 92 and 127 (IV rank as a filter), and item 171
  (declared the same day: the rank's own premise, on a straddle).
- **Names (`NAMES` in the script), the owner's choice of 2026-12-24:** item 171's 32, the names whose
  monthly paths from 2016 the end-of-day chain store already holds.
  - AAPL, AMD, AMZN, BAC, CAT, COST, CVX, DIS, GOOGL, HD, JPM, KO, MCD, MSFT, NVDA, PEP, PG, TJX, TSLA,
    UNH, V, WMT and XOM are stocks. GLD, IWM, QQQ, SLV, SMH, SOXL, SPY, TLT and TQQQ are funds.
  - Item 17 left leveraged funds out; SOXL and TQQQ are in here, and reported by name.
  - On the technicals liquidity verdict of 2026-12-24, MCD, PEP, PG, TJX and TQQQ do not read
    `tradable` (they did on 2026-12-09's, item 127's); the names are kept as the owner chose them.
    A verdict is hindsight either way (B11), and a point-in-time bar is applied at each entry (below).
- **The entries (`SPEC`):**
  - **Signals:** the technicals chart setups exactly as [setups.md](../../packages/technicals/docs/setups.md)
    states them, parameters unchanged: trend following, pullback, mean reversion and breakout are
    bullish, their short mirrors bearish. Read from the technicals history store's daily bars by
    `plan`, once, into the results folder.
  - **Entry:** the close of the session after the signal. One entry per name, session and direction,
    however many setups signalled it; a name signalling both directions on one session gives two.
  - **Expiry:** the latest monthly expiry 30 to 45 days after entry; no trade when there is none.
  - **Splits:** an entry with a split's ex-date after it and on or before its expiry is skipped and
    counted. The store restates a path's strikes from the ex-date, so a spread opened before it
    cannot be settled on the strikes it was opened at. Ex-dates are the kit's calendar
    (`study/splits.csv`) and one it lacks, TJX's of 2018-11-07, seen in the store's strike ladder.
- **The structures, each one contract a leg, opened on the same entry chain:**
  - **Debit spread, three judged arms:** a vertical in the setup's direction (calls when bullish, puts
    when bearish), long the strike nearest **0.30, 0.45 or 0.60** delta and short the strike nearest
    that delta less 0.20, further out of the money.
  - **Credit spread, the comparator:** the credit-spread list's shape on the other side (puts when
    bullish, calls when bearish), short the strike nearest 0.40 delta and long the strike nearest 0.20
    delta beyond it.
  - **Deltas:** Black-76 at r = 0 off the chain's mids and parity forward. An in-the-money strike takes
    the delta of the out-of-the-money option at the same strike, plus or minus one. A leg more than
    0.08 from its target delta is no trade for that structure, counted.
  - **Point-in-time liquidity:** every leg's bid-ask at entry inside `core.legbars`' spread bar (10% of
    its mid, or a nickel), or that structure is skipped and counted. Open interest is not in the store.
  - **Exit:** held to the expiry and settled at intrinsic from the expiry close's parity forward. This
    is the scoring convention item 17 used; the live position decides the real exit.
  - **Money:** mid with core's slippage model (the verdict fill), core's option fees, and the exercise
    or assignment of each leg in the money, every column apart. Risk is the debit for a debit spread
    and the width less the credit for the credit spread; return on risk is net over that.
  - The sizing rule the list will use (a share of net liq) is not part of the test: each structure is
    one contract and compared on its return on risk.
- **The rank (`SPEC["iv"]`), item 127's and item 171's, read on the session before entry:** each
  name's own 30-day at-the-money implied vol from its chain, placed in its past 252 sessions (at least
  200 readings). **Low is under 20.** An entry with no rank is skipped and counted. This is not the
  screener's rank, which has no history here.
- **Arms:** judged `debit30`, `debit45` and `debit60`, each on the entries whose rank is under 20.
  Reported only: each of them on the entries at 20 or more, and the credit spread in both bands.
- **Window, one run:** one read over the whole window, from each name's first rank (about 2017) to the
  2026-12-18 expiry. `RULE` has `splits: []`: there is no holdout.
- **The rule, two literals in the script; a pass needs both:**
  - **`COMPARE_RULE`, the test, per arm:**
    - on the low-rank entries where both structures priced, each entry's return on risk as the debit
      spread less its return on risk as the credit spread;
    - the mean of those differences at one-sided **t ≥ 2.2**, standard errors clustered by expiry;
    - the mean must also be above zero in each time-half (cut at 2022-01-01) and each name-half
      (`core.robustness.name_half`, B9);
    - fewer than 100 paired entries is no verdict.
    - t 2.2 sits above Holm's one-sided bar for three arms (0.05 / 3, about t 2.13), so Holm never
      binds.
  - **`RULE`, the floor:** the kit's three bars on the debit spread's low-rank entries, one row per
    entry: capital (net less the 3-month bill on the debit over the days held), tail (the
    99th-percentile one-year drawdown under two years of mean net, 10,000 resamples, seed 172, a year
    at the sample's own rate) and delta (each entry's delta financed on its own debit); **t ≥ 1.0**;
    fewer than 100 entries is no verdict. Rows of one expiry move together, so the kit's t overstates:
    the bars are a floor and the comparison is the test.
  - A failure of either rule fails the arm; a pass needs both; anything else is no verdict.
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor in the store's quality
  report as the study finds it (60% two-sided, 15 strikes a chain) is dropped, and named in the result.
- **Reported, never judged:**
  - the same comparison on the entries at a rank of 20 or more, so the two bands can be read side by
    side;
  - each debit spread at 20 or more and the credit spread in both bands, under the same bars;
  - every group by direction, with a report inside the trade and without (the list's "earnings in
    cycle" filter), funds apart from stocks, by name and by year;
  - the paired comparison in both rank bands, and every group, by VIX band: under 15, 15 to 20 and
    over 20 on Cboe's close of the entry session, the close the entry is priced at;
  - each judged arm by MEIC's VIX bands and year by year (`long_run`), and its costs at 1.5 and 2 times.
- **Rival explanations, each with its check:**
  - *The direction call, not the structure:* both structures are priced on the same entries and the
    test is their paired difference, so a setup that simply worked lifts both.
  - *Delta, not price:* the debit spreads carry different deltas from the credit spread. **Check:**
    the delta bar on each debit spread, and the comparison is on return on risk, reported by direction.
  - *Reports:* a report inside the trade moves a stock more than its rank suggests. **Check:** every
    group reported with and without one; report dates are Yahoo's joined with Dolt's, read once by
    `plan`, their file's hash in the result.
  - *A few names, or the leveraged funds:* both name-halves must agree, and every name is reported.
  - *Strike spacing:* on a name with coarse strikes the legs land far from their target deltas.
    **Check:** the 0.08 tolerance, with the skips counted per structure.
  - *Items 17, 92 and 127 were seen first:* said above; the rank edge of 20 and the long deltas are
    taken from none of them.
- **Minimum detectable effect:** at the expiry, the unit that bounds the power: each expiry's mean
  paired difference, by `core.robustness.planned_mde`, reported beside the verdict under the results
  directory (a licensed figure, so not here).
- **Robustness (B13), reported beside the verdict and never used to re-choose:** the three long deltas
  are each other's neighbours; costs at 1.5 and 2 times (`cost_stress`); the name-halves; `long_run`.
  `max_size` is not reported: each entry is one contract, and sizing is the list's own rule.
- **Declared limits (B11):**
  - Held to the expiry: no early exit, and early assignment is not modelled, so the credit spread and
    a debit spread with a short leg in the money are upper bounds.
  - An ex-dividend date inside a call spread is not excluded.
  - Entries on one name can overlap, and rows of one expiry are not independent; the comparison's
    clustering reads the second and the floor's t does not.
  - The names are today's list (hindsight), and fewer than item 17's, so a setup-by-setup read is not
    attempted: the setups are pooled by direction.
  - The setups have no tested edge (item 17), so the floor is unlikely to pass on direction alone.
  - A name's first year only builds its readings.
- **Forward check:** none at declaration. A pass changes a screen (below), and its forward check is
  declared in that change before it ships.
- **Data:** the vendor's end-of-day chains, the technicals history store's daily bars (public), and
  the report dates.
  - `plan` writes the entries, the report dates and the path requests: per name and monthly expiry, a
    path the store already holds whole from 66 days before the expiry, else that path. The chain's
    fetch rows fetch only the few the store lacks.
  - The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **An arm passes:** that long delta and the low-rank gate are proposed for the debit-spread list,
    with a forward check declared before anything changes. The list is not the tested trade as it
    stands: it reads the broker's rank, sizes its short leg to the account, and cannot build a
    0.60-delta long until its chain fetch quotes in-the-money strikes. So its "no tested edge"
    label stays until the list's own rule matches the passing arm.
  - **Every arm fails or has no verdict:** the debit-spread list keeps its "no tested edge" label and
    its rank becomes a shown column, not a claim; no long delta is preferred on evidence.

```register-row
{
  "title": "A debit spread against the credit spread on the same chart-setup entries, when a name's own IV rank is low",
  "legacy": false,
  "setup": "chart-setup",
  "side": "both",
  "structure": "debit-spread",
  "window": "monthly",
  "measure": "per entry, return on risk of a debit vertical in a chart setup's direction (long 0.30, 0.45 or 0.60 delta, short 0.20 delta less) less that of the credit spread on the other side (short 0.40, long 0.20 delta) on the same entry and the monthly expiry 30 to 45 days out, held to the expiry, on 32 options-tradable names from the vendor's end-of-day chains, on the entries where the name's own 30-day at-the-money IV rank (252 sessions) is under 20, standard errors clustered by expiry; each debit spread also under the kit's three bars",
  "expected": "where a name's own implied vol ranks low, the debit spread earns more on its risk than the credit spread on the same entries, the further out-of-the-money long most, and earns above the bill and beyond its delta",
  "sample": "one run over the whole window, from each name's first rank (about 2017) to the 2026-12-18 expiry, no split; under 100 paired entries or 100 entries = no verdict",
  "rule": "COMPARE_RULE per arm: mean paired difference in return on risk, debit less credit, on the low-rank entries, one-sided t >= 2.2 clustered by expiry (above Holm for three arms), above zero in each time-half (cut 2022-01-01) and name-half; RULE (the floor): the kit's capital, tail and delta bars on the debit spread's low-rank entries, one row per entry, t bar 1.0, min_n 100, tail the 99th-percentile one-year drawdown under two years of mean net (max_ratio 2.0), a year at the sample's rate, 10,000 resamples, seed 172; a pass needs both",
  "mechanism": "when a name's options are cheap against its own past year, buying them in a setup's direction may pay more for the same direction call than selling the other side does",
  "card": {
    "purpose": "Find out whether a debit spread is the better way to trade a chart setup when a name's IV rank is low, and which long strike to use, before the debit-spread list makes that claim.",
    "hypothesis": "On setup entries where a name's own IV rank is low, a debit spread in the setup's direction earns more on its risk than the credit spread the list would sell on the same entry.",
    "hope": "At least one long delta beats the credit spread in the whole run, both time-halves and both name-halves, and clears the three bars.",
    "if_pass": "The passing long delta and the low-rank gate are proposed for the debit-spread list with a forward check, and the list keeps its no-tested-edge label until its own rule matches the passing arm.",
    "if_fail": "The debit-spread list keeps its no-tested-edge label, its rank becomes a shown column and not a claim, and no long delta is preferred on evidence."
  },
  "rivals": [
    {"explanation": "the direction call, not the structure", "check": "both structures priced on the same entries; the test is their paired difference"},
    {"explanation": "delta, not price: the structures carry different deltas", "check": "the delta bar on each debit spread; the comparison on return on risk, reported by direction"},
    {"explanation": "earnings reports inside the trade", "check": "every group reported with and without a report in the trade"},
    {"explanation": "a few names or the leveraged funds decide it", "check": "both name-halves must agree; every name reported"},
    {"explanation": "coarse strikes put legs far from their deltas", "check": "a leg over 0.08 from its target is no trade, counted per structure"},
    {"explanation": "items 17, 92 and 127 were seen first", "check": "said in the declaration; the rank edge and long deltas are taken from none of them"}
  ],
  "scripts": [
    "packages/backtest/scripts/setup_debit_against_credit_item172.py"
  ],
  "tests": [
    "packages/backtest/tests/test_setup_debit_against_credit_item172_script.py"
  ],
  "results": []
}
```
