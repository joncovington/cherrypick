# 115. Does a defined-risk collar on SLV shares improve a long position after costs, against shares alone, a put alone and a covered call?

*Source: the user, 2026-12-03, pricing an SLV collar fresh and asking whether it can be backtested on
data we already hold. Item 55 tested an index collar on SPY shares and confirmed none of its five
tests; this is the same question on a different underlying, where silver's call skew may change what a
call pays for. Declared here before any replay reads it.*

**What was seen first, said out loud.** One live quote on 2026-12-03 priced a collar at a small net
credit, its call further from the money than its put. No history has been read for this question. The
store's SLV coverage was looked at only for presence (expiries listed and strikes a chain), never a
price, and the plan step counts the cycles.

- **Question:** for 100 SLV shares, does a collar do better than holding the shares, than the shares
  with the put alone, and than the shares with the call alone, once return is set against tail risk and
  costs are paid?
- **Where the edge would live:** **a skew-funded floor**. SLV's calls priced richer than its equidistant
  puts on the day it was raised, so the call may pay for the put and more. **What would falsify it:** the
  collar's return-per-tail-risk ratio at or below shares alone, or below the put alone's (the cap is not
  worth the funding), or below the covered call's (the floor is not worth the cost), or a worse tail than
  the comparison arm's, in either window.
- **Look-alikes, said out loud:** item 55 (the index collar, failed on every test); the manage package's
  collar, labeled "no tested edge" for that reason; the flies hedge overlay and the curve and contango
  studies, where a hedge's cost ate its edge.
- **Cycles:** one per Friday weekly expiry (the Thursday where the Friday is a holiday). Each is entered
  at the stored session whose days to expiry are nearest 45 and within 40 to 50 (the further out on a
  tie), at that session's end-of-day quotes, and closed at the first session three or fewer days from
  expiry. An expiry with no such session, or where a leg has no two-sided quote at entry, is dropped from
  every arm and counted by reason.
- **The book:** 100 SLV shares at the entry session's raw close, a delta-one stand-in for a long
  position; no dividend is modeled because SLV pays none.
- **Arms**, on the same cycles:
  - **N:** shares alone (the control);
  - **P:** shares and a long put at the listed strike nearest at or below 0.92 of the entry close;
  - **C:** shares and a short call at the listed strike nearest at or above 1.09 of the entry close;
  - **K:** shares, that put and that call. The strikes are chosen by percent of the entry close, never
    by the credit they bring, so the arm's net is whatever the chain gives.
- **Marks and fills:** the store's end-of-day quote mids. Each option leg at mid with the suite's
  slippage (`fees.slippage_dollars`) and per-leg fees each way; shares at the raw close, no slippage on
  the share leg beyond the suite's stock fee. A leg without a two-sided quote at the close is priced
  adversely (a short at intrinsic plus its entry spread, a long at intrinsic less it, never below
  zero), and the count is reported. Stress: 1.5x fees and a quarter of the spread.
- **Measured:** each cycle's net in basis points of 100 x the entry close (the share move plus the
  options' net of costs), each arm's mean, win share, worst cycle and worst-20% mean, and beside them
  what the options gave up on average and in the cycles where the shares lost. The score is the
  **ratio**: the mean over the absolute mean of the worst 20% of cycles, the denominator never under
  one basis point.
- **Windows:** the backtest config's own, declared once and never tuned: design 2022-05-16 to
  2025-06-30; holdout 2025-07-01 to 2026-10-12 (by entry date), read once and only for a test the design
  passed: a test whose design did not pass is not judged on it, and nothing of the holdout is reported
  for it. Fewer than 40 cycles in a window is no verdict.
- **Pass-or-fail rule:** 3 tests (K against N, K against P, K against C), Holm at 0.05 on the one-sided
  p that K's ratio is not above the other arm's, from a seeded stationary bootstrap of the paired cycles
  (10,000 resamples, mean block of 7 cycles, since a 45-day hold spans about seven weekly entries). In
  the design: the ratio difference above zero under Holm; above zero at the stress; above zero with the
  five cycles on which K gained most removed; and K's worst-20% mean no worse than the other arm's. Then
  in the holdout: the difference above zero at p < 0.05 with the tail no worse. The collar's one word is
  `pass` only when K is confirmed against all three arms. Each arm's own numbers are reported, not judged.
- **Declared limits (B11):** weekly entries overlap, so the independent cycles are about one per 45 days,
  far fewer than the count, and the tests are coarser than their size suggests; once-a-session marks and
  no managing before the close; early assignment is not modeled; strikes by percent, not delta, because
  the end-of-day store carries quotes only; one underlying, one metal, so a pass says nothing about
  other funds; a weekly listed fewer than 45 days out is not enterable at 45, so the nearest within 40
  to 50 is used and the entry count by days-to-expiry is reported; the windows are cut by entry date and a
  cycle is held up to about 45 days, so the last design cycles exit after the split and the holdout's
  prices touch both windows, which makes a design pass and its confirmation slightly more correlated
  than two disjoint spans would be.
- **Data:** the licensed `eod_chains.db` paths for SLV (`fetch-chain-paths`, by this script's `plan`)
  and SLV's raw daily closes from the technicals history store; no other fetch. Results stay under
  `~/.cherrypick/data/backtest/results/research/item115/`; the register records the verdict only.
- **Decides:**
  - **K confirmed against N, P and C:** a proposal, not an arm: it names the edge and the boundary it
    would land on, and a forward check is declared by a new item.
  - **K confirmed against N only:** a vertical or the put alone may be the better hedge; nothing is built.
  - **Nothing confirmed:** the SLV collar stays an untested hedge, and the rule sheet's numbers rest on
    convention alone.

```register-row
{
  "title": "Does a defined-risk collar on SLV shares improve a long position after costs, against shares alone, a put alone and a covered call?",
  "legacy": false,
  "setup": "portfolio-hedge",
  "side": "long",
  "structure": "collar",
  "window": "monthly",
  "measure": "per cycle (one per Friday weekly expiry, entered at 40 to 50 days to expiry, closed three or fewer days before it), the ratio of the mean net to the absolute mean of the worst 20% of cycles, for 100 shares with a put about 8% below and a call about 9% above, against the same shares with no options, with the put alone and with the call alone",
  "expected": "the collar's ratio is above shares alone, above the put alone and above the covered call, because SLV's calls pay for a floor",
  "sample": "design 2022-05-16..2025-06-30 over SLV's end-of-day chain paths, unseen for this question; holdout 2025-07-01..2026-10-12, read once and only for a test the design passed; fewer than 40 cycles in a window is no verdict",
  "rule": "3 tests (K against N, P and C), Holm at 0.05 on the one-sided p that K's ratio is not above the other arm's, from a seeded stationary bootstrap of the paired cycles (mean block 7, 10,000 resamples): a design pass also needs the ratio difference above zero at 1.5x fees and a quarter of the spread, above zero with K's five best cycles removed, and K's worst-20% mean no worse than the other arm's; confirmed only by the holdout's same sign at p < 0.05 with the tail no worse",
  "mechanism": "silver's calls are priced richer than its equidistant puts, so the short call may fund the put with a credit left over, and the cap costs little where the call is rarely reached",
  "rivals": [
    {
      "explanation": "the period's silver trend, not the structure",
      "check": "shares alone and the covered call run on the same cycles; K must beat both"
    },
    {
      "explanation": "a few large moves carry the mean",
      "check": "must hold with K's five best cycles removed"
    },
    {
      "explanation": "overlapping weekly entries inflate the sample",
      "check": "block bootstrap of mean block 7, and the limit is stated"
    },
    {
      "explanation": "costs",
      "check": "must hold at 1.5x fees and a quarter of the spread"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/slv_collar_item115.py"
  ],
  "tests": [
    "packages/backtest/tests/test_slv_collar_item115_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring an entry rule, which carries its own."
}
```
