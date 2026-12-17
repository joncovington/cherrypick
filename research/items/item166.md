# 166. A weekly SPY double calendar at one expected move, entered only when VIX closed below VIX3M

*Source: the user, 2026-12-12, among the long-vega structures to pair with short-vega books; held for
ThetaData Standard. The owner's calls of 2026-12-17: weekly, one expected move either side, the same
schedule as item 164, judged on the kit's bars with the unfiltered calendar reported beside as the
control. Declared before any price is read for it; only the calendar and Cboe's public VIX and
VIX3M closes were read.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names none rejected. **Item 99**
read a double calendar across earnings reports on single names, not SPY and not weekly. **Item 143**
read exits for a monthly at-the-money call calendar. **Item 91** read a 60/90-day SPY call calendar.
**Item 161** and the retired contango module read the VIX/VIX3M term structure as a signal for
volatility funds, not for SPY options. No study has read a SPY double calendar or this filter on one.

- **Question:** does a weekly SPY double calendar, opened only in weeks whose prior session closed
  with VIX below VIX3M, earn over the bill on its debit, with a tail the kit accepts?
- **Where the edge would live:** in contango, near-dated implied volatility sits below the longer
  dates and realized moves are usually small, so the short weekly legs decay faster than the back
  month's while SPY stays inside one expected move. **What would falsify it:** the filtered weeks'
  net less the bill is not above zero at t 2 (the short legs' decay does not pay for the back month,
  the costs of four legs a week, and the weeks SPY moves past a strike), or one bad stretch costs
  more than two years of mean net.
- **The trade:** each week, at the close of its first full session (a holiday or an early close
  skipped to the next), on the week's last expiry (Friday, or Thursday when Friday is a holiday):
  - **Strikes:** the expected move is the front's at-the-money straddle at mid (the strike nearest
    the parity forward, both sides two-sided); the put strike is the listed strike nearest the
    forward less it, the call strike the one nearest the forward plus it (the lower on a tie).
  - **Legs:** sell the week's put and call at those strikes, buy the same strikes on the standard
    monthly 21 to 56 days out, nearest 35 (the earlier on a tie; 35 days wide, so every week has one).
  - **Exit:** at the week's expiry close, the front legs settle at intrinsic off the closing parity
    forward and the back legs are sold at mid.
  - **Dollars at risk:** the debit.
- **The filter:** a week is taken in `contango` when the session before its entry closed with VIX
  below VIX3M, both from Cboe's public daily files. A week with either close missing is not taken,
  and is counted.
- **Arms:** `contango`, judged; `always`, every week, reported beside as the control, never judged.
- **Costs:** the broker's fees from `core.fees` and the suite's slippage model as the verdict fill (an
  eighth of each leg's bid-ask from mid); no fee at expiry. 1.5 and 2 times the costs reported beside.
- **Window:** one run from 2020-01-02 (the first week the full set's SPY chains reach) to the last
  week that has expired. The data starts in 2020, so there is no design part: splits `[]`, judged
  once.
- **Pass-or-fail rule** (`RULE` in the script): the kit's bars on `contango`'s weekly rows:
  - **Capital:** net less the 3-month bill on the debit above zero at t of at least 2.
  - **Tail:** the worst year's loss no more than two years of mean net (`tail.max_ratio` 2.0), by
    the kit's sample bootstrap (10,000 draws, seed 166).
  - No delta bar: the legs sit one expected move either side of the forward, so the position opens
    near flat.
  - At least 100 weeks, or no verdict. One judged arm, so no Holm.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% two-sided, 15 strikes a
  side) opens nothing that week. More than 10% of the filtered weeks skipped (below the floor, a leg
  one-sided, no exit quote) is no verdict.
- **Minimum detectable effect:** about 350 weeks from 2020, most of them in contango, so about 250
  judged; at t 2 the test detects a mean weekly excess of about an eighth of the weekly net's standard
  deviation.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** `always` on the kit's report, the filtered arm at 1.5 and 2
  times the costs, each arm's mean debit and win share, the long run by year, the weeks skipped and
  why, and how many weeks read contango, backwardation or no reading.
- **Declared limits (B11):** read at the entry and expiry closes only, so a week's path is not seen;
  SPY is American and settles in shares, so an early assignment of a short leg is not modelled, and
  settlement is at intrinsic off the closing forward, not the official close; a debit over the
  user's $300 cap is taken and counted in the mean debit, not refused.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** the SPY end-of-day chains, two paths a week (the week's expiry and the back monthly, from
  the entry through the week's expiry), written by `plan`; a 20-path sample and its smoke, the fetch,
  the study. Cboe's VIX and VIX3M daily files (public). The register, the Result and every result file
  stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in automations for the weekly SPY double calendar in contango, at a
    declared boundary, with its forward check; then its pairing with a short-vega book is a new item.
  - **A fail or no verdict:** the weekly SPY double calendar is closed, filtered or not.

```register-row
{
  "title": "A weekly SPY double calendar at one expected move, entered only when VIX closed below VIX3M",
  "legacy": false,
  "setup": "term-structure",
  "side": "neutral",
  "structure": "double-calendar",
  "window": "weekly",
  "measure": "per week, a SPY double calendar opened at the close of the week's first full session: the week's put and call sold at the strikes nearest the forward less and plus the front's at-the-money straddle, the same strikes bought on the monthly 21-56 days out nearest 35; front legs settled at intrinsic and back legs sold at mid at the week's expiry close; net of core's fees and the suite's slippage model, over the debit",
  "expected": "in contango the short weekly legs decay faster than the back month while SPY stays inside one expected move, so the filtered weeks earn over the bill on the debit",
  "sample": "one run from 2020-01-02 to the last expired week on the full set's SPY end-of-day chains, no design part (the data starts in 2020), judged once; weeks whose prior session closed with VIX below VIX3M; < 100 weeks or > 10% of them skipped = no verdict",
  "rule": "RULE: splits [], the kit's capital bar at t 2 on the debit and its tail bar (max ratio 2.0, sample bootstrap 10,000 draws, seed 166), no delta bar; min 100 weeks; coverage 10%",
  "mechanism": "a double calendar is long the back month's volatility and short the front's time decay; in contango the front's implied volatility is low against the back's and realized moves are small, so the short legs usually expire inside the strikes while the back legs keep their value",
  "card": {
    "purpose": "Find out whether a weekly SPY double calendar earns its debit in the weeks the VIX curve is in contango.",
    "hypothesis": "A weekly SPY double calendar at one expected move, taken only after VIX closed below VIX3M, earns over the bill on its debit with a tail the kit accepts.",
    "hope": "The short weekly legs decay inside the strikes most contango weeks while the back month holds its value.",
    "if_pass": "A paper arm for the weekly SPY double calendar in contango runs in automations, at a declared boundary with a forward check, and its pairing with a short-vega book becomes a new item.",
    "if_fail": "The weekly SPY double calendar is closed, filtered or not."
  },
  "rivals": [
    {"explanation": "the filter does nothing: any week would do as well", "check": "the unfiltered `always` arm is reported beside on the same weeks"},
    {"explanation": "costs: four legs a week", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"},
    {"explanation": "one quiet stretch carries it", "check": "the tail bar, and the long run reported by year"},
    {"explanation": "settlement at the closing forward flatters the front legs", "check": "declared as a limit; the front legs' intrinsic is read off the expiry close's own parity forward"}
  ],
  "scripts": [
    "packages/backtest/scripts/spy_double_calendar_item166.py"
  ],
  "tests": [
    "packages/backtest/tests/test_spy_double_calendar_item166_script.py"
  ],
  "results": []
}
```
