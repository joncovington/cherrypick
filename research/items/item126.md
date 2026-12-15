# 126. Skating at 14 days against the screener's own cycle, back to back from each expiry, on the put and the covered call

*Source: the user, 2026-12-08: "Our skate screener is using monthly expirations. Is skating with 14
DTE better?", then "spec out the retest of item 25, give it a new study". A retest of item 25 (no
verdict), written fresh. The owner's calls of the same day: held to expiry; earnings handled as the
screener handles them; each expiry on the screener's own haircut schedule; judged per calendar week;
both programs sold back to back from each expiry's close; and, on 2026-12-09, each open position
marked every Friday on a model rather than a fetched quote. First declared before any option price was read
for it, and changed once since (below).*

- **Question:** over the same names and weeks, does a skate program that sells a 14-day put (or a
  covered call's call) at each expiry's close earn more on its capital, after costs and beyond its
  delta, than the same program on the expiry the Skate tab picks: the standard monthly 45 to 60 days
  out, or the last expiry before a report?
- **Where the edge would live:** **premium per day held.** A two-week option loses value faster per day
  than a two-month one, so selling it 26 times a year can collect more than selling the monthly six or
  seven times. Against it: each sale pays its spread and fees again, a short option's gamma is highest
  near expiry, so a gap through the strike costs the 14-day seller more, and weekly strikes are thinner.
  The screener picks the monthly today, so a pass would change what it shows.
- **What was seen before declaring, said out loud:** item 25's result (no verdict on any arm), read
  on a different program: entries a few days after an expiry, a different earnings rule and haircut.
  Both of its windows (2022, and October 2025 to October 2026) lie inside this study's. A `plan` dry run for item 125 read that study's 14-day entry schedule (dates
  only, no price), which is why this one sells back to back from each expiry instead. This study's own
  `plan` dry run (its schedule, dates only, no price) and a placebo on that schedule with invented
  outcomes showed that counting each position only in its expiry week could not detect a plausible
  edge, so the judged unit was changed to the weekly mark (Arms) before any option price was read.
- **Look-alikes:** item 25, retested here (`hypotheses --similar`, 2026-12-08: no rejected look-alike);
  item 125 (the band's formula at 14 days, the same universe and years, judged on the same kind of
  chains); the 2026-10-18 skate wishlist study (the band's skate rate at each expiry).
- **Rival explanations, each with its check:**
  - *More delta, not more premium:* the 14-day band sits nearer the money in dollars. **Check:** the
    delta bar on the weekly difference, each position's entry delta financed on its own capital.
  - *Costs:* 26 sales a year pay more spread and fees. **Check:** every net is after `core.fees` and the
    suite's slippage model; the difference at 1.5 and 2 times the costs reported beside the verdict.
  - *A few weeks decide it:* gap weeks hit every name at once. **Check:** the unit is the calendar week
    summed across names, and the tail bar reads the weekly differences.
  - *Time in the market:* a program flat more often earns less. **Check:** each position's net is taken
    less the bill on its own capital over its own days, so idle cash counts as earning the bill for both;
    each program's days in the market reported.
  - *The haircut, not the expiry:* the screener uses 0.65 at 14 days and 0.75 beyond. **Check:** the
    14-day program at 0.75 (the screener's fixed band) reported beside the verdict, never judged.
  - *A few names:* **Check:** the per-name sign count of the difference reported beside the verdict.
- **The structure:** per name and side, one position at a time, each held to expiry and settled at the
  expiry close's intrinsic value with the settlement fee; the covered call is measured as the short call
  alone (the shares are the same under both programs).
  - **Entry:** at the close of an expiry session (a Friday, or the Thursday before a holiday Friday),
    the session the previous position settles on, so each program is always in the market except
    around reports. A half day is never an entry day. A name with no position enters at the first
    expiry session's close in the window. When a program has no expiry it may take that day (a report,
    a split in the span, a quality-floor year), it tries again at the next expiry session's close.
    The schedule is laid out by `plan` before any price is read, so a position whose chain is not
    listed, or whose leg cannot be priced, leaves that side flat until the expiry it would have had: an
    unlisted one is not eligible (counted by program and year), an unpriced one is skipped and counts
    against the coverage floor. A name-year where more than half of either program's positions are
    unlisted is a name whose expiries that program could not trade that year, and it is dropped from
    both programs, named in the result, so neither is judged on weeks the other could not hold.
  - **The 14-day program:** the expiry two weeks out (`technicals.skate.expiries`): 14 calendar days,
    or 15 from a Thursday before a holiday Friday. Each is on the screener's `by_expiry` band
    (`haircut_for`): 0.65 at up to 14 days, so the few 15-day entries take 0.75, as the screener would.
    An expiry on or after the name's next report is not taken (the screener's rule), so the program
    waits.
  - **The screener's cycle:** the expiry `technicals.skate.stage_one_expiry` picks from the expiries
    the screener lists that day: the standard monthly 45 to 60 days out (else 30 to 60), or, when a
    report falls on or before it, the furthest expiry before the report. Its band is the screener's
    `by_expiry` band at that expiry's days (0.75 past 14 days).
  - **The band and the strike:** `technicals.skate`'s own: the close ± the haircut × the 10-session
    average of the highest high less the lowest low over the sessions to expiry, on split-adjusted
    bars turned back into the session's prices; the strike is the first listed at or past the band
    (`snap`).
  - **Earnings and splits:** a stock whose next report date is unknown is not entered (the screener's
    rule); funds are exempt. A position whose span holds a split is not taken.
  - **The end:** an expiry past the history's last close is not sold, so both programs run to the same
    last close; a program whose pick would settle later sits flat, at zero, and neither settles a
    position past the other.
- **Costs:** the broker's fees from `core.fees`; the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid), a quarter reported as the stress, mid as context. A leg is
  sold when its entry quote is two-sided; one that is not is skipped (above). The weeks of the
  positions whose legs pass `core.legbars`' spread bar (10% of mid or a nickel) are reported beside the
  verdict with each program's share, never judged.
- **Changed 2026-12-09, on item 125's reading:** the first declaration did not sell a leg past
  `core.legbars`' spread bar, which was set from intraday readings while the store holds end-of-day
  quotes; item 125 changed the same bar the same day. The user chose to sell every two-sided leg, the
  costs charging its spread, and to report the bar's subset beside. This study's first run, on the
  bar, finished the same day; its result was not opened in deciding the change. Its recorded status
  word, not its figures, was seen afterwards, while checking how the rerun would be recorded. The
  rerun's result is the study's. Logged in the script's `REPLAY_CORRECTIONS`.
- **Arms:** **judged:** `put:14d-screener` and `call:14d-screener`, one row per calendar week from the
  first to the last in the window, a week with nothing open at zero: the sum across names of what the
  14-day program's open positions made that week, less the same sum for the screener's cycle; `rate`
  0, `financed` the same difference of each position's entry delta times its forward's change that
  week. **The weekly mark:** each open position is valued at each week's last close by Black-76 at its
  own entry implied volatility (the chain's, off the entry mid), on the history store's close scaled
  by the entry's forward-to-close ratio; its week's piece is the fall in that value, less the bill on
  its capital for the week's days. The entry week also takes its opening fee and slippage, and the
  expiry week settles it at intrinsic on the expiry close with the settlement fee. A position's pieces
  add up exactly to its net less the bill over its days, and its delta pieces to its entry delta times
  the forward's change over its life, so the model sets only when, inside a position, a gain or loss
  is counted. Capital is a put's strike × 100 and a call's shares at the entry close × 100.
  **Reported:** each program's own weekly rows per side under the same bars.
- **Window:** one run, every week from 2021 on, judged once as holdout (`RULE` splits `[]`, as items
  123 to 125). The names are the skate universe's stocks as listed on the day `plan` runs
  (options-tradable, leveraged and other funds out), saved in its plan file: hindsight, said. The store's chains before 2021
  cannot be fetched, so there is no design part. Fewer than 100 weeks is no verdict for that side.
- **Pass-or-fail rule** (`RULE` in the script): per judged side, the kit's capital, tail and delta bars
  on the weekly rows, t bar 2, the tail a year at the sample's own rate over 10,000 resamples, seed 126;
  Holm at 0.05 across the two sides on each side's larger capital and delta p; more than 10% of
  eligible entries unpriced, both programs pooled, is no verdict for that side (each program's own
  skip share reported beside it). There is no design part, so there are no time-halves to pass in;
  each year is reported beside the verdict (`long_run`).
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor (60% two-sided, 15
  strikes a chain) is not entered by either program; a year the store had not read when `plan` ran is
  held to the same floor on the chains the study fetched for it, and one below is dropped from both,
  named in the result. A name-year mostly unlisted for either program is dropped from both (above).
- **Minimum detectable effect:** computed by the study from the read weeks' own spread
  (`core.robustness.planned_mde`) and reported beside the verdict under the results directory (a
  licensed figure, so not here). A no verdict then reads "no difference larger than" it.
- **Name split (B9):** not judged: the unit is the week summed across names. Each side's difference by
  `name_half` is reported beside the verdict.
- **Robustness (B13), reported beside the verdict and never used to re-choose:** the 14-day program at
  0.75, costs at 1.5 and 2 times, the quarter-spread fill, the screener's cycle's days-to-expiry mix,
  each program's days in the market, each year's worst drawdown of the weekly rows (`long_run`).
  `max_size` does not apply: the difference is not a position.
- **Declared limits (B11):** daily closes only, so a gap through the strike inside a session is seen at
  the close; early assignment not modelled; the universe is today's skate list (hindsight); the
  report dates are Yahoo's joined with Dolt's, read once by `plan`; the weekly mark is a model at a
  fixed volatility, not a quote, so a week's piece misses the change in the option's own volatility
  (it is made up by the week the position settles), and neighbouring weeks' differences are not
  independent, which the tail bar's block bootstrap reads and the t does not; no design part, so a
  pass is one look.
- **Forward check:** none at declaration. A pass changes a read surface (below), and its forward check
  is declared in that change before it ships, on the skate screen's own settled record.
- **Data:** the entry session's chain on each position's expiry, fetched through the chain (`plan`, a
  20-path sample and its smoke, the fetch, the study); the settlement from the history store's close.
  Neither program shares item 125's entry sessions, so nothing is reused from its fetch. The register,
  the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass on a side:** the Skate tab's default expiry for that side moves to the 14-day weekly at a
    declared boundary, with its forward check, which changes the tab's first-stage pick and what
    manage's wheel view reads from it.
  - **A fail or no verdict:** the screener keeps the monthly cycle, and its best-expiry ranking keeps
    saying the shorter expiry is not a tested edge.

```register-row
{
  "title": "Skating at 14 days against the screener's own cycle, back to back from each expiry, on the put and the covered call",
  "legacy": false,
  "setup": "skate-expiry",
  "side": "neutral",
  "structure": "short-put-and-covered-call",
  "window": "weekly",
  "measure": "per calendar week, the sum across names of what a skate program selling the 14-day put (or the covered call's call) at each expiry's close made that week, each open position marked at the week's last close by Black-76 at its entry implied vol and settled at expiry, net of core's fees and the suite's slippage model less the bill on its own capital, less the same for the program on the expiry the Skate tab picks (the 45-60 day monthly, or the last expiry before a report), both on the screener's by_expiry band, against the difference in financed entry delta",
  "expected": "the 14-day program collects more premium per day held than the monthly cycle loses to it in breaches and costs, beyond its delta",
  "sample": "one run, every week from 2021 judged once as holdout (no design part: chains before 2021 cannot be fetched), over today's skate universe; < 100 weeks = no verdict; > 10% of eligible entries unpriced = no verdict for that side",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per side on the weekly rows, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 126; Holm at 0.05 across the two sides; coverage max skipped share 0.10",
  "mechanism": "a two-week option loses value faster per day than a two-month one, so selling it back to back may collect more premium for the same capital than the monthly, if breaches, gamma and repeated costs do not take it back",
  "card": {
    "purpose": "Find out whether the skate screen should default to the 14-day expiry instead of the monthly cycle it picks today.",
    "hypothesis": "Selling the skate put or covered call at 14 days, back to back, earns more on its capital after costs and beyond its delta than the screener's monthly cycle on the same names and weeks.",
    "hope": "The 14-day program beats the screener's cycle on at least one side, every week from 2021, net of costs and delta.",
    "if_pass": "The Skate tab's default expiry for the passing side moves to the 14-day weekly at a declared boundary, with a forward check on the screen's settled record, which changes the tab's first pick and manage's wheel view.",
    "if_fail": "The screener keeps its monthly cycle, and its best-expiry ranking keeps saying the shorter expiry is not a tested edge."
  },
  "rivals": [
    {"explanation": "more delta, not more premium: the 14-day band sits nearer the money", "check": "the delta bar on the weekly difference, each position's entry delta financed on its own capital"},
    {"explanation": "costs: 26 sales a year pay more spread and fees", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"},
    {"explanation": "a few gap weeks decide it", "check": "the unit is the calendar week summed across names; the tail bar reads the weekly differences"},
    {"explanation": "time in the market", "check": "each position's net less the bill on its own capital over its own days; days in the market reported"},
    {"explanation": "the haircut, not the expiry", "check": "the 14-day program at 0.75 reported beside the verdict, never judged"},
    {"explanation": "a few names decide it", "check": "the per-name sign count reported beside the verdict"},
    {"explanation": "item 25's result was seen first", "check": "said in the declaration; this program, its earnings rule and its unit differ, and the verdict reads option prices no study has read"}
  ],
  "scripts": [
    "packages/backtest/scripts/skate_expiry_retest_item126.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skate_expiry_retest_item126_script.py"
  ],
  "results": []
}
```
