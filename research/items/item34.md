# 34. The option-to-stock premium ratio: does heavy option trading foretell weaker returns?

*Source: Johnson and So (2012), "The option to stock volume ratio and future returns", reported a
weekly spread between the lowest and highest deciles of option volume over stock volume, largest
where short sales are costly. Proposed 2026-10-30 from the user's request for outside sources.
**Look-alike:** item 32 reads large opened orders from the same store; this reads total option
trading, a different signal, and shares item 32's grid, windows and holdout fetch. Nothing in the
flow store's outcomes has been read.*

- **Question:** do stocks whose options trade heavily relative to their shares underperform, over the
  next five sessions, those whose options trade lightly?
- **Where the edge would live:** **information in where trading goes**: a trader with bad news, facing
  short-sale costs, uses options, so heavy option trading carries negative information the share
  price absorbs later.
- **The signal,** per name and grid session D (item 32's fetched grid, names fetched whole that
  session): the premium of the day's single-leg option orders, summed from the store's premium
  histogram at each bucket's geometric midpoint, over the stock's dollar volume that session (raw
  close times volume). Contract volume is not in the store, so this is a premium ratio, not the
  paper's contract ratio, declared as such. Known at D's close.
- **The outcome:** item 32's: the close of D+1 to the close of D+6, name minus SPY.
- **Measured,** per session: the mean outcome of the lowest decile of the ratio less that of the highest
  (long the lowest, short the highest), less 0.10% a side on each leg. Sessions weighted equally.
- **Pass-or-fail rule,** in the design window (2022-05-16 to 2025-06-30, the fetched grid):
  - the mean session spread above zero, with the stationary-bootstrap one-sided 95% lower bound above
    zero (grid sessions, mean block 5, 20,000 resamples, seeded);
  - positive in each time-half and in each name-half (`name_half`, B9);
  - positive at 1.5x the costs;
  - positive with name-sessions whose outcome window holds a report's reaction day removed;
  - then the holdout (item 32's fetch, 2025-07-01 to 2026-10-12), read once: the mean spread above zero.
  - Fewer than 100 grid sessions with both deciles filled is no verdict.
- **Rival explanations, each with its check:**
  - *Size or liquidity:* the ratio falls with share volume; the spread is also read within terciles of
    dollar volume, reported.
  - *Momentum or reversal:* the spread read within terciles of the prior five sessions' return,
    reported.
  - *Reports:* judged with report windows removed (above).
  - *The short leg is untradable:* the long-only half (lowest decile against the session's mean) is
    reported; no borrow cost is charged, a declared limit.
- **Declared limits (B11):** premium, not contracts; single-leg orders only; the histogram's buckets
  are coarse; grid sessions only; no borrow cost on the short leg.
- **Settled with the build, before the first read (2026-10-30, `packages/backtest/scripts/option_stock_ratio_item34.py`,
  `cherrypick.backtest.ratiostudy`):**
  - **The premium** counts each histogram bucket at its geometric midpoint; the underflow bucket
    (under $100) at $50 and the overflow bucket (over $10M) at its floor. The histogram holds every
    single-leg order of the name-day, whatever its size or side. A name-day with no single-leg
    premium is dropped from that session's ranking (it is not light trading, it is no signal), and
    the count is reported.
  - **Deciles** are by rank within the session, `n // 10` names at each end, ties by symbol; a session
    under 10 names has none. **Costs** are 0.10% a side, four sides (two legs, each entered and
    exited), 0.40% a session; the long-only half pays two sides. Terciles redraw the deciles inside
    each third.
  - **The bound** is the lower end of a two-sided 90% stationary bootstrap interval, which is the
    one-sided 95% bound. **Halves** are the first and second half of the design sessions in time.
    **Name-halves** redraw the deciles inside each half. **Reports removed** drops the name-sessions
    before ranking, using item 32's reaction-day window (D+2 to D+6).
  - **The holdout** passes on a mean net spread above zero over at least 30 sessions (the plan states
    no holdout floor; item 32's is used), and is refused without a design pass or once spent.
- **Data:** the flow store (design fetched; holdout by item 32's row) and the local bars. Results stay
  under `~/.cherrypick/data/backtest/results/research/item34/`, verdict here without figures. The
  study is `packages/backtest/scripts/option_stock_ratio_item34.py`, run as `item34/study`.
- **Decides:** **a pass** makes the ratio a candidate board method beside item 32's tags (read from
  the broker's nightly data, as item 32's would be); **a fail** closes it for this store and grid.
