# 125. The skate band's range: back-to-back blocks of true range against the rolling high-low, on the 14-day put and call

*Source: the user, 2026-12-08, after a scratch comparison of three band formulas: "spec out a study
so we can quantify this." The owner's calls of the same day: the 14-day weekly; puts and calls, each
judged alone; the 30-day HV one-sigma band reported only; one holdout part from 2021, with no design
part (below). First declared before any option price was read for it, and changed once since (below).*

- **Question:** does a 14-day skate put, or covered call, struck at a band built from back-to-back
  blocks of true range earn more after costs than the same trade struck at `technicals skate`'s
  current band, on the same names and entry days?
- **Where the edge would live:** **strike placement**, a sharper reading of how far a stock travels
  in the days to expiry. The block band reaches back ten holding periods where the current band
  reaches ten sessions past one, so it is slower to shrink after a quiet fortnight. If option
  prices do not already carry that difference, strikes at the block band give up less to breaches
  than they lose in premium. Against it: the two strikes are often the same or one listing apart,
  and a strike that is breached less often is usually one that pays less.
- **What was seen before declaring, said out loud:** a scratch run on 2026-12-08 (split-adjusted
  daily bars from the history store, 161 names of the skate universe, 2012 on) read how often each
  formula's band was breached at two haircuts and at matched distance, over both windows. At matched
  distance the block band was breached a little less on both sides at 5 to 20 sessions, and by less
  at 40. No option price was read. The breach side of this question is therefore partly seen in the
  holdout; only the premium side is fresh. The same session tried to match the band to two published
  readings of the educator's own band on one stock and day, and neither formula matched: the block
  band is our reading of a description, not the educator's indicator.
- **Look-alikes:** item 25 (the skate put's expiry and management: no verdict on any arm); the
  2026-10-18 skate wishlist study (the current band sits about where delta puts it, and beats delta
  near the money but not far out); items 57, 69 and 78 (weekly index puts, struck by delta). No
  rejected look-alike in the register (`hypotheses --similar`, 2026-12-08).
- **Rival explanations, each with its check:**
  - *Distance, not formula:* the block band may simply sit further out on average. **Check:** both
    bands at the same haircut fixed before the run, each difference judged against its financed
    delta difference (the delta bar), so a strike further out that earns less premium is priced;
    each band's mean distance from the close reported beside the verdict.
  - *Drift:* a short put is long the stock, a covered call short its upside. **Check:** the delta
    bar on the paired difference.
  - *A few market days decide it:* breaches cluster on the same sessions across names. **Check:**
    the judged unit is the expiry cycle, every name's difference on that expiry summed, never the
    single trade.
  - *A few names:* **Check:** the per-name sign count of the difference reported beside the verdict.
  - *Costs:* **Check:** the difference at 1.5 and 2 times the costs reported beside the verdict.
  - *The haircut:* **Check:** fixed at the band's own 0.75 here; 0.65 and 0.85 reported as
    neighbours (plateau or lone peak), never judged.
- **The structure:** per name and side, one position at a time.
  - **Entry:** at the close of the first session, while flat, with a weekly expiry 12 to 16
    calendar days out; that expiry is the trade's. N is the trading sessions from entry to expiry
    (`core.calendar`), half days counted as sessions and never entry days.
  - **Current band:** the close ± 0.75 × the 10-session average of the highest high less the lowest
    low over N sessions (`technicals.skate.smoothed_range`).
  - **Block band:** the close ± 0.75 × the mean of ten back-to-back N-session true ranges ending at
    the entry session, each the larger of its blocks' highest high and the close before the block,
    less the smaller of its lowest low and that close.
  - **Reported only:** the 30-day HV one-sigma band, the close × (1 ± HV × √(N/252)), HV the sample
    deviation of 30 daily log returns × √252 (a public TradingView covered-call strike script's
    stated method; its source not read).
  - **Strike:** a put at the first listed strike at or below the lower band, a call at the first at
    or above the upper band. Where both bands pick one strike the pair's difference is zero, and it
    counts.
  - **Earnings:** a stock whose report falls on or before the expiry is not entered, for either
    band; an unknown date is not clear (item 25's reading of Dolt's `earnings_calendar`). Funds are
    exempt.
  - **Splits:** an entry whose span holds a split is not taken (`study.splits`).
  - **Exit:** held to expiry, settled at the expiry close's intrinsic value with the $5 settlement
    fee; the shares are not kept. The covered call is measured as the short call alone: the shares
    are the same under both bands.
- **Costs:** the broker's fees from `core.fees`; the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid), a quarter reported as the stress, mid as context. A leg is
  sold when its entry quote is two-sided; one that is not drops the pair under both bands. The pairs
  whose legs both pass `core.legbars`' spread bar (10% of mid or a nickel) are reported beside the
  verdict with their share, never judged.
- **Changed 2026-12-09, after the first result was read:** the first run dropped every pair with a leg
  past `core.legbars`' spread bar. That bar was set from intraday readings, while the store holds
  end-of-day quotes, so it left out entries the costs already charge for, and the skips named the
  first band checked when both failed. The user chose to sell every two-sided leg, the costs charging
  its spread, to count each band's skip on its own, and to report the bar's subset beside. The bands, the
  rule, the windows and the arms are unchanged; the first result was read before this change, so the
  rerun's verdict is read knowing it. Logged in the script's `REPLAY_CORRECTIONS`.
- **Arms:** **judged:** `put:block-current` and `call:block-current`, each one row per expiry: the
  sum across names of the block trade's net less the current trade's, `bp` the current trades'
  capital (a put's strike × 100; a call's shares at the entry close × 100), `rate` 0 (both bands
  hold the same capital), `financed` the difference in financed entry delta. **Reported:** each
  band's own trades per side under the same bars, and the HV band against the current one.
- **Window:** one run, every cycle from 2021 on, judged once as holdout (`RULE` splits `[]`, as
  items 123 and 124). The names are the skate universe's stocks as listed on the declaration day
  (options-tradable, leveraged and other funds out). There is no design part: the store's chains
  before 2021 are fetched no further, and the 14-day ones it holds are too few cycles to judge
  (clarified below). Fewer than 100 expiry cycles is no verdict for that side.
- **Pass-or-fail rule** (`RULE` in the script): per judged side, the kit's capital, tail and delta
  bars on the cycle rows, t bar 2, the tail a year at the sample's own rate over 10,000 resamples,
  seed 125; Holm at 0.05 across the two sides on each side's larger capital and delta p; a part
  where more than 10% of eligible pairs cannot be priced is no verdict for that side.
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor for the 14-day
  weekly is dropped under both bands, and counted.
- **Minimum detectable effect:** computed by the study from the read cycles' own spread
  (`core.robustness.planned_mde`) and reported beside the verdict under the results directory (a
  licensed figure, so not here). A no verdict then reads "no difference larger than" it.
- **Name split (B9):** not judged. The judged unit is the cycle summed across names; each side's
  difference by `name_half` is reported beside the verdict.
- **Robustness (B13), reported beside a pass and never used to re-choose:** the haircut neighbours,
  costs at 1.5 and 2 times, the drawdown range of the cycle rows. `max_size` does not apply: the
  difference is not a position.
- **Declared limits (B11):** daily closes only, so a gap through the strike inside a session is seen
  at the close; early assignment not modelled; a position open at a name's last bar settled at its
  last close; the holdout universe is today's skate list (hindsight, reported apart); the block band
  is our reading of an unpublished formula; the breach side was seen first (above); no design part,
  so a pass is one look, not a design pass confirmed.
- **Forward check:** there is no paper arm. A pass changes a read surface (below), and its forward
  check is declared in that change before it ships, on the skate screen's own settled record.
- **Data:** the 2021-on paths the store does not hold are fetched through the chain (`plan`, a 20-path sample and its smoke, the fetch, the study). The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass on a side:** `technicals skate`'s band for that side moves to the block band at a
    declared boundary, which moves the Skate tab and manage's wheel and PMCC checks; the forward
    check above ships with it.
  - **A fail or no verdict:** the current band stays, and the block band is recorded as no better
    for the 14-day weekly.

- **Clarified 2026-12-08, while building the replay, before any fetch or run**
  (`packages/backtest/scripts/skate_band_formula_item125.py`). Where the declaration was silent or
  the build found it could not be done as written:
  - **Report dates.** Dolt's `earnings_calendar` starts in 2020. The
    dates are Yahoo's (through yfinance, from late 2014) joined with Dolt's, read once by `plan`
    into the results folder; the study reads only that file. Item 25's reading of "unknown" stands.
    With the window from 2021, Dolt covers it; the join stays so a date one source misses is held.
  - **Splits** are read from the history store's adjustment factors (the bars `technicals skate`
    bands on): an entry whose factor changes before its expiry is not taken. The bands are figured
    on the split-adjusted bars and turned back into the session's own prices.
  - **The expiry** is the one Friday-cycle expiry 12 to 16 calendar days out (a holiday Friday's
    Thursday), the standard monthly included, fetched where the store does not hold it. An expiry the vendor answers empty is
    not listed: not entered, and the name waits until after it, so the schedule never reads a price.
  - **What is fetched** is each entry session's chain on its expiry alone; the settlement is the
    history store's close on the expiry session.
  - **A name-year below the store's quality floor** (`storequality.meets`, at least 60% two-sided and
    15 strikes, item 101's floor) is not entered. A year from 2021 on that the store had not read when
    `plan` ran is entered and fetched, then held to the same floor by the study on the chains it
    fetched for that name-year: one below it is dropped under both bands, not eligible, and named
    in the result.
  - **No design part (the owner's call, 2026-12-08).** The `plan` dry run, which reads no price,
    found the 2016-2019 part held too few expiry cycles for the 100 floor: a certain no verdict
    that would never read the holdout. The design part is dropped, as the suite's rule allows when
    there is too little pre-2020 data, and the study is judged once on every cycle from 2021. 2020
    was left out with it, on a wrong reading that the current subscription could not fetch it: the
    subscription fetches from 2020-01-01, and item 128 reads 2020. The window is set after a look at
    how many cycles exist, never at a price.
  - **Coverage:** an entry whose chain was never answered, or where the current or the block band's
    leg cannot be priced, is skipped for that side and counts against the 10% floor; an unlisted one
    is not eligible. The HV band's leg is priced where it can be and never drops or skips a pair.
  - **Costs at 1.5 times are reported, not gated** (the owner's call, 2026-12-08): the costs
    largely cancel in a difference of two trades on one name and day. The kit's bars on the
    difference at 1.5 and 2 times are shown beside the verdict and never change it.

```register-row
{
  "title": "The skate band's range: back-to-back blocks of true range against the rolling high-low, on the 14-day put and call",
  "legacy": false,
  "setup": "strike-selection",
  "side": "neutral",
  "structure": "short-put-and-covered-call",
  "window": "weekly",
  "measure": "per expiry cycle, the sum across names of a 14-day weekly short put (lower band) or covered call's short call (upper band) struck at the back-to-back true-range block band less the same trade struck at technicals skate's current band, both at a 0.75 haircut, held to expiry and settled at intrinsic, net after core's fees and the suite's slippage model, over the current trades' capital, against the difference in financed entry delta",
  "expected": "the block band's strikes keep more of their premium than the current band's, beyond the difference in their delta",
  "sample": "one run, every expiry cycle from 2021 judged once as holdout (no design part: the store's pre-2021 14-day chains are too few cycles), over today's skate universe; < 100 expiry cycles = no verdict; > 10% of eligible pairs unpriced = no verdict for that side",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per side on the cycle rows, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 125; Holm at 0.05 across the two sides; coverage max skipped share 0.10",
  "mechanism": "a range averaged over ten holding periods forgets a quiet fortnight more slowly than one averaged over ten sessions, so its strikes sit wider when the stock is about to move again, and option prices may not carry the difference",
  "card": {
    "purpose": "Find out whether the skate screen's band should be built from back-to-back blocks of true range instead of the rolling high-low.",
    "hypothesis": "Strikes at the block band give up less to breaches than they lose in premium, against the current band on the same names and days.",
    "hope": "On the 14-day put or call, the block band earns more after costs and beyond its delta, on the skate universe from 2021.",
    "if_pass": "The skate screen's band for the passing side moves to the block band at a declared boundary, which changes the Skate tab and manage's wheel and covered-call checks, with a forward check on the screen's settled record.",
    "if_fail": "The current band stays on the Skate tab and in manage, and the block band is recorded as no better for the 14-day weekly."
  },
  "rivals": [
    {
      "explanation": "distance, not formula: the block band may sit further out on average",
      "check": "both bands at a haircut fixed before the run, the difference judged against its financed delta difference; each band's mean distance reported"
    },
    {
      "explanation": "drift: a short put is long the stock and a covered call short its upside",
      "check": "the delta bar on the paired difference"
    },
    {
      "explanation": "a few market days decide it, since breaches cluster across names",
      "check": "the judged unit is the expiry cycle summed across names, never the single trade"
    },
    {
      "explanation": "a few names decide it",
      "check": "the per-name sign count reported beside the verdict"
    },
    {
      "explanation": "costs",
      "check": "1.5 and 2 times the costs reported beside the verdict"
    },
    {
      "explanation": "a chosen haircut",
      "check": "fixed at the band's own 0.75; 0.65 and 0.85 reported as neighbours, never judged"
    },
    {
      "explanation": "the breach rates were seen first",
      "check": "said in the declaration; the verdict reads option prices no look has read"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/skate_band_formula_item125.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skate_band_formula_item125_script.py"
  ],
  "results": []
}
```
