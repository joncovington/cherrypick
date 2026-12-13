# 116. Does an SLV collar entered only when the call's implied vol is above the put's do better than shares, a put alone, a covered call and the collar entered otherwise?

*Source: the user, 2026-12-03, after item 115's verdict, asking whether the collar would do better if it
were entered only when calls are priced above puts. Declared here before any filtered replay is read.*

**What was seen first, said out loud.** Item 115 failed on every test, and its design window was read:
each arm's numbers over all its cycles. Its holdout was never read. This filter was thought of after
that reading, so the design window is not unseen for this question, and a design pass here is weaker
evidence than a first one. The holdout is untouched and is the confirmation. No cycle's implied vol or
skew has been computed.

- **Question:** on the cycles where the 109% call's implied vol is above the 92% put's, does the SLV
  collar beat shares alone, the put alone and the covered call, and beat the collar on the cycles where
  it is not?
- **Where the edge would live:** **a skew-funded floor**, in the cycles where the skew is on the call
  side. **What would falsify it:** the call-rich collar's ratio at or below any of the three arms' on the
  same cycles, or at or below the collar's own ratio on the other cycles, or a worse tail than the
  comparison arm's, in either window.
- **Look-alikes, said out loud:** item 115 (the same arms and cycles without the filter, failed); item
  55 (the index collar, failed); the gex sign gate, a filter that hurt where it was tried.
- **Cycles and arms:** exactly item 115's: one per Friday weekly expiry, entered at the stored session
  nearest 45 days to expiry within 40 to 50, closed at the first session three or fewer days out, arms
  N, P, C and K with the put at the strike nearest at or below 0.92 of the entry close and the call at
  the strike nearest at or above 1.09, the same marks, fills, fees and stress. The script reuses item
  115's cycle replay and adds only the filter and the fourth test.
- **The filter:** the **skew** of a cycle is the implied vol of its call minus the implied vol of its
  put, each inverted by `bs.implied_vol` from the entry session's quote mid, at that session's close, a
  flat 4% rate, no dividend, years as days to expiry over 365. A cycle is **call-rich** when its skew
  is above zero and **other** when it is zero or below. A cycle where either leg's vol cannot be
  inverted (a mid under intrinsic or at the bound) is dropped from both groups and counted as
  `no_skew`. The 4% rate is declared once, never tuned.
- **Windows:** item 115's, by entry date: design 2022-05-16 to 2025-06-30; holdout 2025-07-01 to
  2026-10-12, opened once and only for a test the design passed. Fewer than 40 call-rich cycles, or
  fewer than 40 other cycles, in a window is **no verdict**, and the 40-cycle floor stays whatever the
  filter keeps.
- **Pass-or-fail rule:** 4 tests, Holm at 0.05: K against N, P and C on the call-rich cycles (the
  paired bootstrap of item 115) and K's ratio on the call-rich cycles against K's ratio on the other
  cycles (the same stationary bootstrap, each group resampled apart, mean block 7, 10,000
  resamples), each test seeded 116 plus its place in the list (116 to 119). In the design each difference above zero under Holm, above zero at the stress, above zero
  with the call-rich K's five best cycles removed, and the call-rich K's worst-20% mean no worse than
  the comparison's. In the holdout, the same without Holm, at p < 0.05. The one word is `pass` only when
  all four are confirmed.
- **Reported, never judged:** the share of cycles that are call-rich, K's net credit on each group, each
  arm's own numbers on the call-rich cycles, and the filter recomputed at a flat 0% and 5% rate.
- **Declared limits (B11):** item 115's, with fewer cycles: weekly entries overlap, so the independent
  call-rich cycles are far fewer than the count, and the holdout is likely to keep fewer than 40 of them,
  which ends in no verdict by the declared floor; implied vol from an end-of-day quote mid is noisy for a
  wide spread; the rate is a stand-in; and the filter keeps the cycles of one regime, so a pass says
  nothing outside the call-rich ones.
- **Data:** item 115's paths and SLV closes, the licensed `eod_chains.db` and the technicals history
  store; no new fetch. Results stay under `~/.cherrypick/data/backtest/results/research/item116/`; the
  register records the verdict only.
- **Decides:**
  - **Confirmed on all four:** a proposal, not an arm: a call-skew gate on an SLV collar, with a forward
    check declared by a new item.
  - **No verdict on the holdout:** the filter is neither shown nor refuted; the design's reading stays a
    hypothesis, and the SLV collar stays an untested hedge.
  - **Failed:** a skew filter does not rescue the collar on this history.

```register-row
{
  "title": "Does an SLV collar entered only when the call's implied vol is above the put's do better than shares, a put alone, a covered call and the collar entered otherwise?",
  "legacy": false,
  "setup": "portfolio-hedge",
  "side": "long",
  "structure": "collar",
  "window": "monthly",
  "measure": "per weekly cycle entered at 40 to 50 days to expiry and closed three or fewer days before it, on the cycles where the 109% call's implied vol (Black-Scholes from the entry mid, a flat 4% rate, no dividend) is above the 92% put's, the ratio of the mean net to the absolute mean of the worst 20% of cycles, for the collar against shares alone, the put alone and the call alone, and against the collar on the cycles where the call's implied vol is not above the put's",
  "expected": "the collar's ratio on call-rich cycles is above shares, the put alone and the covered call, and above the collar's own ratio on the other cycles, because a richer call funds the floor and more",
  "sample": "design 2022-05-16..2025-06-30 over SLV's end-of-day chain paths, read once before for item 115's unfiltered arms; holdout 2025-07-01..2026-10-12, never read, opened once and only for a test the design passed; fewer than 40 filtered cycles, or fewer than 40 unfiltered ones, in a window is no verdict",
  "rule": "4 tests, Holm at 0.05: the collar against shares, the put and the call on the call-rich cycles (the one-sided p from item 115's seeded paired stationary bootstrap, mean block 7, 10,000 resamples) and the collar's ratio on call-rich cycles against its ratio on the other cycles (the same bootstrap with each group resampled apart). A design pass needs each difference above zero under Holm, above zero at 1.5x fees and a quarter of the spread, above zero with the call-rich collar's five best cycles removed, and the call-rich collar's worst-20% mean no worse than the other arm's. Holdout: the same checks without Holm, at p < 0.05. `pass` only when all four are confirmed. Reported, never judged: the share of cycles that are call-rich, the collar's net credit on each group, and the filter at a flat 0% and 5% rate",
  "mechanism": "when calls are priced richer than puts the short call pays for the floor with room to spare, so the collar costs less of its upside for the protection it buys",
  "rivals": [
    {
      "explanation": "call-rich cycles are the up-trending ones, so the arms differ by trend, not skew",
      "check": "shares, the put and the call run on the same call-rich cycles and the collar must beat each; the collar's own comparison across groups isolates the filter"
    },
    {
      "explanation": "a few large moves carry the mean",
      "check": "must hold with the call-rich collar's five best cycles removed"
    },
    {
      "explanation": "a model rate sets the sign of the skew",
      "check": "the filter at a flat 0% and 5% rate is reported beside the judged 4%, never used to choose"
    },
    {
      "explanation": "costs",
      "check": "must hold at 1.5x fees and a quarter of the spread"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/slv_collar_skew_item116.py"
  ],
  "tests": [
    "packages/backtest/tests/test_slv_collar_skew_item116_script.py"
  ],
  "results": []
}
```
