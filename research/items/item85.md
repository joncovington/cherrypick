# 85. Item 75's two passing arms on the three bars: the bill on their capital, their tail and their delta

Declared 2026-11-14, before any of it is computed. **A retest of item 75, said out loud:** item 75
judged each arm's mean net per session; it never charged an arm for the capital it holds, judged its
tail against a year of its mean, or asked whether it earns more than its own delta. Its two passing
arms start in paper on 2026-11-16. The vendor licence ends that evening, so this is read once,
before then.

- **Question:** do the 13:45 iron condor and the 10:30 long put each earn more than the bill on the
  capital they hold, earn back a bad year within a year, and earn more than their own entry delta
  financed on that capital?
- **The trades:** item 75's exactly, read from its stored result (every trade with its legs, quantity,
  entry price and net at item 75's verdict fill), never replayed again. Every one is 0DTE SPX, held to
  the settlement, one a session.
- **Measured:** each trade's net over its capital, the structure's maximum loss at its entry price
  (the condor's width less its credit, the long put's debit, times 100 and the quantity); one session
  one observation.
- **The three bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per arm, all must hold:
  - **capital:** the return less the 3-month bill on the capital over the days held, mean above zero
    with a one-sided t of 2 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the sessions (10,000
    draws, seed 85, a year being the sample's own sessions a year) under one year of mean return;
  - **delta:** the return less the structure's entry delta financed on the same capital: each leg's
    delta at the entry minute from `SPX-60s.db` (the store item 75 replayed), times SPX's move from
    the entry minute to the session's last stored spot, plus the bill on the capital; mean above zero
    with a one-sided t of 2 or more. For the long put this asks whether it earns more than being
    short its delta; for the condor, whose entry delta is small, it is close to the capital bar.
  - No Holm step: at a t of 2 on 100 sessions or more a passing p is under 0.024, below Holm's
    strictest bar for two arms. Fewer than 100 sessions is no verdict.
- **Windows:** every session item 75 read, judged whole. Item 75 read it, so the verdict is
  **provisional by declaration**.
- **Coverage:** a trade whose entry delta or spots the store lacks is skipped and counted. Checked
  before this declaration, reading presence only: every trade of both arms has them.
- **Reported, never judged:** each arm's trades, trades judged, skips, mean capital and mean entry
  delta.
- **Rival explanations, each with its check:**
  - *The capital earns more in bills:* the capital bar.
  - *The long put is a short-delta bet that won because the index fell:* the delta bar.
  - *A crash the sample lacks, or a run of losing afternoons:* the tail bar on the sample's sessions.
- **Data:** item 75's stored result and `SPX-60s.db`; nothing is fetched or replayed.
  `packages/backtest/scripts/ensemble_bars_item85.py study`, queued as `item85/study`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item85/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **An arm passes:** its paper arm runs on, judged by item 75's forward check on paper alone.
  - **An arm fails:** it earns its mean net without earning its capital, its tail or beyond its delta;
    its paper arm is the user's call to stop, and it is not proposed for live.
