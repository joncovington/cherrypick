# 147. Item 146's weekly super bull held to settlement, only after a VIX close above 25, judged on the weeks 146 never read

*Source: the user, 2026-12-13, after item 146 came back no verdict. Item 146's IV split (by MEIC's VIX
band, reported beside, never judged) showed its `hold` arm earning only in the high and crisis bands,
above a prior VIX close of 25. The user asked for that version as a retest, to be run once they have
ThetaData's Options Standard tier again.*

**A retest, said out loud.** The filter was chosen after reading item 146's weeks, so those weeks
cannot judge it. This study judges only weeks item 146 never read: those entering before 2020-01-03,
its first week. Today's stores start in 2020, so on them the judged part is empty and the run is no
verdict. The study waits for a Standard fetch that carries the stores back before 2020. Its declaration
PR stays unmerged until then, because a merged declaration queues itself. The weeks from 2020-01-03 on
are replayed with the same rule and reported beside, never judged.

**Look-alikes.** `cherrypick hypotheses --similar` names no rejected row. Item 146 (no verdict) is the
source. Item 74 (failed) is the same structure on stocks. Item 124 (failed) filtered a same-day put
spread on a prior VIX close above 18; a different structure and tenor.

- **Question:** on weeks item 146 never read, does its `hold` arm earn after costs over the bill and
  over the financed delta, when taken only after a prior Cboe VIX close above 25?
- **Where the edge would live:** **put skew when fear is high.** With VIX above 25, the put spread at
  last week's low is sold at its richest, and the credit pays for the call spread with room left over.
  Fearful markets also tend to bounce within a week. Against it: weeks with a high VIX are the ones
  that keep falling, and the short put spread takes its full loss there. **What would falsify it:** net
  after costs and the bill is not above zero at t of 2, the tail bar fails, or net less the financed
  delta is not above zero at t of 2.
- **The rule:** item 146's `hold` arm, unchanged. Its script is loaded and called, never copied: the
  week's last full session at 15:45, the put spread at the week's low and the call spread ending at
  its high, entered only for a credit, held to cash settlement. Added: the entry session's prior Cboe
  VIX close must be above 25. A week at or below it, or with no prior close, is set aside and counted.
- **Window:** every week the stores hold, from the near store's first session to the last week the
  same-day store has settled. **Judged:** the weeks entering before 2020-01-03, read once (`splits: []`).
  **Reported beside:** the weeks from 2020-01-03 on, which item 146 read.
- **The unit, costs and fills:** as item 146. One week, one position, in whole-position dollars. The
  capital is the put width less the credit. The verdict fill is mid plus the suite's slippage model,
  with core's fees. Halfway to the natural fill is the stress, and mid is context.
- **Pass-or-fail rule** (`RULE`): the kit's three bars on `hold` at t bar 2.
  - **Capital bar:** net less the 3-month bill on the buying power.
  - **Tail bar:** the 99th-percentile one-year drawdown under two years of mean net (the bar for
    declarations from item 147 on, set before this item was run), with trades per year as sampled,
    10,000 resamples and seed 147.
  - **Delta bar:** net less the entry delta financed on the buying power.
  - Fewer than 100 judged weeks, or more than 10% of the judged weeks unpriced, is no verdict. One
    judged arm, so no Holm.
- **Coverage floor:** the 10% unpriced cap above.
- **Minimum detectable effect:** weeks with VIX above 25 are uncommon outside crises. How many the
  pre-2020 history holds depends on how far back Standard's SPX history reaches. `planned_mde` is
  computed from the run and reported beside. A run under 100 judged weeks is no verdict, said as "no
  edge larger than" that figure.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:** the weeks item 146 read (from 2020-01-03); the half-to-natural
  fill and mid; each judged year; call spreads 15 and 20 wide; the mean prior VIX close of the judged
  weeks; the weeks set aside and skipped, and why.
- **Declared limits (B11):** item 146's: the store's close as the settlement, the range from
  five-minute parity forwards, and the nearest listed strikes. The judged weeks are older than any
  week item 146 read, so they test whether the pattern holds across market eras as well as on new data.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward check
  is declared in that change before it trades.
- **Data:** item 146's stores, `SPX-near-1m.db` and `SPX-60s-full.db`, once a Standard fetch has
  carried them before 2020. Also Cboe's VIX closes and the Treasury curve. The register, the Result and
  every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm for the weekly super bull in automations, taken only after a VIX close
    above 25, at a declared boundary, with its forward check.
  - **A fail or no verdict:** the VIX-filtered weekly super bull is closed, beside items 74 and 146.

```register-row
{
  "title": "Item 146's weekly super bull held to settlement, only after a VIX close above 25, judged on the weeks 146 never read",
  "legacy": false,
  "setup": "super-bull-weekly-range-vix25",
  "side": "bullish",
  "structure": "super bull",
  "window": "weekly",
  "measure": "per week, item 146's hold arm unchanged (its script called): on the week's last full session at 15:45 on next week's SPXW weekly, the put spread at the week's low and the call spread ending at its high, entered only for a credit, held to the cash settlement; taken only when the entry session's prior Cboe VIX close is above 25; net of core's fees and the suite's slippage model, capital the put width less the credit",
  "expected": "with VIX above 25, put skew pays enough credit that the weekly super bull earns over the bill and the financed delta on weeks item 146 never read",
  "sample": "a retest: judged only on weeks entering before 2020-01-03 (item 146's first week), once a Standard fetch carries the stores there, read once; the weeks from 2020-01-03 on are reported beside, never judged; < 100 judged weeks or > 10% unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail (seed 147, 10,000 resamples, two years of mean net) and delta bars at t bar 2 on hold over the judged weeks; min 100 weeks",
  "mechanism": "when fear is high the put spread at last week's low is sold at its richest skew, paying for the call spread with credit to spare, and fearful markets tend to bounce within a week",
  "card": {
    "purpose": "Find out whether item 146's weekly super bull works when taken only after a VIX close above 25, on older weeks that played no part in choosing that filter.",
    "hypothesis": "Held to settlement and taken only after a VIX close above 25, the weekly super bull earns over the bill and the financed delta on weeks before 2020.",
    "hope": "The rich put skew of fearful weeks pays for the losing weeks, in an era the filter was not chosen from.",
    "if_pass": "A paper arm for the weekly super bull, taken only after a VIX close above 25, runs in automations at a declared boundary with its forward check.",
    "if_fail": "The VIX-filtered weekly super bull is closed beside items 74 and 146; no module changes."
  },
  "rivals": [
    {"explanation": "the filter was fitted to item 146's weeks", "check": "judged only on weeks item 146 never read; its weeks reported beside, never judged"},
    {"explanation": "a few crisis weeks decide it", "check": "the tail bar and t on the weekly nets; each year reported beside"},
    {"explanation": "drift, not skew", "check": "the delta bar subtracts the entry delta financed on the same buying power"},
    {"explanation": "costs eat a small credit", "check": "every net after core's fees and the slippage model; the half-to-natural fill reported beside"}
  ],
  "scripts": [
    "packages/backtest/scripts/spx_weekly_super_bull_vix25_item147.py"
  ],
  "tests": [
    "packages/backtest/tests/test_spx_weekly_super_bull_vix25_item147_script.py"
  ],
  "results": []
}
```
