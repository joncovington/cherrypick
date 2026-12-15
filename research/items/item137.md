# 137. MEIC's live rule with a monthly XSP 1x2 put backspread: does the hedge cut the tail more than it costs?

*Source: the user, 2026-12-12, choosing among short-vega books paired with a long-vega hedge. The
owner's calls of the same day: the hedge is one XSP 1x2 put backspread a month (an SPX one risks about
a hundred times a MEIC condor), judged by item 109's tail-per-dollar-at-risk test, on the stored
sessions alone, from 2020 through the last stored session.
Declared before any price is read for it; only the stores' session and path ledgers were read.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names **item 109** (`portfolio-caps`,
fail) for the setup, whose statistic this reuses on a hedge in place of a cap. MEIC's `pm-200` is the
rule **items 73 and 84** replayed; 84 judged it on the three bars and it failed the tail bar, which is
the failure this hedge is meant to address. Those items read `pm-200`'s sessions before this
declaration, so **the base is a spent window** from 2022-05-16 through 2025-06-30: nothing about the
base is chosen here, it is live's rule as it stands, and the hedge is new. Its sessions before
2022-05-16 and from 2025-07-01 on are unread; the full store holds every one of them. The structurally nearest hedge, **item 57**'s hedged arm (a
long put under a short weekly index put), failed. No study has read an XSP backspread.

- **Question:** does MEIC's live rule with one XSP 1x2 put backspread opened each month hold a
  smaller tail per dollar at risk than MEIC alone, by at least a fifth, while the pair still earns
  over the bill on the buying power it holds?
- **Where the edge would live:** MEIC is short gamma for a few hours a session, and its losses
  cluster on the days the index falls fast; the backspread is long the far put twice, so it gains
  on the same falls with rising volatility, and it is opened for about no debit. **What would
  falsify it:** the pair's tail per dollar at risk is not a fifth smaller (the hedge pays out too
  little, too late, or its own loss zone near the long strike carries the tail), or the pair's
  weekly net less the bill is not above zero (the hedge costs more than MEIC earns).
- **The base, MEIC:** the machine's registry arm `pm-200` as live trades it (item 73's `n1`: one
  condor a session entered 14:00 to 14:30, the per-side stop at twice the whole credit resting at
  the broker), frozen into the results directory by `plan` and checked there as item 73 checks it.
  Replayed by the backtest's own MEIC engine (`cherrypick.backtest.runner`, one `all` run) over the
  full set's `SPX-60s-full.db`, whose sessions are those with a same-day SPX expiry (Mondays,
  Wednesdays and Fridays until SPX listed every day in 2022). A week's sessions without one are
  sessions MEIC could not trade, at zero.
- **The hedge, XSP:** on the first trading session of each month (a half day skipped to the next
  full session; January 2020's is 2020-01-02, the day before MEIC's first stored session), at its
  close, the standard monthly XSP expiry 40 to 60 days out, the nearest 52 (the earlier on a tie).
  The window is 40 rather than 45 days so every month has one: on about one month in nine the
  nearest monthly is 44 days out and the next near 80, counted from the calendar alone before any
  price was read. Sell one put at the listed strike whose delta is nearest -0.25 and buy two
  at the strike nearest -0.10 (deltas from the kit's `Chain`, Black-76 off the parity forward). Closed
  at the close of the first session 21 days or fewer before its expiry. A new unit opens on schedule
  even if the last is still open. Marked at each trading day's close mid; a leg unquoted that day
  keeps its last mid. A unit still open at the last stored session is marked there and pays no
  close. A month whose chain misses the coverage
  floor, or that cannot price a leg (no strike, one-sided, no forward or delta), opens no hedge and is
  counted.
- **What each week carries:** both books' net summed by the week each session ends in, a quiet week
  a row at zero. The unhedged book is MEIC's session net; the hedged book adds the backspread's change
  in mark and its costs. At risk: MEIC's buying power (`(width - credit) x 100` per condor, item 73's
  `session_bp`) plus, for the hedge, its loss at the long strike at expiry (the strikes' gap times
  100, less the entry credit or plus the debit) on each session it is open.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid); 1.5 and 2 times the costs and the quarter-spread fill
  reported beside.
- **Window:** one run from 2020-01-03 (the full store's first session) to the last stored session.
  The data starts in 2020, so there is no design part: `RULE` splits `[]`, judged once.
- **Pass-or-fail rule** (`RULE` in the script), both must hold:
  - **The tail:** `tail_ratio`, the hedged book's expected shortfall at 5% of weekly net over its
    mean dollars at risk, divided by the same for MEIC alone, at most 0.80, with log `tail_ratio`
    under zero at t of at least 2. Its standard error comes from a stationary block bootstrap over
    weeks in order (mean block 4 weeks, 10,000 draws, seed 137), both books drawn on the same weeks.
  - **The cost:** the hedged book passes the kit's capital bar on the weekly rows (its net less the
    3-month bill on its dollars at risk above zero at t bar 2).
  - At least 100 weeks, and at least three months in which the hedge was opened and its long puts
    finished in the money, or no verdict. More than 10% of months unhedged by the coverage floor or
    an unpriced leg is no verdict. One judged arm, so no Holm.
- **Coverage floor:** an XSP chain below `storequality.meets`' floor (60% two-sided, 15 strikes a
  chain) on its entry session opens no hedge.
- **Minimum detectable effect:** about 360 weeks put 18 in the 5% tail, most from a few episodes
  (March 2020, 2022, April 2025), so the standard error of a log tail ratio is taken as item 109's
  0.12: the test detects a cut of about a fifth, the 0.80 floor. The measured standard error is reported (a licensed figure, so not here).
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** MEIC alone and the hedge alone on the kit's three bars; the
  hedge's monthly cost as a share of MEIC's credit; each year; the worst ten weeks of each book side
  by side; the stresses above; the months unhedged and why.
- **Declared limits (B11):** the hedge is marked once a day at the close and MEIC within the session,
  so a week's sum is right but an intraday low is not seen; XSP is European and cash-settled, so no
  early exercise; the hedge closes well before expiry, so no settlement is modelled; MEIC's replay
  carries its own engine's limits (item 73's). The full store holds intraday VIX on few sessions,
  so on the rest MEIC's delta band is set by the session's opening VIX from Cboe's daily file and
  does not move within the session as live's does; the sessions read each way are counted.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the full set's `SPX-60s-full.db` for MEIC and its XSP end-of-day chains (`plan` writes
  the paths, a 20-path sample and its smoke, any fetch, the study); the path ledger holds XSP
  monthlies from 60 days out in every year from 2020. The register, the Result and every result file
  stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm for the XSP backspread beside MEIC in automations, at a declared
    boundary, with its forward check.
  - **A fail or no verdict:** MEIC stays unhedged, and the monthly backspread is closed as its hedge.

```register-row
{
  "title": "MEIC's live rule with a monthly XSP 1x2 put backspread: does the hedge cut the tail more than it costs?",
  "legacy": false,
  "setup": "portfolio-caps",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "weekly",
  "measure": "per week, MEIC pm-200's replayed session net alone against the same plus one XSP 1x2 put backspread opened each month (sell the -0.25 delta put, buy two at -0.10, the monthly 40-60 days out nearest 52, closed at 21 days), marked at each close's mid, net of core's fees and the suite's slippage model; the tail as expected shortfall at 5% of weekly net over mean dollars at risk, hedged over unhedged",
  "expected": "the backspread gains on the fast falls that carry MEIC's losses, so the pair's tail per dollar at risk is a fifth smaller while its net still clears the bill",
  "sample": "one run from 2020-01-03 to the last stored session on the full store, no design part (the data starts in 2020), judged once; pm-200's sessions 2022-05-16 to 2025-06-30 were read by items 73 and 84; the hedge is new; < 100 weeks or < 3 months with the long puts in the money = no verdict; > 10% of months unhedged = no verdict",
  "rule": "RULE: splits [], tail_ratio (ES 5% of weekly net over mean at-risk, hedged over unhedged) <= 0.80 with log ratio < 0 at t >= 2 by stationary block bootstrap (block 4 weeks, 10,000 draws, seed 137), and the hedged book's capital bar at t bar 2 on the weekly rows; min 100 weeks",
  "mechanism": "a 1x2 put backspread is long twice the far put it is short once nearer, so it is long vega and long the crash for about no debit; MEIC's losses come on fast falls with rising volatility, the same weeks the backspread pays",
  "card": {
    "purpose": "Find out whether one small monthly XSP put backspread makes MEIC's worst weeks smaller for the money it ties up, without eating its income.",
    "hypothesis": "MEIC with a monthly XSP 1x2 put backspread holds a tail per dollar at risk a fifth smaller than MEIC alone, and still earns over the bill.",
    "hope": "The backspread pays on the crash weeks that hurt MEIC and costs little the rest of the time.",
    "if_pass": "A paper arm for the XSP backspread runs beside MEIC in automations, at a declared boundary with a forward check.",
    "if_fail": "MEIC stays unhedged, and the monthly backspread is closed as its hedge."
  },
  "rivals": [
    {"explanation": "a smaller book, not a hedge: adding the hedge's dollars at risk lowers the tail per dollar without hedging anything", "check": "the ratio is per dollar at risk with the hedge's own loss zone counted in it, and the worst ten weeks of each book are reported side by side"},
    {"explanation": "the hedge's own loss zone: a fall to the long strike loses on both", "check": "the tail is the pair's whole weekly net, so a week the backspread loses near its long strike counts against it"},
    {"explanation": "one crash decides it", "check": "at least three months with the long puts in the money, or no verdict; each year reported beside"},
    {"explanation": "costs: the backspread pays three spreads a month", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs and the quarter fill reported"},
    {"explanation": "the base was read before: items 73 and 84 replayed pm-200", "check": "said in the declaration; the base is live's rule unchanged, and the hedge's strikes, size and timing were set before any of this study ran"}
  ],
  "scripts": [
    "packages/backtest/scripts/meic_xsp_backspread_item137.py"
  ],
  "tests": [
    "packages/backtest/tests/test_meic_xsp_backspread_item137_script.py"
  ],
  "results": []
}
```
