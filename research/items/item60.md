# 60. FOMC expected-move flies: two short iron flies at the expected move, sold before the 14:00 statement

*Source: the 2026-11-07 review of a third-party community board of live-traded bot rules (kept local;
none of its figures enter this repo). The user approved the test on 2026-11-07. Declared here before
any of it is run. No new fetch; the decision days are item 33's cached copy of the Fed's calendar.*

- **Question:** on scheduled FOMC decision days, do two short iron flies placed at spot ± the expected
  move just before the statement earn after costs?
- **Where the edge would live:** the **event premium**: implied vol bid into the 14:00 release and
  falling after it. The flies sit where the market prices the move to land. Not a signal.
- **Look-alikes:** item 33 (MEIC entering at the statement; it asked about a cost, not a premium),
  the 10-27 review's idea A (a post-release condor, never fetched), item 9 and item 58 (other
  afternoon 0DTE premium). None sold the release itself.
- **The structure (declared by us):**
  - from the **13:50** quote of the same-day SPXW chain; the expected move is the at-the-money
    straddle's mid;
  - two iron flies, centred on the listed strike nearest spot + move and nearest spot − move, each
    with **20-point** wings, one contract each, sold at the working price;
  - each fly is bought back on the first later minute whose working buy-back is **90% of its credit
    or less** (10% decayed); otherwise it settles at the close;
  - costs: the suite's tastytrade schedule, an open fee per fly, a close fee when bought back, $5 per
    in-the-money symbol at settlement.
- **Rivals, each with its check:**
  - *Any afternoon fly earns this:* the same rule on every non-FOMC session is reported as a
    **placebo**, with FOMC's excess over it.
  - *Fills:* the verdict at the working price; mid and natural reported.
  - *One meeting decides it:* the five worst sessions and results by year are reported.
- **Sample:** every decision day from 2022-05-16 to 2026-11-06, about 36. That is too few to split
  into design and holdout, so this is **one whole-sample read**, declared as such. A pass would need a
  forward read on the next meetings before any arm. Fewer than 25 entered sessions is no verdict.
- **Pass-or-fail:** mean net per session above zero with a one-sided t above 2, both time-halves
  positive, positive at 1.5× costs. **Minimum detectable effect:** from the sample's own spread,
  recorded in the result; with about 36 sessions only a large effect can pass.
- **Declared limits:** settlement at `daily_closes` (the official close from 2024-05-13, the vendor's
  last print before); one-minute marks only; nothing reflects today's state.
- **Robustness beside a pass:** wings 10 and 30.
- **Data:** `packages/backtest/scripts/afternoon_0dte_items60_62.py fomc`, `SPX-60s.db`. Results stay local.
- **Decides:** a pass leads to a forward paper read on the next meetings; a fail or no verdict closes
  the FOMC expected-move fly as specified.
