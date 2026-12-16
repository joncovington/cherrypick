# 156. A video's laddered SPX iron condor: one opened each Tuesday 45 days out with its shorts at the expected move, at most four open, held to settlement

*Source: a 2026-12-15 review of a public live options show broadcast from the Cboe floor (notes kept
local). The host opens an SPX iron condor every Tuesday about 45 days out. The shorts go at that
cycle's expected move, with a $20 put spread and a narrower call spread (usually $10). No more than four
are open at once. She does not take half the credit. She holds for the full credit and buys a side back
once it is worth pennies. The owner asked for the study on 2026-12-15. Declared before any price is read
for it.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names item 145 (failed): item 142's
16-delta monthly condor on liquid names, rolled at a halfway alert against never adjusting. Items 59
and 63 (failed) held a 45-day 16-delta IWM condor to half its credit or 21 days, and a 7-day time stop
on it. Item 113 bought back a short leg on a SPY condor. None of them reads SPX, entries laddered weekly,
shorts set by the expected move, uneven widths, a cap on open condors, or holding to settlement with a
pennies buy-back. Item 59's exits are replayed beside this one (`half21`), never judged, so the host's
claim that holding beats taking half can be read.

- **Question:** does an SPX iron condor opened every Tuesday 45 days out, shorts at the expected move,
  a $20 put spread and a $10 call spread, at most four open, held to settlement with a side bought back
  at $0.20, earn after costs on the risk it holds, over the bill and over the delta it carries?
- **Where the edge would live:** **the variance premium and SPX's drift.** Implied volatility sits
  above realized on average, so strikes at a one-standard-deviation move are crossed less often than
  priced. The wider put spread leans long into SPX's upward drift. Weekly ladders spread entries over
  time, so no one day's level sets the whole book. **What would falsify it:** the arm's net, after
  costs and the bill on its risk, is not above zero at t of 2. Or the tail bar fails (a crash lands
  four put spreads at max loss together), or its net less the financed delta is not above zero at t
  of 2.
- **The rule, each Tuesday** (`RULE` and `SPEC` in the script):
  - **Entry:** the close of each Tuesday from 2020-01-07 that is a full session. A holiday Tuesday or a
    half-day Tuesday (the suite's rule) is counted and not entered.
  - **The expiry:** the SPXW Friday 45 days later, or the Thursday before it when the Friday is a
    holiday.
  - **The expected move:** the forward times the at-the-money call's implied volatility times the
    square root of calendar days to expiry over 365, from the entry chain.
  - **The legs:** short the two-sided out-of-the-money put nearest the forward less the expected
    move, long the put $20 below it. Short the two-sided call nearest the forward plus the expected
    move, long the call $10 above it. A tie goes further from the money. The condor must open for a
    credit at mid.
  - **The cap:** an entry is taken only while fewer than four earlier condors are open at that close. A
    condor stays open until it settles or both sides are bought back. An entry refused at the cap is a
    rule skip, counted.
  - **`ladder` (judged):** marked at each close's mid (an unquoted leg keeps its last). At the first close
    before the expiry where a side's vertical costs $0.20 or less at mid, that side is bought back. No
    other exit. What is open at the expiry settles at SPX's official close (`core.volindex`'s public
    file). Where that file lacks the day, it settles at the expiry session's forward, counted.
  - **`half21` (reported beside, never judged):** the same entries, taken at the first close costing
    half the credit or less before the session 21 days out, else closed there (item 59's exits).
- **Set aside, never a skip:** holiday and half-day Tuesdays, entries at the cap, and entries that do
  not open for a credit, each counted by why. **Unpriced (a skip):** no chain, a chain below the floor,
  no forward or at-the-money IV, no two-sided short or wing, or no settlement price.
- **The unit:** one condor, one contract. Net is in whole-position dollars. Risk (`bp`) is the put
  width less the credit at mid, the larger side's max loss, held from entry to exit.
- **Costs:** the broker's fees from `core.fees` (four legs to open, two per side bought back, $5 per
  leg settled in the money) and the suite's slippage model on every leg opened and closed. 1.5 and 2
  times the costs are reported beside.
- **Window:** one run from 2020-01-07 to the last Tuesday whose expiry has settled. The end-of-day
  chains start in 2020, so `RULE` splits `[]`: judged once, no design part.
- **Pass-or-fail rule** (`RULE`): the kit's capital, tail and delta bars on `ladder`'s trades. t bar 2,
  at least 100 trades, the tail at the sample's own trades a year with 10,000 resamples, seed 156; the 99th-percentile one-year drawdown under two years of mean net.
  More than 10% of eligible entries unpriced is no verdict.
- **Coverage floor:** an entry chain below `storequality.meets`' floor (60% of quotes two-sided, 15
  strikes a side) is not entered and counts as unpriced.
- **Minimum detectable effect:** about 340 Tuesdays, cut by the cap to well over 100 trades. The
  smallest mean the sample detects at t 2 depends on the spread of net, a licensed figure, so it is
  reported beside the verdict, not here.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:**
  - `half21` on the kit's bars, and `ladder`'s return on risk less `half21`'s, paired by entry;
  - `ladder` by MEIC's VIX band (`volindex.MEIC_BANDS`) on the entry's prior VIX close;
  - each arm under the cost stresses;
  - how trades closed, sides bought back, which settlement price was used, and why entries were skipped.
- **Declared limits (B11):**
  - Daily closes only: the buy-back is checked at the close, not intraday, and the entry is at the
    close, not when the host trades.
  - The host's discretion is not modeled: moving the put strike up in a falling market, a wider call
    spread on some weeks, a choice of end-of-month or quarter expiries, rolling a tested put spread
    out, and closing a loser near 10 days.
  - One contract a condor; the cap counts condors, not dollars of risk.
  - The expected move is computed from the chain's at-the-money IV, not the broker's figure.
  - Forward and deltas come from each chain at r = 0.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward
  check is declared in that change before it trades.
- **Data:** SPXW's end-of-day chains, one request per entry, entry through expiry, in the full set's
  `eod_chains.db` (kept current). Settlement from the public SPX close file. The register, the Result
  and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm in automations running the laddered condor, at a declared boundary with
    its forward check.
  - **A fail or no verdict:** the laddered SPX condor is closed as a rule, and the paired read against
    `half21` is noted for any later condor exit study.

```register-row
{
  "title": "A video's laddered SPX iron condor: one opened each Tuesday 45 days out with its shorts at the expected move, at most four open, held to settlement",
  "legacy": false,
  "setup": "variance-premium",
  "side": "neutral",
  "structure": "iron-condor",
  "window": "weekly",
  "measure": "each Tuesday from 2020 that is a full session, an SPXW condor at the close expiring on the Friday 45 days out: shorts nearest the forward less and plus the expected move from the at-the-money IV, a $20 put spread and a $10 call spread, taken only while fewer than four are open; a side bought back at the first close its vertical costs $0.20 or less at mid, the rest settled at SPX's official close; read on net after core's fees and slippage over the put width less the credit",
  "expected": "strikes at the expected move are crossed less often than priced and the wider put spread leans into SPX's drift, so the laddered condor earns over the bill on its risk, over its financed delta, without a tail a year cannot earn back",
  "sample": "one run from 2020-01-07 to the last Tuesday whose expiry has settled, no split, judged once; < 100 trades = no verdict; > 10% of eligible entries unpriced = no verdict; item 59's exits on the same entries reported beside, never judged",
  "rule": "RULE: splits [], the kit's capital, tail and delta bars on ladder, t bar 2, min 100 trades, tail a year at the sample's rate, 10,000 resamples, seed 156, drawdown under two years of mean net; coverage max skipped share 0.10",
  "mechanism": "implied volatility above realized pays a seller whose shorts sit at the one-standard-deviation move; weekly entries spread the timing, the cap bounds the book, and holding to settlement keeps the whole credit on the trades that never come close",
  "card": {
    "purpose": "Test a condor routine shown on a live options show: a new SPX condor every Tuesday about six weeks out at the expected move, at most four open, held to the end.",
    "hypothesis": "The laddered condor earns more than the bill on the risk it holds, more than the market exposure it carries, and survives its worst year, after costs.",
    "hope": "It passes, so the suite gets a mechanical SPX condor ladder with a clear entry day, strike rule and cap.",
    "if_pass": "automations gets a paper arm running the laddered SPX condor, at a declared boundary with its forward check.",
    "if_fail": "The laddered SPX condor is closed as a rule, and the comparison with taking half the credit is kept for later condor exit studies."
  },
  "rivals": [
    {"explanation": "the edge is only SPX's rise since 2020, carried by the wider put spread", "check": "the delta bar: net less the entry delta financed on the risk from entry to exit"},
    {"explanation": "four put spreads at max loss together in a crash erase years of credit", "check": "the tail bar reads a year of the sample's trades, 10,000 resamples"},
    {"explanation": "costs: four legs, a buy-back and settlement fees", "check": "every net after core's fees and slippage; 1.5 and 2 times the costs reported"},
    {"explanation": "the result is one VIX regime", "check": "ladder reported by MEIC's VIX band on the entry's prior close"},
    {"explanation": "holding to settlement is no better than item 59's half the credit or 21 days", "check": "half21 replayed on the same entries, paired return on risk reported beside"}
  ],
  "scripts": [
    "packages/backtest/scripts/laddered_spx_condor_item156.py"
  ],
  "tests": [
    "packages/backtest/tests/test_laddered_spx_condor_item156_script.py"
  ],
  "results": []
}
```
