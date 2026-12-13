# 146. A video's SPX weekly super bull: a put spread at last week's low pays for a call spread ending at its high, held to settlement or stopped at half its max loss

*Source: a public options-education video the user shared on 2026-12-13, the third of a series on
managing the "super bull". The presenter sells an SPX put spread to pay for a call spread one week
out, both $10 wide. The put spread sits at the prior week's low and the call spread ends at its high.
He enters only for a credit and holds to cash settlement. If the max loss is more than the account can
take, he closes at about 20% to 50% of it. The user asked for this as a study, with the result reported
by implied volatility (an IV split). The transcript was read in scratch and deleted after this was
written; notes stay under the home's video reviews. Declared before any price is read for it. Only the
stores' session ledger was read: which weekdays the same-day store holds spot.*

**Look-alikes, said out loud.** `cherrypick hypotheses --similar` names no rejected row. The nearest
studies, and why this is not a retest of either:

- **Item 74** (failed): the super bull on single stocks, 35 to 52 days out, its strikes set by delta.
  It was judged against the same delta financed on the same capital. Same structure, but on stocks and
  a month out. This study uses SPX one week out, strikes set by the prior week's range, entered only
  for a credit, with a stop. Item 74's fail is the prior.
- **Item 104** (failed): a put spread paying for a year-long call on 3x leveraged funds, timed by a
  checklist. Same family, different tenor, underlying and entry.

- **Question:** does an SPX weekly super bull earn after costs on the buying power it ties up, over the
  bill and over the financed delta it carries? The super bull here is a $10 put spread sold at the
  prior week's low, paying for a $10 call spread that ends at the prior week's high. It opens only for a
  credit, at the week's last full session at 15:45, and expires on the next week's Friday SPXW. The
  question is asked holding to cash settlement and with a stop at half the max loss.
- **Where the edge would live:** **put skew and drift.** The short put is sold at a richer implied
  volatility than the call spread is bought at, so the credit pays for upside the market prices as
  unlikely. SPX's upward drift lands the call spread more often than the put spread. The prior week's
  range acts as support and resistance, so the put spread sits where the market has just turned.
  Against it, item 74 and the short put spread studies (14 to 16, 122 to 124) found the short half had
  no edge after costs. **What would falsify it:** either arm's net, after costs and the bill on its
  buying power, is not above zero at t of 2. Or its tail bar fails, or its net less the financed delta
  is not above zero at t of 2, or Holm across the two arms refuses it.
- **The rule, each week** (`RULE`, `ENTRY_BAR` and the rest in the script):
  - **Entry:** the week's last regular full session, at the 15:45 bar of the full set's near store
    (one-minute bars, read on the five-minute grid). The expiry is the next week's SPXW weekly (its
    Friday, or the trading day before if the Friday is a holiday), at most seven calendar days out.
  - **The week's range:** the highest and lowest spot of its full sessions through the entry bar. Each
    bar's spot is the put-call parity forward of the nearest expiry the near store holds that session,
    on the five-minute grid. The stores hold no underlying column.
  - **The legs:** short the two-sided put nearest the week's low and long the put 10 below it. Short the
    two-sided call nearest the week's high and long the call 10 below it, so the call spread ends at the
    high. The short put must sit below spot and the long call above it.
  - **Credit only:** the four legs must open for a credit after the verdict fill's fee and slippage.
  - **`hold`:** all four legs to the expiry's cash settlement at the stored SPX close.
  - **`stop50`:** the same entry. It is closed at the first five-minute bar after entry where the mark
    at mid has lost half the max loss, filled at that bar. The max loss is the put width less the credit
    at mid. The expiry day is watched from the same-day store, and half days are not watched (the
    suite's rule). With no stop it settles as `hold` does.
- **Set aside, never a skip:** a week with no full session, a week whose expiry is more than seven days
  from entry (Good Friday weeks), and a week whose expiry is a half day. Also a week whose range does
  not straddle spot at entry, and a week that does not open for a credit. Each is counted by why.
  **Unpriced (a skip):** a week whose range, entry spot, any leg at entry or settlement close cannot be
  read.
- **The unit:** one week, one position. Net is in whole-position dollars. The capital is the buying power,
  the put width less the credit, held from entry to the exit's calendar day.
- **Costs:** the broker's fees from `core.fees`: four legs to open, four to close on a stop, and $5 for
  each strike settled in the money. The suite's slippage model is the verdict fill: an eighth of each
  contract's bid-ask from mid (`fees.slippage_dollars`). Halfway from mid to the natural fill is the
  declared stress, reported beside; mid is context.
- **Window:** one run over every week from the store's first (2020-01-03) to the last whose expiry the
  same-day store has closed. The data starts in 2020, so `RULE` splits `[]`: judged once, no design part.
- **Pass-or-fail rule** (`RULE`): the kit's three bars on each of `hold` and `stop50`, at t bar 2.
  - **Capital bar:** net less the 3-month bill on the buying power.
  - **Tail bar:** the 99th-percentile one-year drawdown under a year of mean net, with trades per year
    as sampled, 10,000 resamples and seed 146.
  - **Delta bar:** net less the entry delta in index shares, financed on the buying power from the entry
    spot to the exit's spot.
  - Holm across the two arms at 0.05 on the capital and delta bars. Fewer than 100 priced weeks, or more
    than 10% of the weeks taken unpriced, is no verdict.
- **Coverage floor:** the 10% unpriced cap above. The near store is read bar by bar, so no per-year
  chain floor is added.
- **Minimum detectable effect:** about 300 weeks. The test detects a mean weekly net of about two
  standard errors of the weekly spread. The spread is a licensed figure, so `planned_mde` is computed
  from the run and reported beside the verdict, not here.
- **Name split (B9):** not applicable, one underlying.
- **Reported beside, never judged:**
  - **The IV split** (the user's ask): each arm by MEIC's VIX band (`volindex.MEIC_BANDS`: low,
    elevated, high, crisis) on the entry session's prior Cboe VIX close.
  - The half-to-natural fill and mid.
  - Each year.
  - The neighbours, flagged a plateau or a lone peak: call spreads 15 and 20 wide, the presenter's own
    wider ones; and stops at 20% and 30% of the max loss, the low end of his range.
  - How often `stop50` stopped.
  - The weeks set aside and skipped, and why.
- **Declared limits (B11):**
  - The settlement is the store's SPX close, not the SPXW PM settlement print, so a close within cents of
    a strike can settle the other side.
  - The week's range is read from five-minute parity forwards, not the index's own high and low, so it
    can sit inside the printed range by a point or two.
  - The stop triggers on mid and fills at the fill model; a move between bars is not seen.
  - The presenter's strikes are rounded by eye; this rule takes the nearest listed strike.
- **Forward check:** none at declaration. A pass changes a paper surface (below), and its forward check
  is declared in that change before it trades.
- **Data:**
  - `SPX-near-1m.db` (the full set's 1-7 day SPXW quotes) and `SPX-60s-full.db` (the expiry day's quotes
    and spot, and the closes), both kept current.
  - Cboe's VIX closes (public) for the IV split, and the Treasury curve for the bill.
  - No fetch. The register, the Result and every result file stay under the home's data directory.
- **Decides:**
  - **A pass:** a paper arm for the weekly super bull in automations, at a declared boundary, with its
    forward check. If one arm passes, that arm's exit.
  - **A fail or no verdict:** the weekly SPX super bull is closed as a mechanical rule, joining item 74.
    The IV split says whether any band is worth a new, declared item; it is never read as a pass.

```register-row
{
  "title": "A video's SPX weekly super bull: a put spread at last week's low pays for a call spread ending at its high, held to settlement or stopped at half its max loss",
  "legacy": false,
  "setup": "super-bull-weekly-range",
  "side": "bullish",
  "structure": "super bull",
  "window": "weekly",
  "measure": "per week, on the week's last full session at 15:45 on next week's SPXW weekly: short the two-sided put nearest the week's low and long the put 10 below, short the two-sided call nearest the week's high and long the call 10 below it, entered only for a credit; hold to the cash settlement, or stop at the first five-minute bar whose mark at mid has lost half the max loss; net of core's fees and the suite's slippage model, capital the put width less the credit",
  "expected": "put skew pays for the call spread and SPX's drift lands it more often than the put spread, so the weekly super bull earns over the bill and the financed delta on its buying power",
  "sample": "one run from 2020-01-03 to the last week the stores have settled, no design part (the data starts in 2020), judged once; < 100 priced weeks or > 10% unpriced = no verdict",
  "rule": "RULE: splits [], the kit's capital, tail (seed 146, 10,000 resamples) and delta bars at t bar 2 on hold and stop50, Holm at 0.05 across them; min 100 weeks; the IV split by MEIC's VIX band reported, never judged",
  "mechanism": "the short put is sold at a richer implied vol than the call spread is bought, and the prior week's range marks support and resistance; with an upward drift the call spread pays more often than the put spread costs",
  "card": {
    "purpose": "Find out whether the weekly SPX super bull a video teaches, placed by last week's range and entered only for a credit, earns after costs when run by a fixed rule.",
    "hypothesis": "A put spread at last week's low paying for a call spread ending at its high, held a week, earns over the bill and the financed delta on its buying power, held or stopped at half its max loss.",
    "hope": "The credit and the drift together pay for the weeks the market breaks last week's low.",
    "if_pass": "A paper arm for the weekly super bull runs in automations, at a declared boundary with its forward check.",
    "if_fail": "The weekly SPX super bull is closed as a mechanical rule beside item 74; no module changes."
  },
  "rivals": [
    {"explanation": "costs: four legs in and out a week on a small credit can eat the edge", "check": "every net after core's fees and the slippage model; the half-to-natural fill reported beside"},
    {"explanation": "drift, not skew: a bullish structure earns in a rising market", "check": "the delta bar subtracts the entry delta financed on the same buying power"},
    {"explanation": "a few crash weeks decide it", "check": "the tail bar and t on the weekly nets; each year and the IV split reported beside"},
    {"explanation": "the credit filter keeps only the weeks the market already priced as calm", "check": "the weeks set aside for a debit are counted and reported; the verdict is on the rule as the video trades it"},
    {"explanation": "a lone peak at the declared widths or stop", "check": "the neighbours reported beside, flagged plateau or lone peak, never used to re-choose"},
    {"explanation": "two arms tried, one passes by chance", "check": "Holm across hold and stop50"}
  ],
  "scripts": [
    "packages/backtest/scripts/spx_weekly_super_bull_item146.py"
  ],
  "tests": [
    "packages/backtest/tests/test_spx_weekly_super_bull_item146_script.py"
  ],
  "results": []
}
```
