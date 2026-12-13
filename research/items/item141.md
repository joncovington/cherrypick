# 141. A video's same-day SPX butterfly bracket: two flies half a straddle out at 09:45, a center fly bought cheap, all held to the close

*Source: a video's trading panel, reviewed 2026-12-13. A presenter buys three same-day SPX butterflies
a session (one above, one at, one below the market), each at about 4 : 1 or better, so that landing
one covers the other two. The presenter places them by reading gamma; the user's owner's calls of
2026-12-13 replace that read with a mechanical one, the expected-move bracket below, shown to the user
as an illustrated chain before declaring. A second owner's call the same day, made on the open
declaration before any run: the center fly's strike is fixed at 09:45 and kept all day. Declared before any price is read for it; only the store's
session ledger and the register's statuses were read.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row. The fly
studies nearest it, and why this is not a retest of any:

- **Item 3** (observation): one at-the-money iron fly sold mid-morning. Short premium at one strike;
  this is long premium at three.
- **Item 10** (failed): an iron fly sold at the prior close. Short, one strike.
- **Item 20** (failed): one with-trend SPX long fly bought twice a week at about 5 DTE. The nearest
  in kind (a long debit fly), but one fly, several days, on a trend read; this is three same-day flies
  placed by the straddle, no direction.
- **Item 40** (failed): legged flies and the whole fly bought at once, against a stop. Its fill
  finding (the whole fly at once costs less than legging) is taken here: each fly is one order.
- **Item 58** (failed): an iron fly sold at 15:55 and held to the settlement. Short, one strike.

**The sessions were read before.** Every same-day SPX session in the full store has been read by
earlier studies of other structures: item 124 judged 2020-01-02 to 2022-05-13, and items 122 and 123
(and their replays) read 2022-05-16 on. Those read 14:00 put credit spreads, not flies; nothing about
this rule was chosen from them, and its strikes, times and bar were set by the video and the user's
calls before any of this study ran.

- **Question:** does a same-day SPX bracket of three long call/put butterflies (two half a straddle
  either side of the money at 09:45, one at the 09:45 at-the-money strike bought the first minute it
  costs a fifth of its width, else at noon), all held to the settlement, earn after costs on the debit it ties up, over the
  bill and over the financed delta it carries?
- **Where the edge would live:** a long fly is cheap where the market prices little chance of the
  close landing near its body. If same-day SPX settles near the morning's spot, or near half a
  straddle away, more often than the morning's prices imply (a pin the presenter reads from gamma),
  the three flies together pay more than they cost. **What would falsify it:** the bracket's session
  net, after costs and the bill on its debit, is not above zero at t of 2, its tail bar fails, or its
  net less the financed delta is not above zero at t of 2.
- **The rule, each eligible session** (`RULE`, `ENTRY_TIME`, `CENTER_BY` and the rest in the
  script):
  - **09:45:** read the same-day chain. `k0` is the listed strike nearest spot quoting call and put
    two-sided (the lower on a tie); the straddle is their mids' sum. The offset is half the straddle
    rounded to the 5-point grid, at least 5.
  - **Outer flies, 09:45:** buy one put fly centered at `k0 - offset` and one call fly at
    `k0 + offset`, 10-point wings (+1 / -2 / +1).
  - **Center fly, 09:46 to 12:00:** its strike is fixed at 09:45: the call fly centered at `k0`,
    10-point wings, kept all day (owner's call, 2026-12-13). It is bought the first minute from 09:46
    its mid debit is at most 2.00 (a fifth of the width: 4 : 1 at mid), so it is bought as the market
    moves away from `k0` and the fly cheapens. If no minute meets it, it is bought at the same strike
    at the last minute at or before 12:00 that could price it, at its debit then.
  - **Exit:** none. All three are held to the session's settlement, cash-settled at the store's
    close.
  - A fly is priced only with all three strikes two-sided, each with a delta, and a debit above zero
    and under the width. One order a fly, never legged.
- **Eligible sessions:** each regular full session from 2020-01-02 (the full store's first) to its last
  stored session on which the store lists a same-day SPXW expiry (Mondays, Wednesdays and Fridays until
  SPX listed every day in 2022). Half days are not traded (the suite's rule). A session whose 09:45
  sample, straddle or any of the three flies cannot be priced is skipped for the bracket and counted
  by why.
- **The unit:** one session, the bracket's three flies summed: net in whole-position dollars, the
  capital held is the three debits (a long fly can lose only its debit), held one day.
- **Costs:** the broker's fees from `core.fees` (four contracts a fly, two sold; $5 a strike settled in
  the money), and the suite's slippage model as the verdict fill (an eighth of each contract's bid-ask
  from mid, `fees.slippage_dollars`). Halfway from mid to the natural fill is the declared stress,
  reported beside; mid is context.
- **Window:** one run over every eligible session from 2020-01-02 to the store's last. The data starts
  in 2020, so `RULE` splits `[]`: judged once, no design part.
- **Pass-or-fail rule** (`RULE`): the kit's three bars on the one judged arm, `bracket`, at t bar 2: the
  capital bar (net less the 3-month bill on the debit), the tail bar (the 99th-percentile one-year
  drawdown under a year of mean net, trades per year as sampled, 10,000 resamples, seed 141), and the
  delta bar (net less each fly's entry delta in index shares, financed on its own debit from its entry
  spot to the close). Fewer than 100 priced sessions, or more than 10% of eligible sessions unpriced,
  is no verdict. One judged arm, so no Holm.
- **Coverage floor:** a fly whose three strikes are not two-sided at its minute is not bought, and the
  session is unpriced for the bracket; the 10% unpriced cap above is the floor. The full store's
  same-day chains are read minute by minute, so no per-year chain floor is added.
- **Minimum detectable effect:** about 1,600 eligible sessions (three a week to 2022, five a week
  after). The test detects a mean session net of about two standard errors of the session spread; the
  spread is a licensed figure, so `planned_mde` is computed from the run and reported beside the
  verdict, not here. A no-verdict reads "no edge larger than" it.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** each fly alone (put, call, center) on the same summaries; how
  often the center was bought cheap and how often at noon; the half-to-natural fill and mid; each
  year; the neighbours (offset at 0.4 and 0.6 of the straddle, wings of 5 and 15, the center's bar at
  4 and 6), flagged a plateau or a lone peak; the sessions skipped and why.
- **Declared limits (B11):** the settlement is the store's SPX close, not the SPXW PM settlement
  print, so a close within cents of a strike can settle the other side; quotes are one-minute
  samples, so a fill between them is not seen; the center's bar reads mid, so a fly bought "cheap" is
  filled at mid plus slippage; the presenter's gamma read, partial exits and the order the flies go on
  are not modelled; the center's strike is the 09:45 one, so a fly whose market stays near it grows
  dearer as the morning passes and is often bought at its first minute or not until noon, while one the
  market leaves cheapens and meets the bar.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward check
  is declared in that change before it trades.
- **Data:** the full set's `SPX-60s-full.db` alone (quotes, spot, closes, the unlisted days), and the
  Treasury curve for the bill. No fetch. The register, the Result and every result file stay under the
  home's data directory.
- **Decides:**
  - **A pass:** a paper arm for the bracket in automations, at a declared boundary, with its forward
    check.
  - **A fail or no verdict:** the same-day three-fly bracket is closed as a mechanical rule; the
    presenter's gamma read stays untested.

```register-row
{
  "title": "A video's same-day SPX butterfly bracket: two flies half a straddle out at 09:45, a center fly bought cheap, all held to the close",
  "legacy": false,
  "setup": "fly-bracket-0dte",
  "side": "neutral",
  "structure": "butterfly",
  "window": "same-day",
  "measure": "per session, three long SPX 0DTE butterflies (10-point wings): a put fly at k0 - offset and a call fly at k0 + offset at 09:45, offset half the 09:45 at-the-money straddle on the 5-point grid, and a call fly at k0 (the 09:45 strike nearest spot, fixed all day) bought the first minute 09:46-12:00 its mid debit is at most 2.00, else at noon at the same strike; all held to the close, net of core's fees and the suite's slippage model, capital the three debits",
  "expected": "same-day SPX settles near the morning's spot or half a straddle from it more often than the morning's fly prices imply, so the three flies together earn over their debits, the bill and the financed delta",
  "sample": "one run from 2020-01-02 to the full store's last session, no design part (the data starts in 2020), judged once; every session was read before by items 122-124 for put spreads, not flies; < 100 priced sessions or > 10% unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail (seed 141, 10,000 resamples) and delta bars at t bar 2 on the bracket arm; min 100 sessions; each fly alone reported, never judged",
  "mechanism": "a long fly pays most when the settlement lands at its body and costs little when the market prices that as unlikely; three flies across the morning's expected move pay if any one lands, so the bracket wins when same-day SPX pins near spot or half a move away more often than priced",
  "card": {
    "purpose": "Find out whether buying three same-day SPX butterflies around the morning's expected move, as a video's presenter does by hand, earns after costs when placed by a fixed rule.",
    "hypothesis": "Two flies half a straddle either side of the money at 09:45 and one at the money bought when cheap, all held to the close, earn over the bill and the financed delta on the debit they tie up.",
    "hope": "One of the three lands often enough that its payout covers the other two and the costs.",
    "if_pass": "A paper arm for the bracket runs in automations, at a declared boundary with its forward check.",
    "if_fail": "The mechanical three-fly bracket is closed; the presenter's gamma read stays untested and no module changes."
  },
  "rivals": [
    {"explanation": "costs: twelve contracts a session at a slippage share of each spread can eat a debit structure's edge", "check": "every net after core's fees and the slippage model; the half-to-natural fill reported beside"},
    {"explanation": "a lucky few sessions: a fly paying many times its debit makes the mean ride on a handful of pins", "check": "the tail bar and t on the session nets; each year and each fly alone reported beside"},
    {"explanation": "direction, not pin: the bracket's small net delta earns on a trending year", "check": "the delta bar subtracts each fly's entry delta financed from its entry spot to the close"},
    {"explanation": "the sessions were read before by items 122-124", "check": "said in the declaration; those read put credit spreads at 14:00, and this rule's strikes, times and bar were set by the video and the owner's calls before any run"},
    {"explanation": "a lone peak at the declared offset, width or bar", "check": "the neighbours reported beside, flagged plateau or lone peak, never used to re-choose"}
  ],
  "scripts": [
    "packages/backtest/scripts/spx_fly_bracket_item141.py"
  ],
  "tests": [
    "packages/backtest/tests/test_spx_fly_bracket_item141_script.py"
  ],
  "results": []
}
```
