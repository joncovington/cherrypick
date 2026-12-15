# 62. Fade to the day's midpoint at 13:45: does SPX close toward it?

*Source: the same 2026-11-07 review. A community rule picks the side of an afternoon broken-wing fly
by whether price at 13:45 is below or above the day's midpoint, betting on reversion. The user
approved the test on 2026-11-07. Declared here before any of it is run.*

- **Question:** at 13:45, does SPX close on the far side of its 13:45 price from the day's
  midpoint, that is, toward the midpoint?
- **Where the edge would live:** a **timing signal**. Only if the signal exists does any structure
  built on it matter, so the signal is tested alone, in index points, with no structure and no costs.
- **Look-alikes:** item 8 (box-edge fades) found intraday continuation, not reversion, on ThetaData
  1-minute SPX. This is a different reference level and a fixed time. Item 8's result is the prior,
  and the declaration expects a fail.
- **The rule:** the midpoint is the mean of the spot trail's high and low from 09:30 to 13:45. The
  signal is +1 when the 13:45 spot is below it and −1 above; on it, no observation. The outcome is
  the signal times (the close − the 13:45 spot), in index points.
- **Windows:** design 2022-05-16 to 2024-12-31 (about 650 sessions); holdout 2025-01-01 to 2026-11-06,
  read only after a design pass. Fewer than 100 observations is no verdict.
- **Pass-or-fail:** mean points above zero with a one-sided t above 2 and both design time-halves
  positive; then the holdout with the same checks.
- **Reported, never filters:** by side of the midpoint, by distance from it (0-5, 5-15, 15+ points),
  by year, by settlement source.
- **Data:** `packages/backtest/scripts/afternoon_0dte_items60_62.py fade`, `SPX-60s.db`. Results stay local.
- **Decides:** a pass leads to a declared structure test (the one-sided fly) and a forward read; a
  fail closes the midpoint fade at 13:45.
