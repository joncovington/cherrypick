# Edge hypotheses: the research items and what they found

Each research item's declaration lives in its own file under [items/](items/), written and merged
before any data is read for it. This page holds the rule every item follows, the declaration template,
what the items have found so far, and one heading per item linking to its declaration. Each item's
status, outcome and Result paragraph are kept on the machine that ran it (`data/research/` under the
home), and the console's Research board shows them; nothing derived from licensed data is written here.

The items began with a review of twenty public options-trading interviews (credited in
[strategy-sources.md](../docs/strategy-sources.md)) and asks one question of each idea before anything
else: **where does the edge live?**

## The rule this plan follows

A strategy makes money only if something in it survives fair pricing at mid, costs and slippage. That
leaves four places an edge can live:

1. **A risk premium**: variance, skew, term structure. Implied volatility is priced above realised
   on average, and the seller is paid for carrying that risk.
2. **A selection or timing signal**: which names, which days, which minutes. A signal earns only if
   it separates outcomes beyond what the option prices already say.
3. **An execution advantage**: fills, fees, settlement.
4. **A structural or flow effect**: dealer hedging, post-earnings drift, index rebalancing.

Almost everything else in the material reviewed was one of three things that are not edges:

- **Payoff shaping.** Stops, rolls, scaling out, adding wings, "transforming" a position into a
  risk-free one. These move risk between the middle and the tails of the distribution. They change
  the win rate, not the expectancy, unless they exploit something in the list above.
- **Accounting.** Spending profit already booked as a floor. Flies' honesty rules call this an
  `outright` structure: it spends a floor rather than manufacturing one.
- **A sample that paid.** Three months, or one year, in a rising market.

The suite's own negative results all trace to an edge nobody could name. The bwb control
(−$9.1k over two modelled years, no arm profitable from 2011), the navigator spread (−4.3% return on
risk) and the expected-move fly (fair at mid, ~18% costs) all fit that pattern. So every test below is
built to test the **edge claim on its own**, before any management rule is layered on. Management is
treated as variance and tail shaping unless a test shows otherwise.

## Declaration template

Every declaration carries these lines, written before any look. Declarations already written are not
re-judged. The arithmetic is `cherrypick.core.robustness`
(`docs/trading-book-review-plan.md (tag archive/docs-2026-11)` B12, B13, B9).

- **An observation** is declared like any study, from `tools/study_new.py itemN <name> --observation`:
  a study that sets a structure beside judged ones (a replay of their arms over sessions they did not
  run, or a structure no study judged) and is never judged itself. The declaration says what it replays
  and why; its script's `RULE` holds the reading bars it is read on (the studies' own, no split) and its
  `OBSERVATION` names each arm it replays and, in one line of words, the sessions another study already
  judged or replayed. The queue records it with the status `observation`, never a verdict, and Compare
  → `studies` reads every figure of it as a reading. One that replays any study past that study's design
  part, its holdout seen or not, is withheld from the comparison and from its own report.
- **Its own file:** `research/items/itemN.md`, headed `# N. <title>`, and a matching `### N. <title>`
  heading in this page's item list linking to it, in the same PR (`cherrypick hypotheses` fails when
  the two disagree).
- **A register row**, declared in the item's file as one fenced `register-row` block (a JSON object;
  `tools/study_new.py` prints one with the study's script and test filled in): the four parts, the
  mechanism, the rival explanations each with the check that rules it out, the tags, `scripts` and
  `tests`, and any `retest` recipe. The file's number is its `id`, `itemN` its `study`, its heading
  its `pointer` (`research/items/itemN.md#<anchor>`), and its status `declared`; a block never carries `status`, `outcome` or anything else
  the machine records. The register on the machine that runs the studies
  (`data/research/hypotheses.json` under the home, B7) imports the row the first time it is read, and
  never changes a row it already holds; `research/hypotheses.json` in the repo is refused by CI and the
  pre-commit hook. Run `cherrypick hypotheses --similar '{"setup": ..., "structure": ...}'` first; a
  rejected look-alike is named in the declaration, so a retest is said out loud. `cherrypick hypotheses`
  fails on a malformed row or block. Take the item number from its `next_id` (the register, this page's
  headings and the item files, here and on `origin/main` as last fetched), after a `git fetch`, and put `id` and
  `study` in the `--similar` proposal: it fails when either is taken. The row's `scripts` and `tests`
  (repo paths that exist), with the pointer, the queue rows keyed by `study` and `results`, make the
  study chain the console shows step by step. When the result lands, the research queue records it in
  the register: the row's status changes, `results` names the files as `{home}/...` paths, `outcome`
  says the decision in words, and the Result paragraph is written to `data/research/results/itemNN.md`.
- **Windows, one run:** the study replays its whole window once. By default that one read is the
  verdict: `RULE` has `splits: []` and no `holdout_min_n`, and a fail cannot be re-tuned against
  the same sessions. Cuts not named are reported, never judged: each arm's
  trades by VIX band and its tail beside SPY's ride with every result, and a good band is a lead for a
  new declared item. Declarations already written keep
  their own windows.
  - **A split, when the owner asks for one:** the declaration names the split dates its verdict
    reads (one design/holdout date, or several folds), each trade counted in the part holding its
    entry session, and the holdout part counts only after a design pass. The date is `2020-01-01`:
    design from 2000-01-01 or the data's first session, holdout from 2020-01-01 to the latest
    session. Data that starts in 2020 or later has no design part, so it takes no split.
- **The three bars** (`cherrypick.backtest.study.checks`), each with its declared t bar, sample
  floor, trades per year, resamples and seed: capital (net less the bill on the buying power held),
  tail (the 99th-percentile one-year drawdown under two years of mean net, written in `RULE` as
  `tail.max_ratio` 2.0, from item 147 on by the owner's call of 2026-12-14; the register row's `rule`
  words say it), and delta for a structure
  with net delta (net less the financed delta on the same capital). A pass needs every applicable
  bar. Holding the same delta in shares is not a rival; the same-capital rivals the user would pick
  are reported beside the verdict. Declarations already written keep their own rules, and one
  re-read under these bars is a new item, said out loud as a retest.
- **The rule and the chain as data, in the study's script** (from item 78): a `RULE` literal holding
  the bars' parameters and the split dates, evaluated by `cherrypick.backtest.study.rule` over one
  run (its verdict block is what the queue and the register read), and a `CHAIN` literal of the
  queue steps, queued with `run.py queue-chain`. Both land with the declaration, before any run;
  `cherrypick hypotheses` lists a row from item 78 whose script has no `RULE`.
- **A coverage floor** when the study reads a chain store: the two-sided share and strikes a chain it needs per symbol and year, checked against the store's quality report (`storequality.meets`) before any verdict; a year below the floor is no verdict, said so.
- **A pass declares its forward check** before its paper arm trades: a `forward` block in the register row (module, arm, measure, start, minimum observations, the reference in the local result, kill and drift bars; one block per judged arm), read by `run.py forward-checks`. A study with no reference in paper's units, or whose licensed reference is purged before paper reaches its minimum, declares `reference: null` and is judged on paper alone. A paper arm that runs beside its base arm, where closed trades alone would read only the survivors, may declare `paired_marked` with that `base`: the change in the two arms' marked values over their open books, counted where the books differ.
- **A result file the board can read:** a top-level `verdict` (one word, or one per arm, or per arm
  as `{"verdict": ...}`), its `window`, and the `run_id` when the study ran through the runner.
- **Declared limits** (B11): how a position open at a name's last bar is settled (the last close; no
  deal or recovery price), how many trades empty chains removed, and whether any input reflects
  only today's state (the tradable list is hindsight; report it apart).
- **Pass test**, as before: the statistic, the bar, and both time-halves.
- **Minimum detectable effect** (B12): the smallest edge the planned sample detects at the pass bar,
  from the spread of comparable past results (`planned_mde`). A no-verdict result then reads "no
  edge larger than X". **Paired by default**: a rule change is compared on the same trades, and an
  unpaired comparison says why.
- **Name split** (B9), where the sample is large enough: the universe is split by `name_half` (a
  fixed hash of the symbol), and a pass must hold in both name-halves as well as both time-halves.
  The declaration says whether the split applies; a small universe says why it does not.
- **Robustness report** (B13), reported beside a pass and never used to re-choose the setting:
  - the declared parameter's neighbours (for example ±10-25%), flagged a plateau or a lone peak
    (`neighbourhood`);
  - the result at 1.5× and 2× costs, with the declared stress the pass must survive, 1.5× by default
    (`cost_stress`);
  - the bootstrap of its own trades' drawdown and losing streak (`drawdown_range`), the frozen B1
    thresholds if it goes live;
  - the largest size whose 99th-percentile drawdown stays inside a declared share of the account
    (`max_size`).
- **The verdict fill for SPX and XSP studies** (from 2026-11-07, for declarations written after it).
  - The verdict fill is the suite's slippage model: `fees.slippage_dollars`, an eighth of each leg's
    bid-ask from mid, capped at its share of the mid.
  - Halfway from mid to the natural fill (the "working" price items 22 and 58-61 used) is reported
    beside it as the stress, and mid as context.
  - Why: MEIC's live fills land closer to mid than either. As of 2026-11-07, 9 priced live entries
    filled about 0.3% of the wing width from the mid credit at submit (`python -m cherrypick.cli
    execution`), about $2 to $3 a condor. An eighth of each leg's spread is several times that on SPX
    at midday.
  - Declarations already written keep their declared fill; re-scoring them at another fill would be
    choosing a fill after seeing results.
  - The modules' own default (`DEFAULT_COSTS["slippage_frac_of_spread"]`) is not changed here. That is
    measurement-affecting for every paper module, so it is proposed at a declared boundary once MEIC
    live has 30 priced fills, with the per-structure fill measured from those fills.
  - The boundary sets one symbol, not the suite: core looks a fraction up per symbol
    (`fees.slippage_frac`), most specific first. The order is the caller's per-symbol entry, the
    caller's flat fraction, then the suite's per-symbol entry
    (`DEFAULT_COSTS["slippage_frac_of_spread_by_symbol"]`, empty today), then the suite's flat 0.125.
    A caller's flat fraction outranks the suite's per-symbol entry, so a study's stress keeps its
    value. It also means a module config that pins the flat 0.125 (MEIC's and earnings' examples do)
    has to drop that pin at the same boundary, or it will never see the SPX entry.
- **Every arm writes a scorecard** (from 2026-11-07). Each arm's block in the result file carries
  `scorecard`: `cherrypick.backtest.scorecard.scorecard(series, trades)` over the arm's own sessions
  (`[{session, net, trades}]`, a session with no entry at zero) and, where the script keeps them, its
  trades. That is the stats table (total P/L, max drawdown, return on drawdown, high and low P/L,
  profit factor, Sharpe and Sortino) and the insights (costs, wide spreads, drawdown lengths). Run
  cards build the same block, and the study's Report tab prints it. It is for reading: the declared
  test still decides the verdict.

## What the items have found

Verdicts only, by theme; each item's file and the register hold the detail.

**MEIC's live rule.** The live condor's levers have mostly been tested and closed: its short delta
(23), its entry slot (24), its stop (48, and on XSP 72), entry gates (41, 44, 82, 111, 114), Fed days
(33), a second symbol (68) and a call side dropped on a stressed VIX curve (51) all failed or found no
verdict. Wider wings passed alone (43) but not with live's gates on (50, 56), and more condors in the
14:00 window passed provisionally (73) but failed once charged the bill on their buying power and
judged on their tail (84). The pattern is a rule that earns before the bill and fails the tail bar.

**Short premium.** The one premium cell that passed is the equity-index 10-delta put at seven days
(46), confirmed on unread expiries (57) and now run forward in paper (69, 112, 121); charged its buying
power and judged on its tail it fails (77, 78). Same-day put spreads (122 to 124), IV-rank and
realised-under-implied filters (92, 127), mean-reversion timing (18, 94) and the overnight and weekend
sells (22, 110) all failed. Every earnings-premium structure failed or found no verdict: strangles,
flies, condors, diagonals and calendars across a report (31, 47, 52, 66, 67, 86, 87, 99, 108, 131 to
133).

**Time spreads and the volatility curve.** Calendars and double calendars failed as the modules ran
them (38), as a published rule (91), around reports (86, 87, 99) and as a front/back ratio signal (54);
the TQQQ and SOXL diagonal found no verdict (103). The contango rules failed at real prices (37, 39).
Item 137 tests a long-vega hedge on MEIC instead of a time spread on its own.

**The share ladder.** The dip-buying ladder itself has no tested edge (26, 129, 135), but its decay
exit passed (27) and became the module's default, and paper's overnight hours passed provisionally
(96). Option versions of the ladder trail the shares (29, 76, 102), and the skate put and wheel failed
or found no verdict in every form tried (25, 101, 125, 126, 134, 136).

**Signals.** GEX walls (12, 30), options flow (32, 34), positioning (105, 106), Market Profile entries
(80, 93), gap fills (100) and published indicator rules (83, 88 to 90, 97, 130) failed. Two reads
passed: a wide first hour forecasts a wider rest of the session (81), and a third-party portfolio's
10:30 long put and 13:45 condor passed over its whole history (75), the long put on the three bars too
(85, provisional). Collars and leverage structures did not beat their rivals (55, 71, 74, 115, 116).

## Data

The stores a study may read, and how far each reaches, are listed in the console's Backtest → Data tab
and declared in `packages/backtest/src/cherrypick/backtest/stores.py` (`STORES`, with `REFRESHED` the
ones a new study reads). Anything derived from the vendor's data is licensed: results stay under
`~/.cherrypick` and never enter this repo, a PR or an artifact.

## Not worth revisiting

Each of these came up again in the review and is already answered:

| Idea | Why not | Evidence |
|---|---|---|
| Debit-first fly building (videos 4, 8) | Payoff shaping that pays fees on extra legs | Flies debit-first arms: −$35 gross against $1,979 of fees |
| A cheap single long as a hedge | Paid twice, recovered little | Flies hedge overlay: +$803 → −$4,813 |
| Roll-for-a-credit, never close (video 17) | Wins most weeks, keeps the tail | pmcc roll policy lost to holding on 5 of 6 symbols; a 25-delta SPY spread never collects ⅓ of the width |
| "Risk-free" transforms (videos 4, 13) | Accounting: spends booked profit as the floor | Flies' `outright` honesty rule |
| Pin flies with 1,000%+ average wins (video 5) | Implausible expectancy; fair at mid otherwise | Expected-move fly study |

## Process

- **No module changes come out of this plan directly.** Each test is read-only. It reuses an existing
  replay where one fits, and writes its results under `~/.cherrypick`.
- **Declare the pass test before running,** in the item's file, merged before any data is read.
- **A positive result becomes a proposal, not an arm.** It names the edge, the evidence and the
  boundary it would land on. Window, stop or entry changes in a running module are
  measurement-affecting and batch to a declared boundary.
- **Record every result, negative or not.** A clean negative closes the question for the next review.

## The items

One heading per item, its number and title as declared; its declaration is the linked
file. The early items' provisional looks and pass tests are in
[items/early-pass-tests.md](items/early-pass-tests.md).

### 1. Post-earnings drift through a put credit spread

[Declaration](items/item1.md)

### 2. Afternoon entries for MEIC

[Declaration](items/item2.md)

### 3. The mid-morning ATM iron fly

[Declaration](items/item3.md)

### 4. An intraday direction signal: trend (MEtF) against reversion (the expected-move fade)

[Declaration](items/item4.md)

### 5. The dynamic PMCC short delta

[Declaration](items/item5.md)

### 6. A down-day entry filter for the put BWB

[Declaration](items/item6.md)

### 7. MEIC stop mechanics: a tighter stop on the surviving side; stops on the short leg only

[Declaration](items/item7.md)

### 8. A trader's daily SPX 0DTE routine

[Declaration](items/item8.md)

### 9. The 1:45 PM sandwich

[Declaration](items/item9.md)

### 10. The flatfly: an iron fly pinned to the prior close

[Declaration](items/item10.md)

### 11. The overnight gamma scalper (1DTE)

[Declaration](items/item11.md)

### 12. GEX levels, revisited with history

[Declaration](items/item12.md)

### 13. A screener for credit structures the model calls positive-expectancy

[Declaration](items/item13.md)

### 14. Selecting credit spreads: which names, which side

[Declaration](items/item14.md)

### 15. Which strike and exit for a bullish put spread on `mr-300m`

[Declaration](items/item15.md)

### 16. Put credit spreads on liquid metals and bitcoin funds

[Declaration](items/item16.md)

### 17. Our own credit-spread list: setup, side and width, per symbol

[Declaration](items/item17.md)

### 18. Mean-reversion put spreads, tested once on the holdout

[Declaration](items/item18.md)

### 19. The Time Warp: two out-of-the-money SPX flies bought at the close, sold the next morning

[Declaration](items/item19.md)

### 20. The Convex Stack: one with-trend SPX fly bought twice a week at about 5 DTE

[Declaration](items/item20.md)

### 21. Legged SPX flies with a resting entry limit, with and without the range-high refusal

[Declaration](items/item21.md)

### 22. The overnight condor: a 1DTE SPX iron condor sold at the close, bought back the next morning

[Declaration](items/item22.md)

### 23. The short delta of MEIC's live rule: 12, 20, 25 and 30 against 16

[Declaration](items/item23.md)

### 24. The entry slot of MEIC's live rule: 12:00 to 13:30 against 14:00

[Declaration](items/item24.md)

### 25. The skate put's expiry and management: 14 days against the monthly, held, halved or rolled

[Declaration](items/item25.md)

### 26. A dip-buying share ladder on leveraged funds: buy 7% under the previous close, sell each lot 4% up

[Declaration](items/item26.md)

### 27. Getting the share ladder out of multi-year holds: averaging down, a decaying target, a time stop, a trend check, a confirmation

[Declaration](items/item27.md)

### 28. The share ladder before 2011 and on single stocks: daily-reset funds rebuilt from their 1x history

[Declaration](items/item28.md)

### 29. The share ladder in options: a call debit spread, a put credit spread or a ZEBRA in place of the share lot

[Declaration](items/item29.md)

### 30. GEX walls on the monthly expiry: does price stop short of them over the next two weeks?

[Declaration](items/item30.md)

### 31. The earnings module's paper rule: does any strategy it opens earn after costs?

[Declaration](items/item31.md)

### 32. Large options orders as a signal: the flow plan's declared test, registered

[Declaration](items/item32.md)

### 33. MEIC on Fed decision days: does entering at the 14:00 statement cost more than other days?

[Declaration](items/item33.md)

### 34. The option-to-stock premium ratio: does heavy option trading foretell weaker returns?

[Declaration](items/item34.md)

### 35. The bwb module's whole rule at real quotes: does the put broken-wing butterfly or any add-on arm earn after costs?

[Declaration](items/item35.md)

### 36. pmcc's own rule on real quotes: the shield, three variants and two baselines

[Declaration](items/item36.md)

### 37. A real-quote test of curve's own rule: the contango-gated VXX call spread, with two variants

[Declaration](items/item37.md)

### 38. The calendars module's own rule at real quotes: does the weekly SPY double calendar earn after costs, entered Monday or the Friday before?

[Declaration](items/item38.md)

### 39. The contango module's own rule on real daily prices: the switch, a 9-day exit and a realised-volatility gate

[Declaration](items/item39.md)

### 40. Legged flies without the strand tail: a fixed stop on an uncompleted vertical, and the whole fly bought at once

[Declaration](items/item40.md)

### 41. The stabilization entry gate at real quotes: does waiting for flat five-minute bars improve the break-even condor or the 14:00 rule?

[Declaration](items/item41.md)

### 42. The break-even condor at its own wing widths, with and without the stabilization gate

[Declaration](items/item42.md)

### 43. The wing width of MEIC's live rule: 15, 20, 25 and 30 against 10

[Declaration](items/item43.md)

### 44. The stabilization gate across wing widths 10 to 40 on MEIC's live rule

[Declaration](items/item44.md)

### 45. A published GEX share strategy, out of sample: buy the calm after an implied-vol spike

[Declaration](items/item45.md)

### 46. Where implied runs above realised: the variance premium by underlying, tenor and strike

[Declaration](items/item46.md)

### 47. Selling a report when its implied move is above its past moves: a monthly strangle closed the next day

[Declaration](items/item47.md)

### 48. The stop of MEIC's live rule: 1.8, 1.9, 2.0 and 2.2 times the credit, filled by the loop or resting at the broker

[Declaration](items/item48.md)

### 49. The dip-sold put on TQQQ: a cash-secured 16-delta put sold by a resting order 20% over the ask

[Declaration](items/item49.md)

### 50. Item 43's wider wings with live's gates on: 15 and 20 against the live rule

[Declaration](items/item50.md)

### 51. Dropping the call side when the VIX curve is stressed

[Declaration](items/item51.md)

### 52. Diagonals across an earnings report: the short weekly takes the crush, the monthly long keeps its value

[Declaration](items/item52.md)

### 53. The time exit for short premium opened inside 30 DTE

[Declaration](items/item53.md)

### 54. Does the front/back IV ratio predict a time spread's profit?

[Declaration](items/item54.md)

### 55. Does a defined-risk index collar improve a long-delta book after costs?

[Declaration](items/item55.md)

### 56. The wide wing when its floor allows, else live's 10: item 50's arms composed tick by tick

[Declaration](items/item56.md)

### 57. Item 46's lone pass out of sample: the index 10-delta put at 7 days on the weekly expiries item 46 never read, hedged and unhedged

[Declaration](items/item57.md)

### 58. The closing fly: a 0DTE SPX iron fly sold at 15:55 and held to the settlement

[Declaration](items/item58.md)

### 59. The 45-day IWM condor: 16-delta shorts, 5-delta wings, closed at half its credit or at 21 days

[Declaration](items/item59.md)

### 60. FOMC expected-move flies: two short iron flies at the expected move, sold before the 14:00 statement

[Declaration](items/item60.md)

### 61. The 13:45 sandwich read on 2025-26 (exploratory, item 9's rule)

[Declaration](items/item61.md)

### 62. Fade to the day's midpoint at 13:45: does SPX close toward it?

[Declaration](items/item62.md)

### 63. A 7-day time stop on item 59's condor, paired against its own exit

[Declaration](items/item63.md)

### 64. Defined-risk bullish structures on slow large caps, against holding the same delta in shares

[Declaration](items/item64.md)

### 65. The intraday premium map: implied against realised odds of SPX closing near its price, by time of day

[Declaration](items/item65.md)

### 66. Item 47's mirror: a long straddle across an earnings report when its implied move is below past moves

[Declaration](items/item66.md)

### 67. The earnings module's rule with paper's spread screen: does what paper actually trades earn after costs?

[Declaration](items/item67.md)

### 68. MEIC's live rule on QQQ and NDX: a second symbol for the live loop

[Declaration](items/item68.md)

### 69. Item 57's unhedged arm in paper: does a close-of-session fill track the replay?

[Declaration](items/item69.md)

### 70. The dividend-yield put: a cash-secured put at the strike where a cheap payer's dividend yields its usual rate

[Declaration](items/item70.md)

### 71. A LEAPS call as leverage: the call held, against the same dollars in a daily-reset fund or a financed delta

[Declaration](items/item71.md)

### 72. MEIC's live rule on XSP: no stop, or a stop at 1x, 1.5x or 2x the credit, at four wing widths

[Declaration](items/item72.md)

### 73. More condors in MEIC's live window: one, two and three a session between 14:00 and 14:30

[Declaration](items/item73.md)

### 74. The super bull as leverage: against the same delta financed on the same capital

[Declaration](items/item74.md)

### 75. A third-party portfolio of eight short-dated option rules, read over all history at once

[Declaration](items/item75.md)

### 76. The ladder's stuck lots: covered calls sold after day 18, at three strike rules

[Declaration](items/item76.md)

### 77. Item 57's weekly index put under the three bars: the bill on its buying power, its tail, and its delta

[Declaration](items/item77.md)

### 78. Item 57's weekly index put as a put credit spread, under the three bars

[Declaration](items/item78.md)

### 79. Item 64's bullish structures on the three bars, against the delta financed on the same capital

[Declaration](items/item79.md)

### 80. Market Profile: an open outside the prior day's value area, held through the first hour, and the rest of the day's range

[Declaration](items/item80.md)

### 81. Market Profile: the first hour's width against its recent median, and the rest of the day

[Declaration](items/item81.md)

### 82. MEIC's live rule skipping days whose first hour is wide against its recent median

[Declaration](items/item82.md)

### 83. A 3-minute EMA 9 crossing the session VWAP, bought as a 0DTE SPX option

[Declaration](items/item83.md)

### 84. Item 73's MEIC 14:00 stacks on the three bars: the bill on their buying power and their tail

[Declaration](items/item84.md)

### 85. Item 75's two passing arms on the three bars: the bill on their capital, their tail and their delta

[Declaration](items/item85.md)

### 86. An at-the-money calendar across an earnings report, held until the stock returns to its strike

[Declaration](items/item86.md)

### 87. Item 86's earnings calendar with a lean: out of the money on the side a bias picks

[Declaration](items/item87.md)

### 88. The sweep-and-engulf candle: a bar that runs the previous bar's low and closes above its high

[Declaration](items/item88.md)

### 89. Three zero-lag and Gaussian-process trend indicators, traded as their makers suggest on index funds

[Declaration](items/item89.md)

### 90. Two published signal entries on SPX 0DTE: an opening-range breakout put spread and an ADX condor

[Declaration](items/item90.md)

### 91. The weekly SPY at-the-money call calendar: 60 days short, 90 long, out at +30% or the short's expiry

[Declaration](items/item91.md)

### 92. IV rank and realised-under-implied vol as entry filters for monthly short puts and put spreads on index funds

[Declaration](items/item92.md)

### 93. Market Profile entry readings, stage A: four forecasts on SPX prices

[Declaration](items/item93.md)

### 94. The mean-reversion signal as a short-put entry time, a retest of items 17 and 18

[Declaration](items/item94.md)

### 95. The ladder's paper rules at one-minute resolution: the four paper arms, 2016 on

[Declaration](items/item95.md)

### 96. The ladder's paper arms with overnight hours, 2024-09 on

[Declaration](items/item96.md)

### 97. A 30-minute breakdown below the prior session's low, sold as a same-day SPX call spread

[Declaration](items/item97.md)

### 98. A published SPX 0DTE condor: $60 out with $15 wings at 10:30, kept to a filtered day and out at 75%

[Declaration](items/item98.md)

### 99. A double calendar across an earnings report, its strikes a declared share of the report's expected move

[Declaration](items/item99.md)

### 100. Open price gaps on the index funds: filled more often than any level the same distance away?

[Declaration](items/item100.md)

### 101. The wheel as a public webinar teaches it, against owning the same shares: a put, then cost-strike calls, never rolled

[Declaration](items/item101.md)

### 102. The ladder's stuck lots: a ratio call spread that lowers the price the lot needs, opened for about no debit

[Declaration](items/item102.md)

### 103. A diagonal on TQQQ and SOXL: a year-long call, with 45-day calls sold against it only while VIX is above VIX3M

[Declaration](items/item103.md)

### 104. A video's "turbo" on TQQQ and SOXL: a put spread paying for a year-long call, entered on its checklist

[Declaration](items/item104.md)

### 105. Falling E-mini futures open interest in an index drawdown: is the low in?

[Declaration](items/item105.md)

### 106. E-mini open interest and the pace of an index drawdown: does a rising week come before a faster fall, and a falling week before a slower one?

[Declaration](items/item106.md)

### 107. Forward only: a week of rising E-mini open interest in an index drawdown, and the next five sessions' fall

[Declaration](items/item107.md)

### 108. Credit spreads held across an earnings report: do they lose more of their risk than the same rule's spreads that are not?

[Declaration](items/item108.md)

### 109. The book's caps on one income rule's trades: does each cut the tail more than it cuts the size?

[Declaration](items/item109.md)

### 110. A put spread sold into the weekend: is it paid for the closure, or only for the index's drift?

[Declaration](items/item110.md)

### 111. MEIC's live rule with its OTM floors put back: less drawdown for what it earns?

[Declaration](items/item111.md)

### 112. Item 78's 3-delta put spread in paper, beside the naked weekly put

[Declaration](items/item112.md)

### 113. manage's short-leg buy-back on a SPY condor: less drawdown for what it gives up?

[Declaration](items/item113.md)

### 114. MEIC's condor centred below spot: does a 16-delta condor whose put sits further out than its call earn more than one centred at spot, entered in the same hour?

[Declaration](items/item114.md)

### 115. Does a defined-risk collar on SLV shares improve a long position after costs, against shares alone, a put alone and a covered call?

[Declaration](items/item115.md)

### 116. Does an SLV collar entered only when the call's implied vol is above the put's do better than shares, a put alone, a covered call and the collar entered otherwise?

[Declaration](items/item116.md)

### 117. A video's hedged put broken-wing butterfly on SPX: does it earn its keep after costs, on the capital it ties up?

[Declaration](items/item117.md)

### 118. The flyagonal: a call broken-wing butterfly above SPX and a put diagonal below it across a weekend, out at a quarter of its risk

[Declaration](items/item118.md)

### 119. Does the change in the consensus EPS estimate before a report predict the surprise and the move?

[Declaration](items/item119.md)

### 120. Item 27's decay exit read forward in paper, against the fixed target beside it

[Declaration](items/item120.md)

### 121. Weeklyput's experiment as the weekly-put automations, each judged forward on its own

[Declaration](items/item121.md)

### 122. An SPX 0DTE put spread sold at the expected move at 10:00 and held to the close, or taken at a profit target

[Declaration](items/item122.md)

### 123. Item 122's put spread sold at 14:00, MEIC's live entry time, held or stopped at one, two or three credits

[Declaration](items/item123.md)

### 124. Item 123's put spread sold only when the prior session's VIX closed above 18, on sessions no study has read

[Declaration](items/item124.md)

### 125. The skate band's range: back-to-back blocks of true range against the rolling high-low, on the 14-day put and call

[Declaration](items/item125.md)

### 126. Skating at 14 days against the screener's own cycle, back to back from each expiry, on the put and the covered call

[Declaration](items/item126.md)

### 127. Each name's own IV rank as an entry filter for monthly short puts and put spreads on options-tradable names

[Declaration](items/item127.md)

### 128. The 14-day skate call at the screener's fixed haircut, against the 0.65 it takes today and against the screener's cycle

[Declaration](items/item128.md)

### 129. The ladder's paper rules at real stock quotes, against holding the fund: a retest of items 26, 27, 95 and 96

[Declaration](items/item129.md)

### 130. Item 97's call spread, stopped when SPX takes back the prior session's low, from 2020

[Declaration](items/item130.md)

### 131. The earnings iron condor with its short strikes at a fixed delta, no stop and no PEAD gate, from 2020

[Declaration](items/item131.md)

### 132. The earnings module's iron condor with every paper gate it can be given, from 2020

[Declaration](items/item132.md)

### 133. The earnings paper condor's own selection rule, replayed from 2020 and held to paper's picks

[Declaration](items/item133.md)

### 134. The skate wheel against owning the same shares: the 14-day skate put, then 14-day skate calls on the shares it is put

[Declaration](items/item134.md)

### 135. SOXL alone, the share ladder with a trend check, a time stop, levels by range and a core holding, against holding the fund: a retest of items 27 and 129

[Declaration](items/item135.md)

### 136. The 14-day skate put stopped at break-even, held through a gap into calls at cost

[Declaration](items/item136.md)

### 137. MEIC's live rule with a monthly XSP 1x2 put backspread: does the hedge cut the tail more than it costs?

[Declaration](items/item137.md)

### 140. A video's jade lizard on SLV every week: as shown, with a put wing, and with its repair roll

[Declaration](items/item140.md)

### 141. A video's same-day SPX butterfly bracket: two flies half a straddle out at 09:45, a center fly bought cheap, all held to the close

[Declaration](items/item141.md)

### 142. A monthly short strangle on liquid names against the same shorts with wings: does undefined risk pay for itself?

[Declaration](items/item142.md)

### 143. Exits for debit calendars, diagonals and butterflies: closed at 21 days or stopped at a loss of the target, against holding to expiry

[Declaration](items/item143.md)

### 144. A PMCC-style call diagonal on liquid names every month, against a 16-delta iron condor, read on return on risk

[Declaration](items/item144.md)

### 145. A video's iron condor decision point: item 142's monthly condor rolled out on its tested side when the price reaches halfway to a short strike, against never adjusting

[Declaration](items/item145.md)

### 146. A video's SPX weekly super bull: a put spread at last week's low pays for a call spread ending at its high, held to settlement or stopped at half its max loss

[Declaration](items/item146.md)

### 147. Item 146's weekly super bull held to settlement, only after a VIX close above 25 (retired unrun)

[Declaration](items/item147.md)

### 148. Item 144's out-of-the-money call diagonals, entered once both monthlies are listed and judged one month at a time

[Declaration](items/item148.md)

### 149. MEIC's live rule from 2020 on the three bars: one condor, three, the wide wing when its floor allows, and the OTM floors put back

[Declaration](items/item149.md)

### 150. Item 98's published 10:30 SPX condor, read once over every stored session from 2020

[Declaration](items/item150.md)

### 151. Item 58's 15:55 SPX condor, read once from 2020 and settled at the official close

[Declaration](items/item151.md)

### 152. Item 110's weekend put spread held to settlement, read once over every weekend from 2020

[Declaration](items/item152.md)

### 153. Item 97's breakdown call spread held to settlement, read once from 2020

[Declaration](items/item153.md)

### 154. Four stops on MEIC's live rule against its own 2.0x, from 2020: 1.8x, 2.2x, a tighter surviving side, and the short leg only

[Declaration](items/item154.md)

### 155. SPX's close against its largest-exposure strike on each side, read against the mirror point, from 2020

[Declaration](items/item155.md)

### 156. A video's laddered SPX iron condor: one opened each Tuesday 45 days out with its shorts at the expected move, at most four open, held to settlement

[Declaration](items/item156.md)

### 157. Credit-spread selectors on the owner's 2:1 structure, from 2020, on the names the chain store holds

[Declaration](items/item157.md)

### 158. Item 42's break-even condor alone, read once from 2020 on the three bars

[Declaration](items/item158.md)

### 159. Item 81's first-hour persistence, with the 10:30 implied move as a control

[Declaration](items/item159.md)

### 160. MEIC's live rule with no credit floor at 10, 15, 20, 25 and 30 wide, by VIX band and by premium band, against live, from 2020

[Declaration](items/item160.md)

### 161. Contango's rule at real fund quotes: the prior close's ratio filled at 15:50, from 2021

[Declaration](items/item161.md)

### 162. Item 65's intraday premium map from 2020, judged at the buyer's fill

[Declaration](items/item162.md)

### 163. MEIC's live window on XSP with no stop and 3-point wings, held to the close, from 2020

[Declaration](items/item163.md)

### 164. A weekly SPY put credit spread with a put calendar at its short strike: does the calendar cut the tail more than it costs?

[Declaration](items/item164.md)

### 165. A video's skewed 45-day SPX iron condor: a 30-delta put and a 25-delta call, ten wide, entered only with VIX in its upper half, taken at a quarter of its risk

[Declaration](items/item165.md)

### 166. A weekly SPY double calendar at one expected move, entered only when VIX closed below VIX3M

[Declaration](items/item166.md)

### 167. A defense butterfly on MEIC's live condor: a put or call fly bought when price is halfway to a short, held to the close

[Declaration](items/item167.md)

### 168. A late defense butterfly on MEIC's live condor: bought from 15:00 at three quarters of the way to a short, priced by its own width

[Declaration](items/item168.md)

### 169. MEIC's bp-10k paper arm skipping sessions that open at a high IV percentile

[Declaration](items/item169.md)

### 170. A PMCC on liquid equity ETFs entered only when the daily RSI dips below 30, against the same PMCC every month

[Declaration](items/item170.md)

### 171. A monthly at-the-money straddle bought when a name's own IV rank is low, against one bought when it is not

[Declaration](items/item171.md)

### 172. A debit spread against the credit spread on the same chart-setup entries, when a name's own IV rank is low

[Declaration](items/item172.md)

### 173. Item 160's 25-wide arm in paper: MEIC's 14:00 rule at 25 wide with no credit floor, beside the same rule at 10 with it

[Declaration](items/item173.md)

### 174. METF: six afternoon SPX 0DTE credit spreads on the side a one-minute EMA pair picks, against no view

[Declaration](items/item174.md)

### 175. The share dip ladder on six leveraged funds at three dip and recovery sizes, against random entries, holding the fund and bills: a retest of items 26, 27, 28, 95, 129 and 135

[Declaration](items/item175.md)

### 176. Monthly calendars and diagonals on SPY, QQQ and IWM, with a half-debit exit and a 30-day limit: a retest of item 143 on partly read data

[Declaration](items/item176.md)
