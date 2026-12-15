# 118. The flyagonal: a call broken-wing butterfly above SPX and a put diagonal below it across a weekend, out at a quarter of its risk

*Source: Steve Ganz on Theta LIVE, 2026-11-30 (https://www.youtube.com/live/VbpSmw959u0), with his
earlier flyagonal videos (https://youtu.be/y_7vCLAcc9c, https://youtu.be/OQj-AWM4Pkk) and Karl Domm's
rebuild of it (https://youtu.be/Bv50uf9sJ-Y), reviewed by the user 2026-12-06. Declared here before any
replay reads it.*

**What was seen first, said out loud.** Only the videos and one Friday's broker quotes, read in chat
on 2026-12-06 to price a single example (2026-12-04's close, after the window ends). No stored history
has been read for this question, so both parts of the window are unseen. His claims, none of them
ours: a high win rate and a large first-year return from 2025-05, then a deep drawdown from the
April rally, and a student's no-adjustment backtest from 2020 that he says broadly agreed.

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names items 35 (the bwb module's put
broken-wing butterfly, weekly), 38 and 91 (weekly calendars), 52 (diagonals across a report) and 54
(the front/back IV ratio), all failed; item 20 (a weekly fly bought with the trend) failed too. None
held a call butterfly above spot and a put diagonal below it as one position, and none crossed a
weekend with the diagonal. So this is a new structure, not a retest. Its butterfly half is close to
item 35's on the other side of spot, which is why rival 3 is checked.

**The trade, as he placed it on 2026-11-30.** SPY at 732.12, eleven days to the short expiry: buy the
734 call, sell two 740 calls, buy the 747 call (Friday Dec 11); sell the 726 put on the Friday, buy
the 725 put on the Monday after (Dec 14). The short calls showed a delta of +0.39 and the short put
-0.40. He takes profit at a quarter of the platform's maximum loss, does not stop, and adjusts by
hand about a third of the time; the strikes that day came from an AI search over many variations.
His stated rule of thumb (wings of 40 and 50-60 points, strikes 10-20 points either side) and his
2025 version (the short put about 3% below, the long at twice the days) are each a different
placement; the user chose the placed trade as the one to judge, by delta, on 2026-12-06.

- **Question:** does the flyagonal as he placed it, opened every week at the same tenor, earn more
  than the bill on the risk it holds, beyond its own delta, after costs?
- **Where the edge would live:** a **risk premium** in two pieces. The butterfly's two short calls
  sell short-dated variance a little above spot, where it is paid for on average. The diagonal sells
  the Friday put and buys the Monday put one strike lower, a weekend apart, which pays only if the
  near expiry is priced richer than the weekend it spans. The quarter-of-risk target and the time
  exit are payoff shaping, measured against holding (rival 4), never counted as the edge.
- **The arm, `placed`:** SPX on SPXW, one unit a week.
  - Entry: the week's first session (Monday, or the next session that week when the Monday is a
    holiday or an early close), at the 12:30 ET bar.
  - Short expiry: the following week's weekly expiry (the Friday eleven days out, or the Thursday
    before a Friday holiday). Long expiry: the next session's expiry after it. A week whose short or
    long expiry falls on an early close is not entered (half days are not traded).
  - Strikes, from the short expiry's chain at the entry bar: two short calls at the call whose delta
    is nearest +0.39, one long call 0.82% of spot below them and one 0.96% above (his 6 and 7 SPY
    points as shares of spot), each the listed strike nearest; one short put at the put whose delta
    is nearest -0.40; one long put on the long expiry 0.14% of spot below it (his one SPY point),
    the listed strike nearest and under the short.
  - Exit: at the first five-minute bar after entry where closing it nets at least a quarter of its
    maximum loss; otherwise at the 15:45 bar three sessions before the short expiry (fifteen minutes
    before an early close), or the first later bar that prices every leg.
  - Maximum loss: the position's worst value at the short expiry with the long put at its intrinsic
    value, less the entry cost. It is both the target's base and the buying power the bars read.
  - Fill: mid with core's slippage (`fees.slippage_dollars`, the SPX verdict fill), core's fee
    schedule; working and mid reported beside it.
- **Windows as a split on one run:** entries 2020-01-06 to 2026-11-02, each week's short expiry on or
  before 2026-11-16 (the stores' last session as declared), cut at 2025-07-01: design before it,
  holdout from it, read only after a design pass. The stores: the full set's SPXW near part (1-7 days
  out, read on the five-minute grid) and middle part (8-90 days out), refreshed nightly; no fetch.
- **The rule, the kit's three bars** (`RULE` in the script): capital (net less the bill on the maximum
  loss held) and delta (net less the entry delta financed on the same capital), each with t at least
  2.0; tail (the 99th-percentile one-year drawdown under a year of mean net, the sample's own trades
  per year, 10,000 resamples, seed 118). The design part needs at least 150 trades, the holdout 40, or
  no verdict. A pass needs every bar in the design part, then in the holdout.
- **Coverage floor:** every leg two-sided at the entry bar, or the week is unpriced; a part where more
  than a tenth of its planned weeks are unpriced is no verdict, said so.
- **Reported, never judged** (each on the same weeks as the judged trade, over the parts the verdict
  read):
  - the working and mid fills; fees and slippage at 1.5x and 2x (`cost_stress`);
  - neighbours: the short calls at +0.34 and +0.44, the short put at -0.35 and -0.45, flagged a
    plateau or a lone peak; the placed trade by share of spot rather than delta;
  - `no_weekend` (the long put on the Friday, a vertical), `no_target` (held to the time exit) and a
    target of a tenth of risk (his 2025 rule), each as a paired difference;
  - the weeks SPX rose and fell, and the third with the smallest and the largest move, apart;
  - how many closed at the target, the year-by-year long run, and the minimum detectable effect.
- **Rival explanations, each with its check:**
  1. *Upward drift:* the butterfly sits above spot, so a rising sample pays it. **Check:** the delta
     bar, and the up and down weeks reported apart; a pass carried by up weeks alone is said so.
  2. *Calm markets:* short variance pays while moves are small and gives it back in a fast one.
     **Check:** the tail bar, and the largest third of moves reported; his own losses came in the
     April rally.
  3. *It is item 35 again:* a short-dated broken-wing butterfly already failed at real quotes.
     **Check:** `no_weekend` takes the diagonal's weekend out, and the neighbours move the calls; a
     pass that lives only in the butterfly is said so.
  4. *The target makes the win rate, not the money:* **Check:** `no_target` on the same weeks; the
     verdict reads net, never wins.
  5. *Chosen from his best trade and his best year:* the shape is read off one trade placed in a
     calm, rising stretch. **Check:** the design window is mostly before he traded it live; the
     holdout overlaps his live record and is read only after a design pass.
- **Declared limits:**
  - No adjustments and no AI strike search; his live trades did both, so this tests the unmanaged
    rule, as the student's backtest did.
  - Delta comes from the store's delta column at the entry bar. The stores hold no underlying, so
    spot is the short expiry's put-call parity forward at the bar. It sits above spot by the carry to
    that expiry (rates less dividends), more since rates rose; the wings and the out-of-the-money test
    are measured from it, and the move is forward to forward on one expiry, so the carry mostly
    cancels there.
  - Bars are five minutes apart; a target crossed between two is taken at the next, at that bar's
    price.
  - The stores keep a band of strikes around the money (the near part narrower than the middle).
    After entry, a long leg past the far out-of-the-money end of the bar's listed strikes is sold at
    nothing; a missing short leg leaves the bar unpriced. A week no bar prices before the short
    expiry's session is unpriced and counted against the coverage floor.
  - The maximum loss takes the Monday put at its intrinsic value, so it overstates the loss a little;
    the capital bar's bill and the target's base are both on that overstated figure.
  - Two positions overlap from the second week's Monday to the first's Tuesday exit; each trade
    carries its own buying power.
  - The holdout is one underlying's short window; the name split does not apply. The study sizes
    nothing, so no maximum size is reported. No input reflects only today's state.
- **Minimum detectable effect:** computed from the design part's spread of net beyond delta and
  stated beside the verdict, so a no verdict reads "no edge larger than X".
- **Data and results:** `packages/backtest/scripts/flyagonal_item118.py`, its chain (plan, smoke,
  study) queued by the research queue once this merges. Licensed: results stay under
  `~/.cherrypick/data/backtest/results/research/item118/`, and this plan records the verdict without
  figures.
- **Decides:**
  - **A fail or no verdict:** the flyagonal as placed, unmanaged, has no edge at this tenor; nothing
    is built. Whether his adjustments carry it stays untested, and a strike and tenor sweep is a new
    item only if a neighbour reads clearly better, said out loud as a search.
  - **A pass in both parts:** the structure earns beyond its delta and the bill. Next is a new item
    for a paper arm (a module or an automation) with its forward check declared before it trades;
    nothing trades from this result alone.

```register-row
{
  "title": "The flyagonal: a call broken-wing butterfly above SPX and a put diagonal below it across a weekend, out at a quarter of its risk",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "broken-wing-butterfly",
  "window": "weekly",
  "measure": "per week, the net of one SPXW flyagonal opened at the week's first session at 12:30 ET: two short calls at delta +0.39 with long calls 0.82% of spot below and 0.96% above on the Friday eleven days out, a short put at delta -0.40 on that Friday and a long put 0.14% of spot lower on the next session's expiry; closed at the first five-minute bar netting a quarter of its maximum loss, else at 15:45 three sessions before the short expiry; mid plus core's slippage and fees",
  "expected": "net beyond the bill on its maximum loss and beyond its financed entry delta, with a tail inside the bar",
  "sample": "entries 2020-01-06..2026-11-02 (short expiries by 2026-11-16) over the full set's SPXW near and middle stores, one run cut at 2025-07-01; design >= 150 trades, holdout >= 40, read only after a design pass; unseen for this question; weeks unpriced above a tenth of a part = no verdict",
  "rule": "The kit's three bars (capital and delta t >= 2.0, tail at the 99th percentile, 10,000 resamples, seed 118) in the design part, then the holdout. Reported, never judged: working and mid fills, cost stress, call and put delta neighbours, placement by share of spot, no weekend, no target, a tenth-of-risk target, up and down weeks, quiet and large moves, the long run, the MDE",
  "mechanism": "the butterfly's short calls sell short-dated variance just above spot, and the diagonal sells the Friday put against the Monday put a weekend later; both are paid only if implied variance runs above what the week realises",
  "card": {
    "purpose": "Test a popular two-part SPX income trade, a call broken-wing butterfly above the market with a put diagonal below it, exactly as its author placed it, opened weekly and left unmanaged.",
    "hypothesis": "The short calls and the weekend diagonal collect more premium than the moves they live through cost, so the trade earns more than Treasury bills on its risk, beyond its small delta, after fees and slippage.",
    "hope": "A steady weekly income trade on SPX that holds up outside the calm stretch its author first traded it in.",
    "if_pass": "Declare a paper arm for it, in a module or an automation, with its forward check written before it trades.",
    "if_fail": "Nothing is built; the unmanaged flyagonal joins the failed butterflies and calendars, and only a clearly better neighbour would justify a further search."
  },
  "rivals": [
    {
      "explanation": "upward drift pays a butterfly above spot",
      "check": "the delta bar, and up and down weeks reported apart"
    },
    {
      "explanation": "calm markets pay short variance and a fast move takes it back",
      "check": "the tail bar, and the largest third of moves reported"
    },
    {
      "explanation": "it is item 35's failed broken-wing butterfly again",
      "check": "no_weekend and the call-delta neighbours reported on the same weeks"
    },
    {
      "explanation": "the target makes the win rate, not the money",
      "check": "no_target on the same weeks; the verdict reads net only"
    },
    {
      "explanation": "the shape was read off one trade in a calm, rising stretch",
      "check": "a design window mostly before his live trading, then the holdout only after a design pass"
    }
  ],
  "scripts": [
    "packages/backtest/scripts/flyagonal_item118.py"
  ],
  "tests": [
    "packages/backtest/tests/test_flyagonal_item118_script.py"
  ],
  "retest": null,
  "retest_note": "A pass declares no forward check: it leads to a new item declaring a paper arm, which carries its own.",
  "results": []
}
```
