# 165. A video's skewed 45-day SPX iron condor: a 30-delta put and a 25-delta call, ten wide, entered only with VIX in its upper half, taken at a quarter of its risk

*Source: a 2026-12-16 review of a public weekly options show (notes kept local). One guest sells a
45-day SPX iron condor with a 30-delta short put and a 25-delta short call, both spreads $10 wide, and
asks for a credit of at least half the width. He takes it off at 25% of its risk, usually by 21 days
out. He does nothing when the market falls. When it rallies at the short call, he rolls the put spread
up to the new 30 delta. He trades it only when implied volatility ranks in the upper half of its year
and the market is choppy, not trending. The owner asked for the study on 2026-12-16. Declared before
any price is read for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names two rejected look-alikes:
item 145 (item 142's 16-delta monthly condor on liquid names, rolled out on its tested side at a
halfway alert) and item 156 (an SPX condor laid each Tuesday 45 days out at the expected move, held to
settlement). Items 59 and 63 (failed) held a 45-day 16-delta IWM condor to half its credit or 21 days.
None of them sells shorts this near the money, skews the put nearer than the call, takes a quarter of
the risk, gates entries on VIX's rank, or rolls the untested side on a rally. This is a retest of the
45-day condor family, said out loud. `noroll` (never rolled) and `below_gate` (the Tuesdays the gate
shut) are replayed beside, never judged, so the roll and the gate can each be read.

- **Question:** does an SPX iron condor, opened on Tuesdays 45 days out only when VIX ranks in the
  upper half of its year, with a 30-delta short put and a 25-delta short call, each $10 wide, for a
  credit of at least half the width, taken at a quarter of its risk, rolled up once on a rally and
  otherwise closed 21 days out, earn after costs on the risk it holds, over the bill and over the
  delta it carries?
- **Where the edge would live:** **the variance premium, richer when volatility is high.** Implied
  volatility above realized pays the seller. A high VIX rank is meant to catch the premium when it is
  largest, and after a spike it falls back. The 30-delta put sits in the steep part of the put skew,
  which is where the credit comes from. The guest's claim is that a sharp drop recovers within the
  cycle more often than a steady rally stops, which is why the put is nearer and the call is the side
  defended. **What would falsify it:** the arm's net, after costs and the bill on its risk, is not
  above zero at t of 2. Or the tail bar fails (shorts this near the money take full losses in a fast
  drop), or its net less the financed delta is not above zero at t of 2.
- **The rule, each Tuesday** (`RULE` and `SPEC` in the script):
  - **Entry:** the close of each Tuesday from 2020-01-07 that is a full session. A holiday Tuesday or a
    half-day Tuesday (the suite's rule) is counted and not entered.
  - **The gate:** the prior VIX close ranks at or above the 50th percentile of the 252 VIX closes
    before it (the share of those closes strictly below it, from `core.volindex`). A Tuesday below the
    gate is a rule skip, counted. VIX stands in for the guest's IV percentile of SPX.
  - **The expiry:** the SPXW Friday 45 days later, or the Thursday before it when the Friday is a
    holiday.
  - **The legs:** short the two-sided out-of-the-money put whose delta is nearest 30, long the put $10
    below it. Short the two-sided out-of-the-money call whose delta is nearest 25, long the call $10
    above it. Deltas come from each chain at r = 0, and a tie goes further from the money. The condor
    opens only for a credit at mid of at least $5.00 (half the width), else a rule skip, counted.
  - **No cap:** each condor is closed by the 21-day session, so weekly entries hold at most four.
  - **`skewed` (judged):** marked at each close's mid (an unquoted leg keeps its last). It is taken at
    the first close before the 21-day session where its profit at mid reaches a quarter of the entry
    risk. The first close before then that finds the forward at or above the short call rolls the put
    spread once: the put spread is bought back and a new $10 put spread is sold with its short nearest
    30 delta. A roll with no two-sided legs is counted and not made. Whatever is still open is closed
    at mid at the first session 21 calendar days or fewer before the expiry.
  - **`noroll` (reported beside, never judged):** the same entries and exits, never rolled.
  - **`hold` (reported beside, never judged):** the same entries, target and roll (a roll allowed up
    to the expiry), but no 21-day close: what is open at the expiry settles at SPX's official close
    (`core.volindex`'s public file), else at the expiry session's forward, counted. With neither, the
    entry has no `hold` trade, counted. The guest lets a falling market play out; this reads that.
  - **`below_gate` (reported beside, never judged):** `skewed`'s rule on the Tuesdays the gate shut.
    These are different entries from `skewed`'s, so they are set beside it and never paired.
- **Set aside, never a skip:** holiday and half-day Tuesdays, Tuesdays below the gate, and entries
  under the credit floor, each counted by why. **Unpriced (a skip):** no chain, a chain below the
  floor, no forward, or no two-sided short or wing.
- **The unit:** one condor, one contract. Net is in whole-position dollars. Risk (`bp`) is the width
  less the credit at mid. After a roll it is the larger of that and the condor's worst settlement less
  the cash it has taken in, held from entry to exit.
- **Costs:** the broker's fees from `core.fees` (four legs to open, four to close, and four more for a
  roll; `hold` pays $5 per leg settled in the money instead of a close) and the suite's slippage model on every leg opened and closed. 1.5 and 2 times the costs are
  reported beside.
- **Window:** one run from 2020-01-07 to the last Tuesday whose expiry has settled. The
  end-of-day chains start in 2020, so `RULE` splits `[]`: judged once, no design part.
- **Pass-or-fail rule** (`RULE`): the kit's capital, tail and delta bars on `skewed`'s trades. t bar 2,
  at least 100 trades, the tail at the sample's own trades a year with 10,000 resamples, seed 165; the
  99th-percentile one-year drawdown under two years of mean net (`tail.max_ratio` 2.0). More than 10%
  of eligible entries unpriced is no verdict.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% of quotes two-sided, 15
  strikes a side) is not entered and counts as unpriced.
- **Minimum detectable effect:** about 340 Tuesdays, about half of them through the gate by its
  construction, so about 170 trades if the credit floor seldom binds. Fewer than 100 is no verdict.
  The smallest mean the sample detects at t 2 depends on the spread of net, a licensed figure, so it
  is reported beside the verdict, not here.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:**
  - `noroll`, `hold` and `below_gate` on the kit's bars; `skewed`'s return on risk less `noroll`'s and
    less `hold`'s, paired by entry;
  - `skewed` by MEIC's VIX band (`volindex.MEIC_BANDS`) on the entry's prior VIX close;
  - each arm under the cost stresses;
  - how trades closed, how many were rolled, how many rolls could not be made, and why entries were
    skipped, the gate's shut Tuesdays counted apart.
- **Declared limits (B11):**
  - Daily closes only: the target and the rally check are read at the close, not intraday. Entry is at
    the close, not when the guest trades.
  - The guest's discretion is not modeled: his read of a trending or choppy market (only the VIX gate
    stands in for it), turning a late-cycle roll into an iron fly, and haggling at the fill.
  - The roll is made once a trade, and in `skewed` only before the 21-day session.
  - The 21-day close is the study's own rule: the guest is usually out by then through his target,
    and `hold` reads the trades he would have let run.
  - VIX's rank stands in for SPX's own IV percentile.
  - One contract a condor; four can be open at once.
  - The delta bar finances the entry delta only, not the extra long delta a roll adds.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** SPXW's end-of-day chains, one request per entry, entry through expiry, in the
  full set's `eod_chains.db` (kept current). VIX closes from `core.volindex`'s public file. The
  register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in automations running the skewed condor behind its VIX gate, at a
    declared boundary with its forward check.
  - **A fail or no verdict:** the skewed, gated 45-day condor is closed as a rule. The paired reads of
    the roll and the gate are noted for any later condor study.

```register-row
{
  "title": "A video's skewed 45-day SPX iron condor: a 30-delta put and a 25-delta call, ten wide, entered only with VIX in its upper half, taken at a quarter of its risk",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "weekly",
  "measure": "each Tuesday from 2020 that is a full session and whose prior VIX close ranks at or above the 50th percentile of the 252 before it, an SPXW condor at the close expiring on the Friday 45 days out: short put nearest 30 delta, short call nearest 25 delta, each $10 wide, for a credit of at least $5 at mid; taken at the first close its profit reaches a quarter of its risk, the put spread rolled once to 30 delta when the forward reaches the short call, else closed at the session 21 days out; read on net after core's fees and slippage over the width less the credit",
  "expected": "a high VIX rank marks a rich variance premium and the near-the-money put sits on the steep part of the skew, so the condor earns over the bill on its risk, over its financed delta, without a tail a year cannot earn back",
  "sample": "one run from 2020-01-07 to the last Tuesday whose expiry has settled, no split, judged once; < 100 trades = no verdict; > 10% of eligible entries unpriced = no verdict; noroll, hold and below_gate reported beside, never judged",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on skewed, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 165, tail.max_ratio 2.0 (drawdown under two years of mean net); coverage max skipped share 0.10",
  "mechanism": "implied volatility above realized pays a seller, more when VIX ranks high and then falls back; the 30-delta put collects the put skew, and rolling the put up on a rally collects again on the side that is not threatened",
  "card": {
    "purpose": "Test a condor shown on a weekly options show: an SPX condor about six weeks out, near the money and skewed toward the put, entered only when volatility is high, taken at a quarter of its risk.",
    "hypothesis": "The skewed condor, entered only when VIX ranks in the upper half of its year, earns more than the bill on the risk it holds and more than the market exposure it carries, and survives its worst year, after costs.",
    "hope": "It passes, so the suite gets a mechanical SPX condor with a volatility gate, a strike rule by delta and a clear exit.",
    "if_pass": "automations gets a paper arm running the skewed condor behind its VIX gate, at a declared boundary with its forward check.",
    "if_fail": "The skewed, gated condor is closed as a rule, and the reads of its roll and its gate are kept for later condor studies."
  },
  "rivals": [
    {"explanation": "closing at 21 days cuts the trades that would have recovered, the guest's claim for a falling market", "check": "hold, the same trades held to settlement, paired return on risk reported beside"},
    {"explanation": "the edge is only SPX's rise since 2020, carried by shorts near the money", "check": "the delta bar: net less the entry delta financed on the risk from entry to exit"},
    {"explanation": "shorts this near the money lose their full width together in a fast drop", "check": "the tail bar reads a year of the sample's trades, 10,000 resamples"},
    {"explanation": "costs: four legs in, four out and four more for a roll", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"},
    {"explanation": "the VIX gate adds nothing", "check": "below_gate, the same rule on the Tuesdays the gate shut, read on the kit's bars beside skewed"},
    {"explanation": "the roll adds nothing or costs more than it collects", "check": "noroll replayed on the same entries, paired return on risk reported beside"}
  ],
  "scripts": [
    "packages/backtest/scripts/skewed_spx_condor_item165.py"
  ],
  "tests": [
    "packages/backtest/tests/test_skewed_spx_condor_item165_script.py"
  ],
  "results": []
}
```
