# 128. The 14-day skate call at the screener's fixed haircut, against the 0.65 it takes today and against the screener's cycle

*Source: the user, 2026-12-09: "spec out a study of the call's fixed haircut", after reading item 126.
The owner's calls of the same day: the call side judged on two differences with Holm across them;
judged on weeks the skate studies have not read, 2020 and the weeks after this declaration, pooled
into one part and judged once it holds 100 weeks (2020 alone was the first choice, and the tail bar's
floor ruled it out, below). Declared before any option price is read for it.*

- **Question:** does a 14-day skate covered call struck at the screener's fixed haircut, 0.75 of the
  band's range, earn more on its capital, after costs and beyond its delta, than the same call struck
  at the 0.65 the screener's `by_expiry` schedule takes at 14 days; and than the screener's own
  cycle?
- **Where the edge would live:** **strike placement on a short-dated call.** At 14 days the
  screener moves the call's strike nearer the money, which collects more premium and gives up more of
  the stock's rise. If short-dated calls are priced for less drift than stocks carry, the farther
  strike keeps more of the rise than it gives up in premium. Against it: the nearer strike's extra
  credit is certain and the rise it gives up is not, and one week's rally decides little.
- **What was seen before declaring, said out loud:** item 126 reported the 14-day program at the
  fixed haircut beside its verdict, on the call and the put, over its weeks from 2021 on, and that
  table was read, so none of those weeks is judged here. Item 125's and
  item 126's results (fail) were read. A `plan` dry run for this study (its 2020 schedule, dates and
  history closes only, no option price) counted its weeks and the share of weeks one program held
  alone. That count showed the 2020 window under the tail bar's floor (`killcriteria`'s 100 trades),
  which is why 2020 is pooled with the forward weeks rather than judged first.
- **Look-alikes:** item 126 (whose programs this study trades); item 125 (the band's formula on the same programs' 14-day legs); item 25 (no
  verdict). `hypotheses --similar`, 2026-12-09: no rejected look-alike.
- **Rival explanations, each with its check:**
  - *More delta, not a better strike:* the nearer strike is shorter delta. **Check:** the delta bar
    on each weekly difference, each leg's entry delta financed on its own capital.
  - *Costs:* the nearer strike's wider credit pays a wider spread. **Check:** every net after
    `core.fees` and the slippage model; 1.5 and 2 times the costs, and the quarter-spread fill,
    reported beside the verdict.
  - *One window decides it:* 2020 holds a crash and a rally. **Check:** each window's difference
    reported alone beside the verdict; the tail bar reads the pooled weeks.
  - *A few names:* **Check:** the per-name sign count of each difference reported beside.
  - *The same strike under both haircuts:* where the strikes snap to one listing the difference is
    zero. **Check:** the share of 14-day positions on one strike reported beside.
  - *Item 126's table was seen:* **Check:** said here; no week it read is judged, and the haircuts,
    programs and costs are its own, unchanged.
- **The structure:** item 126's two programs, loaded from its script (`skate_expiry_retest_item126.py`,
  as items 101 to 116 load the studies they extend) so both studies trade one definition and a
  correction to item 126's replay marks this result stale too: per name, at each expiry session's close, the 14-day program
  sells the expiry two weeks out and the screener's cycle sells the expiry
  `technicals.skate.stage_one_expiry` picks, one position at a time, back to back, held to expiry
  and settled at the expiry close's intrinsic value with the settlement fee, earnings and splits as
  the screener handles them. The covered call is measured as the short call alone.
  - **The 14-day leg at two haircuts:** each 14-day position is struck at the band's close plus 0.75
    and plus 0.65 of the range (`technicals.skate`'s band and `snap`), on the same chain; a position
    whose leg cannot be priced at either haircut is skipped on both differences. The few 15-day
    entries take 0.65 too, so the difference is the haircut alone.
  - **The screener's cycle:** its own `by_expiry` haircut at its expiry's days, as item 126.
  - **The put** is priced the same way and reported, never judged.
- **Costs:** the broker's fees from `core.fees`; the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid), a quarter reported as the stress, mid as context. A leg is
  sold when its entry quote is two-sided; one that is not is skipped. The weeks of the positions
  whose legs pass `core.legbars`' spread bar are reported beside, with their share.
- **Arms:** **judged:** `call:0.75-0.65` (the 14-day positions at 0.75 less the same positions at
  0.65) and `call:0.75-screener` (the 14-day positions at 0.75 less the screener's cycle), one row per
  judged week: the sum across names of what each position made that week, each open position marked
  at the week's last close by Black-76 at its entry implied volatility and settled at expiry (item
  126's `weekly_path`), each piece less the bill on its capital for the week's days; `rate` 0,
  `financed` the same difference of each position's entry delta times its forward's change that
  week. A quiet week is a row at zero. **Reported:** each program's own weekly rows per side, and
  the put side's two differences, under the same bars.
- **Window:** two windows of weeks, judged as one part (`RULE` splits `[]`): every week of 2020
  (entries from 2020-01-01, their settlements read from the history store's closes into 2021, no 2021
  chain read), and every week from 2026-12-11 on. Each window's judged weeks end 63 days (the longest
  expiry the screener lists) before its last close, so every position open in a judged week has
  settled and both programs are seen whole; a position's pieces outside the judged weeks are not
  counted. The weeks from 2021 to 2026-12-10 are not read. The study is read again each week
  (`REREAD_DAYS` 7) while its result is no verdict, and fewer than 100 weeks is no verdict, so the
  verdict comes once the forward weeks bring the total to 100. The names are the skate universe's
  stocks on the day `plan` first runs (hindsight), and that run's report dates stand for every later
  read before 2026-12-01; each later read adds only report dates from then on (`frozen`), so 2020
  replays as the first read laid it out.
- **Pass-or-fail rule** (`RULE` in the script): per judged arm, the kit's capital, tail and delta
  bars on the weekly rows, t bar 2, the tail a year at the sample's own rate over 10,000 resamples,
  seed 128; Holm at 0.05 across the two arms on each arm's larger capital and delta p; more than 10%
  of an arm's eligible entries unpriced is no verdict for it. One part, so there are no time-halves;
  each year is reported beside (`long_run`).
- **Coverage floor:** a name-year whose chains miss `storequality.meets`' floor (60% two-sided, 15
  strikes a chain) is not entered; a year the store had not read when `plan` ran is held to the same
  floor on the chains the study fetched for it. A name-year where more than half of either program's
  positions are unlisted is dropped from both programs and named, as in item 126.
- **Minimum detectable effect:** computed from the read weeks' own spread
  (`core.robustness.planned_mde`) and reported beside the verdict under the results directory (a
  licensed figure, so not here). A no verdict then reads "no difference larger than" it.
- **Name split (B9):** not judged: the unit is the week summed across names. The per-name sign count
  is reported beside.
- **Robustness (B13), reported beside the verdict and never used to re-choose:** the haircut's
  neighbor is the judged `0.75-0.65` arm itself, the only other haircut the screener uses; costs at
  1.5 and 2 times, the quarter-spread fill, each window alone, the spread-bar subset, the same-strike share,
  each program's own rows, each year's worst drawdown (`long_run`). `max_size` does not apply: the
  difference is not a position.
- **Declared limits (B11):** daily closes only; early assignment not modelled; the weekly mark is a
  model at a fixed volatility, so a week's piece misses the change in the option's own volatility (it
  is made up by the week the position settles), and neighboring weeks are not independent, which the
  tail bar's block bootstrap reads and the t does not; no position is open at a window's last close,
  since each window's judged weeks end 63 days before it and an expiry past it is not sold; a
  chain the store answers empty is not eligible, counted by program and year in the result; the universe is the first plan's skate list
  (hindsight); the report dates are Yahoo's joined with Dolt's; 2020 and the forward weeks are pooled,
  so the verdict cannot say which window carries it beyond what each window's reported rows show.
- **Forward check:** none at declaration. A pass changes a read surface (below), and its forward check
  is declared in that change before it ships, on the skate screen's own settled record.
- **Data:** the entry session's chain on each position's expiry, fetched through the chain (`plan`, a
  20-path sample and its smoke, the fetch, the study), again on each weekly read for the new weeks;
  the settlements and marks from the history store's closes. The register, the Result and every
  result file stay under the home's data directory.
- **Decides:**
  - **A pass on `call:0.75-0.65`:** the screener's `by_expiry` haircut for a call at 14 days or less
    moves to the fixed 0.75 at a declared boundary, with its forward check.
  - **A pass on `call:0.75-screener`:** the Skate tab offers the 14-day call at 0.75 beside its
    monthly pick, at a declared boundary, with its forward check.
  - **A fail or no verdict:** the screener keeps its haircut schedule and its monthly cycle.

```register-row
{
  "title": "The 14-day skate call at the screener's fixed haircut, against the 0.65 it takes today and against the screener's cycle",
  "legacy": false,
  "setup": "skate-haircut",
  "side": "neutral",
  "structure": "covered-call",
  "window": "weekly",
  "measure": "per judged week, the sum across names of what a 14-day skate covered call at 0.75 of the band's range made that week, each open position marked at the week's last close by Black-76 at its entry implied vol and settled at expiry, net of core's fees and the suite's slippage model less the bill on its own capital, less the same positions at 0.65, and less the screener's own cycle, against the difference in financed entry delta",
  "expected": "the farther 14-day strike keeps more of the stock's rise than it gives up in premium, beyond its delta",
  "sample": "2020's weeks and the weeks from 2026-12-11, pooled into one part and read weekly; < 100 weeks = no verdict; > 10% of an arm's eligible entries unpriced = no verdict for it",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars per arm on the weekly rows, t bar 2, tail a year at the sample's rate, 10,000 resamples, seed 128; Holm at 0.05 across the two call arms; coverage max skipped share 0.10",
  "mechanism": "a short-dated call struck nearer the money collects more premium but caps more of the stock's drift; if two-week calls are priced for less drift than stocks carry, the farther strike earns more on the same shares",
  "card": {
    "purpose": "Find out whether the skate screen's 14-day call should be struck at its fixed haircut rather than the nearer one it uses at short expiries, and whether that call beats the monthly cycle.",
    "hypothesis": "A 14-day covered call at the fixed haircut earns more on its capital after costs and beyond its delta than the same call at the nearer haircut, and than the screener's monthly cycle.",
    "hope": "The farther 14-day call beats the nearer one after costs and beyond its delta, on the call side.",
    "if_pass": "The screener's short-expiry call haircut moves to the fixed one, or the Skate tab offers the 14-day call beside its monthly pick, at a declared boundary with a forward check.",
    "if_fail": "The screener keeps its haircut schedule and its monthly cycle."
  },
  "rivals": [
    {"explanation": "more delta, not a better strike", "check": "the delta bar on each weekly difference, each leg's entry delta financed on its own capital"},
    {"explanation": "costs: the nearer strike pays a wider spread", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs and the quarter fill reported"},
    {"explanation": "one window decides it", "check": "each window's difference reported alone; the tail bar reads the pooled weeks"},
    {"explanation": "a few names decide it", "check": "the per-name sign count reported beside the verdict"},
    {"explanation": "the same strike under both haircuts", "check": "the same-strike share reported beside the verdict"},
    {"explanation": "item 126's reported table was seen first", "check": "said in the declaration; no week it read is judged here"}
  ],
  "scripts": [
    "packages/backtest/scripts/skate_call_haircut_item128.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skate_call_haircut_item128_script.py"
  ],
  "results": []
}
```
