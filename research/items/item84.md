# 84. Item 73's MEIC 14:00 stacks on the three bars: the bill on their buying power and their tail

Declared 2026-11-14, before any of it is computed. **A retest of item 73, said out loud:** item 73
judged each extra condor's session net and the larger arm's net over its own drawdown; it never
charged the arms for the buying power they hold or judged their tail against a year of their mean.
Its `n3` arm starts in paper on 2026-11-16. The vendor licence ends that evening, so this is read
once, before then.

- **Question:** does live's rule at one condor a session (`n1`), and at two and three (`n2`, `n3`),
  earn more than the bill on the buying power its condors hold, and earn back a bad year within a
  year?
- **The trades:** item 73's exactly, read from its stored design run (2022-05-16 to 2025-06-30, the
  run its result file names), never replayed again.
- **Measured:** each session's net over the buying power its condors held that session (each condor's
  width less its credit, times 100 and its quantity, summed: item 73's `session_bp`); one session in
  which the arm entered is one observation, and a session with no condor holds no capital and is not
  one.
- **The bars** (`cherrypick.backtest.study.rule`, `RULE` in the script), per arm, both must hold:
  - **capital:** the session's return less the 3-month bill on its buying power for one day, mean
    above zero with a one-sided t of 2.3 or more;
  - **tail:** the 99th-percentile one-year drawdown of a stationary bootstrap of the sessions (10,000
    draws, seed 84, a year being the sample's own sessions a year) under one year of mean return.
  - **delta:** not applicable. A condor is entered near delta-neutral, so financing its entry delta is
    the bill alone, which the capital bar already charges.
  - The t of 2.3 keeps a Holm step across the three arms from binding (at 100 sessions a passing p is
    under 0.0167). Fewer than 100 sessions is no verdict.
- **Windows:** item 73's design run, judged whole. Item 73 read it, so the verdict is **provisional
  by declaration**, and MEIC's history never unlocked, so it is provisional on that count too.
- **Reported, never judged:** each arm's sessions entered and its median and largest session buying
  power.
- **Rival explanations, each with its check:**
  - *The premium does not pay for the buying power:* the capital bar.
  - *Stacked condors share one bad afternoon:* the tail bar, on whole sessions, so condors that win
    and lose together are resampled together.
- **Data:** item 73's stored run and its per-session ledgers; nothing is fetched or replayed.
  `packages/backtest/scripts/meic_stack_bars_item84.py study`, queued as `item84/study`. Results stay
  under `~/.cherrypick/data/backtest/results/research/item84/`, and this plan records the verdict
  without figures.
- **Decides:**
  - **`n3` passes:** the `n3` paper arm runs on as declared, its forward check (item 73's) the only
    later evidence.
  - **`n3` fails and `n1` passes:** the extra condors do not earn their capital or their tail; the
    `n3` paper arm is the user's call to stop.
  - **`n1` fails:** live's own rule does not earn the bill on its buying power or fails its tail, on
    unvalidated history; a finding for the user, and nothing changes live by itself.
